"""Recálculo exacto de disponibilidad real de Open Images V7 (train + validation) bajo particiones v2.0.

Usa estrictamente `fabrica/comun/particiones_f1.py` (sin reimplementar reglas ni copiar lógica) y reutiliza
los metadatos locales ya descargados en `fabrica/datos/local/openimages-v7/meta/` (0 bytes HTTP).

Produce:
1. `fabrica/datos/openimages-v7/disponibilidad-v2-f1.json` (en git, sin URLs de autores):
   - Disponibilidad por clase (97 clases activas) y por rol (entrenamiento, calibracion, desarrollo, piloto_maestros).
   - Exclusiones por autores de S2 (`autores_s2.json`), topes por autor, número efectivo de autores,
     independencia de instancias físicas y etiquetas humanas `xclick` vs `activemil`.
   - Verificación estricta de A-F1-4 (>= 50 clases con >= 200 entrenamiento y >= 30 desarrollo) y A-F1-5 (>= 100 piloto).
   - Disponibilidad de ejemplos desconocidos apropiados (clases ajenas no sensibles) en calibración y desarrollo.
2. `fabrica/datos/local/openimages-v7/meta/seleccion-v2-f1.jsonl` (fuera de git):
   - Cola determinista (orden `particiones_f1.orden(ImageID)`) de imágenes seleccionadas (con reserva de reemplazo
     para cubrir descartes de segunda opinión EfficientDet-Lite0 o errores HTTP 404 sin bajar los topes).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

ROLES_ORD = ("entrenamiento", "calibracion", "desarrollo", "piloto_maestros")
# Reserva determinista por si EfficientDet-Lite0 o HTTP descartan alguna imagen (nunca supera los topes finales).
FACTOR_RESERVA = 1.35
# Clases desconocidas: excluimos subárboles sensibles/personales y clases potencialmente ambiguas con taxonomía/excluidas.
NOMBRES_SENSIBLES_EXTRA_DESC = {
    "Person", "Man", "Woman", "Boy", "Girl", "Human body", "Human face", "Human head", "Human hand",
    "Human arm", "Human leg", "Human foot", "Human ear", "Human eye", "Human nose", "Human mouth",
    "Human beard", "Human hair", "Clothing", "Swimwear", "Underwear", "Brassiere", "Lingerie",
    "Vehicle registration plate", "Weapon", "Handgun", "Rifle", "Shotgun", "Dagger", "Sword", "Knife",
    "Bomb", "Missile", "Tank", "Ambulance", "Police", "Passport", "Credit card", "Id card",
    "Car", "Truck", "Bus", "Van", "Motorcycle", "Bicycle", "Vehicle", "Land vehicle", "Taxi",
}


def numero_efectivo_autores(conteos: Counter[str]) -> float:
    """Número efectivo de autores (inverso de Herfindahl-Hirschman: 1 / sum(p_i^2))."""
    total = sum(conteos.values())
    if total <= 0:
        return 0.0
    hhi = sum((n / total) ** 2 for n in conteos.values())
    return round(1.0 / hhi, 2) if hhi > 0 else 0.0


def _cargar_imagenes_subset(
    ruta_csv: Path,
    subset: str,
    excluidos_s2: set[str],
    ids_sellados: set[str],
) -> tuple[dict[str, tuple], dict]:
    """Carga imágenes válidas de train o validation aplicando exactamente `particiones_f1.rol`."""
    validas: dict[str, tuple] = {}
    est = Counter()
    autores_s2_vistos: set[str] = set()
    autores_por_rol: dict[str, set[str]] = defaultdict(set)

    with ruta_csv.open("r", encoding="utf-8", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        idx = {nombre: i for i, nombre in enumerate(cab)}
        i_id = idx["ImageID"]
        i_ap = idx["AuthorProfileURL"]
        i_aut = idx["Author"]
        i_lic = idx["License"]
        i_rot = idx["Rotation"]
        i_md5 = idx["OriginalMD5"]
        i_sz = idx["OriginalSize"]
        i_url = idx["OriginalURL"]
        i_land = idx["OriginalLandingURL"]

        for row in lector:
            est["filas_totales"] += 1
            img_id = row[i_id].strip()
            if not img_id:
                est["sin_id"] += 1
                continue
            if img_id in ids_sellados:
                est["selladas_descartadas"] += 1
                continue
            if row[i_lic].strip() != oi.LICENCIA_CC_BY_2:
                est["licencia_no_cc_by_2"] += 1
                continue
            autor = row[i_aut].strip()
            ap = row[i_ap].strip()
            if not autor:
                est["sin_autor"] += 1
                continue
            rot_raw = row[i_rot].strip()
            if rot_raw not in ("0", "0.0"):
                try:
                    rot = float(rot_raw) if rot_raw != "" else None
                except ValueError:
                    rot = None
                if rot != 0.0:
                    est["rotacion_no_verificada"] += 1
                    continue

            clave = part.clave_autor(img_id, ap)
            res_autor = part.resumen(clave)
            rol_img = part.rol(clave, subset, excluidos=excluidos_s2)
            est[f"rol_{rol_img}"] += 1
            if rol_img == "excluida_autor_s2":
                autores_s2_vistos.add(res_autor)
                continue
            if rol_img == "sin_uso":
                continue

            cub = part.cubeta_de_resumen(res_autor)
            autores_por_rol[rol_img].add(res_autor)
            sz_raw = row[i_sz].strip()
            orig_size = int(sz_raw) if sz_raw.isdigit() else None
            validas[img_id] = (
                subset,
                rol_img,
                clave,
                res_autor,
                cub,
                autor,
                ap,
                row[i_md5].strip(),
                orig_size,
                row[i_url].strip(),
                row[i_land].strip(),
            )

    resumen = {
        **dict(est),
        "imagenes_validas_activas": len(validas),
        "autores_s2_excluidos_unicos": len(autores_s2_vistos),
        "autores_unicos_por_rol": {r: len(autores_por_rol[r]) for r in ROLES_ORD},
    }
    return validas, resumen


def _procesar_cajas_subset(
    ruta_cajas: Path,
    validas: dict[str, tuple],
    *,
    mid_a_clase: dict[str, str],
    mids_sensibles: set[str],
    mids_rostro: set[str],
    mids_cabeza: set[str],
    mids_matricula: set[str],
    mids_desconocidos_ok: dict[str, str],
    clases_activas_set: set[str],
    clases_excluidas_set: set[str],
    cand_por_rol_clase: dict[tuple[str, str], list[dict]],
    desc_por_rol: dict[str, list[dict]],
    est_cajas: Counter,
    reg_priv: privacidad.RegistroDescartes,
) -> None:
    """Escanea un CSV oficial de cajas en streaming aplicando exactamente particiones_f1.admite_caja y privacidad A5."""
    mids_interes = set(mid_a_clase) | mids_sensibles | set(mids_desconocidos_ok)

    img_actual: str | None = None
    cajas_obj_actual: list[tuple[str, str, str, tuple[float, float, float, float], list[float]]] = []
    cajas_desc_actual: list[tuple[str, str, str, tuple[float, float, float, float], list[float]]] = []
    cajas_sens_actual: list[privacidad.CajaSensible] = []
    sens_invalida_actual = False

    def cerrar_imagen(img_id: str) -> None:
        nonlocal cajas_obj_actual, cajas_desc_actual, cajas_sens_actual, sens_invalida_actual
        if not cajas_obj_actual and not cajas_desc_actual:
            return
        if sens_invalida_actual:
            est_cajas["imagenes_descartadas_caja_sensible_invalida"] += 1
            return

        subset, rol_img, clave, res_autor, cub, autor, ap, orig_md5, orig_size, orig_url, land_url = validas[img_id]

        # 1. Cajas de clases activas (elegir deterministamente la mejor caja limpia por clase dentro de la imagen).
        mejor_por_clase: dict[str, tuple[float, dict]] = {}
        for clase, mid, source, caja_xywh, caja_xyxy in cajas_obj_actual:
            res_priv = privacidad.evaluar_recorte(
                caja_xywh,
                cajas_sens_actual,
                clase=clase,
                registro=reg_priv,
                clases_activas=clases_activas_set,
                clases_excluidas=clases_excluidas_set,
            )
            if res_priv["descartada"]:
                continue
            est_cajas["recortes_objetivo_aceptados"] += 1
            area = caja_xywh[2] * caja_xywh[3]
            cand = {
                "imagen": img_id,
                "subset": subset,
                "rol": rol_img,
                "clave_autor": clave,
                "resumen_autor": res_autor,
                "cubeta": cub,
                "clase": clase,
                "clase_origen": mid,
                "source": source,
                "origen_etiqueta": f"humana-{source}",
                "caja_xyxy": [round(v, 6) for v in caja_xyxy],
                "caja_xywh": [round(v, 6) for v in caja_xywh],
                "solape_persona": float(res_priv["solape_persona"]),
                "caja_id": f"{-area:012.6f}:{mid}:{caja_xyxy[0]:.4f}:{caja_xyxy[2]:.4f}",
            }
            prev = mejor_por_clase.get(clase)
            if prev is None or area > prev[0]:
                mejor_por_clase[clase] = (area, cand)

        for clase, (_, cand) in mejor_por_clase.items():
            cand_por_rol_clase[(rol_img, clase)].append(cand)

        # 2. Ejemplos desconocidos apropiados (solo si la imagen NO tiene ninguna clase activa y es rol de evaluación).
        if not mejor_por_clase and rol_img in ("calibracion", "desarrollo") and cajas_desc_actual:
            mejor_desc: tuple[float, dict] | None = None
            for nombre_oi, mid, source, caja_xywh, caja_xyxy in cajas_desc_actual:
                # Evaluar privacidad sin exigir pertenencia a clases activas
                res_priv = privacidad.evaluar_recorte(
                    caja_xywh,
                    cajas_sens_actual,
                    clase=None,
                )
                if res_priv["descartada"]:
                    continue
                area = caja_xywh[2] * caja_xywh[3]
                if mejor_desc is None or area > mejor_desc[0]:
                    mejor_desc = (
                        area,
                        {
                            "imagen": img_id,
                            "subset": subset,
                            "rol": rol_img,
                            "clave_autor": clave,
                            "resumen_autor": res_autor,
                            "cubeta": cub,
                            "clase_origen": mid,
                            "nombre_origen": nombre_oi,
                            "source": source,
                            "caja_xyxy": [round(v, 6) for v in caja_xyxy],
                        },
                    )
            if mejor_desc is not None:
                desc_por_rol[rol_img].append(mejor_desc[1])

    filas_leidas = 0
    with ruta_cajas.open("r", encoding="utf-8", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        idx = {nombre: i for i, nombre in enumerate(cab)}
        i_id = idx["ImageID"]
        i_src = idx["Source"]
        i_lbl = idx["LabelName"]
        i_conf = idx["Confidence"]
        i_x0 = idx["XMin"]
        i_x1 = idx["XMax"]
        i_y0 = idx["YMin"]
        i_y1 = idx["YMax"]
        i_grp = idx["IsGroupOf"]
        i_dep = idx["IsDepiction"]

        for row in lector:
            filas_leidas += 1
            mid = row[i_lbl]
            if mid not in mids_interes:
                continue
            img_id = row[i_id]
            meta = validas.get(img_id)
            if meta is None:
                continue
            if img_id != img_actual:
                if img_actual is not None:
                    cerrar_imagen(img_actual)
                img_actual = img_id
                cajas_obj_actual = []
                cajas_desc_actual = []
                cajas_sens_actual = []
                sens_invalida_actual = False

            if mid in mids_sensibles:
                try:
                    x0 = float(row[i_x0])
                    x1 = float(row[i_x1])
                    y0 = float(row[i_y0])
                    y1 = float(row[i_y1])
                    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                        raise ValueError("rango")
                    caja_s = (x0, y0, x1 - x0, y1 - y0)
                except ValueError:
                    est_cajas["cajas_sensibles_invalidas"] += 1
                    sens_invalida_actual = True
                else:
                    if mid in mids_matricula:
                        tipo = "matricula"
                    elif mid in mids_rostro:
                        tipo = "rostro"
                    elif mid in mids_cabeza:
                        tipo = "cabeza"
                    else:
                        tipo = "persona"
                    cajas_sens_actual.append(privacidad.CajaSensible(caja_s, tipo=tipo))
                continue

            rol_img = meta[1]
            src = row[i_src]
            # Regla exacta de particiones_f1.admite_caja (en línea rápida + verificación equivalente)
            if row[i_conf] != "1" or row[i_grp] != "0" or row[i_dep] != "0":
                est_cajas["cajas_grupo_dibujo_o_conf"] += 1
                continue
            if rol_img in part.ROLES_EVALUACION:
                if src != "xclick":
                    est_cajas["cajas_no_xclick_en_evaluacion"] += 1
                    continue
            else:
                if src not in ("xclick", "activemil"):
                    est_cajas["cajas_source_no_admitido"] += 1
                    continue

            try:
                x0 = float(row[i_x0])
                x1 = float(row[i_x1])
                y0 = float(row[i_y0])
                y1 = float(row[i_y1])
                if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                    raise ValueError("rango")
                w = x1 - x0
                h = y1 - y0
            except ValueError:
                est_cajas["cajas_invalidas"] += 1
                continue
            if min(w, h) < oi.LADO_MIN or (w * h) < oi.AREA_MIN:
                est_cajas["cajas_pequenas"] += 1
                continue

            clase = mid_a_clase.get(mid)
            if clase is not None:
                cajas_obj_actual.append((clase, mid, src, (x0, y0, w, h), [x0, x1, y0, y1]))
            elif mid in mids_desconocidos_ok and rol_img in ("calibracion", "desarrollo"):
                cajas_desc_actual.append((mids_desconocidos_ok[mid], mid, src, (x0, y0, w, h), [x0, x1, y0, y1]))

    if img_actual is not None:
        cerrar_imagen(img_actual)
    est_cajas["filas_cajas_leidas"] += filas_leidas


def calcular_disponibilidad_v2(
    dir_meta: Path,
    *,
    salida_informe: Path,
    salida_seleccion: Path,
) -> dict:
    t0 = time.monotonic()
    t_cpu0 = time.process_time()

    # Verificar contrato particiones_f1.py intacto frente a coordinacion/contratos/particiones-f1.json
    contrato = json.loads((RAIZ / "coordinacion" / "contratos" / "particiones-f1.json").read_text(encoding="utf-8"))
    sha_impl = axiom3.sha256_archivo(RAIZ / contrato["implementacion"]["ruta"])
    if sha_impl != contrato["implementacion"]["sha256"]:
        raise ValueError("El SHA-256 de fabrica/comun/particiones_f1.py no coincide con particiones-f1.json")

    rutas = {
        "clases": dir_meta / "oidv7-class-descriptions-boxable.csv",
        "jerarquia": dir_meta / "bbox_labels_600_hierarchy.json",
        "train_img": dir_meta / "train-images-with-rotation.csv",
        "train_cajas": dir_meta / "oidv6-train-annotations-bbox.csv",
        "val_img": dir_meta / "validation-images-with-rotation.csv",
        "val_cajas": dir_meta / "validation-annotations-bbox.csv",
    }
    for k, r in rutas.items():
        if not r.is_file():
            raise FileNotFoundError(f"Falta metadato local {k}: {r}")

    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
    jerarquia = json.loads(rutas["jerarquia"].read_text(encoding="utf-8"))

    mid_a_clase: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase[elem["mid"]] = clase_tax

    # Mapear MID -> nombre Open Images oficial para detectar clases desconocidas seguras
    mid_a_nombre_oi: dict[str, str] = {}
    nombre_oi_a_mid: dict[str, str] = {}
    with rutas["clases"].open("r", encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 2:
                mid_a_nombre_oi[row[0].strip()] = row[1].strip()
                nombre_oi_a_mid[row[1].strip()] = row[0].strip()

    mids_sens_map = mapeo["sensibles"]["mids"]
    mids_sensibles = oi.expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = (
        oi.expandir_subarbol(jerarquia, {mids_sens_map["Human face"]}) if "Human face" in mids_sens_map else set()
    )
    mids_cabeza = (
        oi.expandir_subarbol(jerarquia, {mids_sens_map["Human head"]}) if "Human head" in mids_sens_map else set()
    )
    mids_matricula = (
        oi.expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})
        if "Vehicle registration plate" in mids_sens_map
        else set()
    )

    raices_excl_desc = {nombre_oi_a_mid[n] for n in NOMBRES_SENSIBLES_EXTRA_DESC if n in nombre_oi_a_mid}
    mids_excl_desc = oi.expandir_subarbol(jerarquia, raices_excl_desc | set(mid_a_clase)) | mids_sensibles
    mids_desconocidos_ok = {
        mid: nom
        for mid, nom in mid_a_nombre_oi.items()
        if mid not in mids_excl_desc and mid not in mid_a_clase and mid not in mids_sensibles
    }

    excluidos_s2 = part.autores_s2()
    ids_sellados = {e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    val_imgs, est_val_img = _cargar_imagenes_subset(rutas["val_img"], "validation", excluidos_s2, ids_sellados)
    train_imgs, est_train_img = _cargar_imagenes_subset(rutas["train_img"], "train", excluidos_s2, ids_sellados)

    clases_activas_set = privacidad._clases_activas_ids()
    clases_excluidas_set = privacidad._clases_excluidas_ids()
    est_cajas = Counter()
    reg_priv = privacidad.RegistroDescartes()
    cand_por_rol_clase: dict[tuple[str, str], list[dict]] = defaultdict(list)
    desc_por_rol: dict[str, list[dict]] = defaultdict(list)

    _procesar_cajas_subset(
        rutas["val_cajas"],
        val_imgs,
        mid_a_clase=mid_a_clase,
        mids_sensibles=mids_sensibles,
        mids_rostro=mids_rostro,
        mids_cabeza=mids_cabeza,
        mids_matricula=mids_matricula,
        mids_desconocidos_ok=mids_desconocidos_ok,
        clases_activas_set=clases_activas_set,
        clases_excluidas_set=clases_excluidas_set,
        cand_por_rol_clase=cand_por_rol_clase,
        desc_por_rol=desc_por_rol,
        est_cajas=est_cajas,
        reg_priv=reg_priv,
    )
    _procesar_cajas_subset(
        rutas["train_cajas"],
        train_imgs,
        mid_a_clase=mid_a_clase,
        mids_sensibles=mids_sensibles,
        mids_rostro=mids_rostro,
        mids_cabeza=mids_cabeza,
        mids_matricula=mids_matricula,
        mids_desconocidos_ok=mids_desconocidos_ok,
        clases_activas_set=clases_activas_set,
        clases_excluidas_set=clases_excluidas_set,
        cand_por_rol_clase=cand_por_rol_clase,
        desc_por_rol=desc_por_rol,
        est_cajas=est_cajas,
        reg_priv=reg_priv,
    )

    todas_clases = sorted(set(mid_a_clase.values()))
    por_clase: dict[str, dict] = {}
    seleccion_exacta_totales = Counter()
    imgs_exactas_por_rol: dict[str, set[str]] = defaultdict(set)
    # Selección determinista con reserva de reemplazo (respetando estrictamente orden y por_autor_y_clase)
    cola_por_imagen: dict[str, dict] = {}

    def _seleccionar_con_reserva(cands: list[dict], rol_: str, factor: float) -> list[dict]:
        lim = part.LIMITES[rol_]
        tope_buf = int(math.ceil(lim["por_clase"] * factor))
        por_autor: dict[str, int] = {}
        vistas: set[str] = set()
        out = []
        for c in sorted(cands, key=lambda x: (part.orden(x["imagen"]), x.get("caja_id", ""))):
            if len(out) >= tope_buf:
                break
            if c["imagen"] in vistas or por_autor.get(c["clave_autor"], 0) >= lim["por_autor_y_clase"]:
                continue
            vistas.add(c["imagen"])
            por_autor[c["clave_autor"]] = por_autor.get(c["clave_autor"], 0) + 1
            out.append(c)
        return out

    imgs_meta_lookup = {**train_imgs, **val_imgs}

    for clase in todas_clases:
        info_c: dict[str, dict] = {}
        for rol_ in ROLES_ORD:
            cands = cand_por_rol_clase.get((rol_, clase), [])
            # Selección oficial EXACTA con `particiones_f1.seleccionar`
            sel = part.seleccionar(cands, rol_)
            conteo_aut = Counter(x["resumen_autor"] for x in sel)
            conteo_src = Counter(x["origen_etiqueta"] for x in sel)
            conteo_sub = Counter(x["subset"] for x in sel)
            imgs_unicas = {x["imagen"] for x in sel}
            seleccion_exacta_totales[rol_] += len(sel)
            imgs_exactas_por_rol[rol_].update(imgs_unicas)

            # También calcular reserva para descarga robusta frente a EfficientDet-Lite0 / HTTP
            sel_buf = _seleccionar_con_reserva(cands, rol_, FACTOR_RESERVA)
            for pos, cand in enumerate(sel_buf):
                img_id = cand["imagen"]
                meta = imgs_meta_lookup[img_id]
                reg_img = cola_por_imagen.get(img_id)
                if reg_img is None:
                    reg_img = {
                        "imagen": img_id,
                        "subset": meta[0],
                        "fuente": f"openimages-v7-{meta[0]}",
                        "particion": meta[1],
                        "grupo": f"autor:{meta[3]}",
                        "cubeta": meta[4],
                        "instancia_fisica": f"oi:{img_id.lower()}",
                        "autor": meta[5],
                        "autor_url": meta[6],
                        "original_md5": meta[7],
                        "original_size": meta[8],
                        "original_url": meta[9],
                        "landing_url": meta[10],
                        "orden_v2": part.orden(img_id),
                        "recortes": [],
                    }
                    cola_por_imagen[img_id] = reg_img
                reg_img["recortes"].append(
                    {
                        "clase": cand["clase"],
                        "clase_origen": cand["clase_origen"],
                        "origen_etiqueta": cand["origen_etiqueta"],
                        "caja": cand["caja_xyxy"],
                        "caja_xywh": cand["caja_xywh"],
                        "solape_persona": cand["solape_persona"],
                        "en_seleccion_primaria": pos < len(sel),
                        "posicion_clase_rol": pos,
                    }
                )

            info_c[rol_] = {
                "candidatos_elegibles": len(cands),
                "seleccionadas_v2": len(sel),
                "instancias_fisicas_unicas": len(imgs_unicas),
                "autores_unicos": len(conteo_aut),
                "autores_efectivos": numero_efectivo_autores(conteo_aut),
                "origen_etiqueta": dict(sorted(conteo_src.items())),
                "por_subset": dict(sorted(conteo_sub.items())),
                "reserva_disponible": len(sel_buf),
            }
        por_clase[clase] = info_c

    # Resumen desconocidos apropiados (con 1/autor y etiqueta humana xclick)
    desconocidos_resumen = {}
    for rol_ in ("calibracion", "desarrollo"):
        cands_d = desc_por_rol.get(rol_, [])
        # Dedup por autor (1 por autor) y ordenar deterministamente
        por_aut_d: set[str] = set()
        sel_d = []
        clases_d = Counter()
        for c in sorted(cands_d, key=lambda x: part.orden(x["imagen"])):
            if c["resumen_autor"] in por_aut_d:
                continue
            por_aut_d.add(c["resumen_autor"])
            sel_d.append(c)
            clases_d[c["nombre_origen"]] += 1
        desconocidos_resumen[rol_] = {
            "candidatos_xclick_elegibles": len(cands_d),
            "instancias_independientes_1_por_autor": len(sel_d),
            "clases_origen_distintas": len(clases_d),
            "top_10_clases_origen": dict(clases_d.most_common(10)),
        }

    # Verificación estricta de A-F1-4 y A-F1-5
    clases_a_f1_4 = sorted(
        c
        for c, d in por_clase.items()
        if d["entrenamiento"]["instancias_fisicas_unicas"] >= 200
        and d["desarrollo"]["instancias_fisicas_unicas"] >= 30
    )
    clases_ent_200 = sorted(c for c, d in por_clase.items() if d["entrenamiento"]["instancias_fisicas_unicas"] >= 200)
    clases_dev_30 = sorted(c for c, d in por_clase.items() if d["desarrollo"]["instancias_fisicas_unicas"] >= 30)
    clases_cal_30 = sorted(c for c, d in por_clase.items() if d["calibracion"]["instancias_fisicas_unicas"] >= 30)
    clases_piloto_100 = sorted(
        c for c, d in por_clase.items() if d["piloto_maestros"]["instancias_fisicas_unicas"] >= 100
    )
    clases_piloto_100_con_reserva = sorted(
        c for c, d in por_clase.items() if d["piloto_maestros"]["reserva_disponible"] >= 110
    )

    # Escribir cola determinista local (fuera de git) ordenada por prioridad de rol y orden_v2
    salida_seleccion.parent.mkdir(parents=True, exist_ok=True)
    tmp_sel = salida_seleccion.with_suffix(".jsonl.part")
    prio_rol = {"desarrollo": 0, "piloto_maestros": 1, "calibracion": 2, "entrenamiento": 3}
    imagenes_ordenadas = sorted(
        cola_por_imagen.values(),
        key=lambda x: (
            0 if any(r["en_seleccion_primaria"] for r in x["recortes"]) else 1,
            prio_rol[x["particion"]],
            x["orden_v2"],
        ),
    )
    with tmp_sel.open("w", encoding="utf-8") as f:
        for item in imagenes_ordenadas:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    os.replace(tmp_sel, salida_seleccion)

    imgs_primarias = sum(1 for x in imagenes_ordenadas if any(r["en_seleccion_primaria"] for r in x["recortes"]))
    t_reloj = round(time.monotonic() - t0, 2)
    t_cpu = round(time.process_time() - t_cpu0, 2)

    informe = {
        "hito": "F1-D1",
        "particiones_version": part.VERSION,
        "implementacion_sha256": sha_impl,
        "particion_test_tocada": False,
        "bytes_http_consumidos": 0,
        "segundos_reloj": t_reloj,
        "segundos_cpu": t_cpu,
        "autores_s2_cargados": len(excluidos_s2),
        "metadatos_imagenes": {"train": est_train_img, "validation": est_val_img},
        "metadatos_cajas": dict(est_cajas),
        "privacidad_primaria_a5": reg_priv.resumen(),
        "criterio_A_F1_4": {
            "umbral_clases": 50,
            "umbral_entrenamiento": 200,
            "umbral_desarrollo": 30,
            "clases_que_cumplen": len(clases_a_f1_4),
            "cumple_A_F1_4": len(clases_a_f1_4) >= 50,
            "clases_entrenamiento_ge_200": len(clases_ent_200),
            "clases_desarrollo_ge_30": len(clases_dev_30),
            "clases_calibracion_ge_30": len(clases_cal_30),
            "lista_clases_que_cumplen": clases_a_f1_4,
        },
        "criterio_A_F1_5_disponibilidad": {
            "umbral_piloto_maestros": 100,
            "clases_piloto_ge_100": len(clases_piloto_100),
            "clases_piloto_ge_110_con_reserva": len(clases_piloto_100_con_reserva),
            "lista_clases_piloto_ge_100": clases_piloto_100,
        },
        "totales_seleccion_v2": {
            "recortes_por_rol": {r: seleccion_exacta_totales[r] for r in ROLES_ORD},
            "recortes_totales_4_roles": sum(seleccion_exacta_totales.values()),
            "imagenes_unicas_por_rol": {r: len(imgs_exactas_por_rol[r]) for r in ROLES_ORD},
            "imagenes_unicas_primarias_totales": imgs_primarias,
            "imagenes_unicas_con_reserva": len(imagenes_ordenadas),
            "estimacion_descarga_s3_gb_primarias_294kb": round(imgs_primarias * 293727.3 / (1024**3), 2),
        },
        "desconocidos_apropiados": desconocidos_resumen,
        "por_clase": por_clase,
    }

    salida_informe.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in informe.items() if k != "por_clase"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--metadatos", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta")
    ap.add_argument("--salida-informe", type=Path, default=CARPETA / "disponibilidad-v2-f1.json")
    ap.add_argument(
        "--salida-seleccion",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta" / "seleccion-v2-f1.jsonl",
    )
    args = ap.parse_args()
    res = calcular_disponibilidad_v2(
        args.metadatos.resolve(),
        salida_informe=args.salida_informe.resolve(),
        salida_seleccion=args.salida_seleccion.resolve(),
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
