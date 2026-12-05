"""F2-T1b-D: negativos fuera del vocabulario (docs/axiom3/plan-t1b.md §2.1).

Cumple estrictamente `docs/axiom3/plan-t1b.md` §2.1, `coordinacion/solicitudes/claude-20261205-encargo-codex.md`
y las garantías de la receta F1 (`fabrica/datos/openimages-v7/`):
- Origen: solo Open Images V7 `train` y `validation` (nunca `test`), excluyendo `sellado/`, `autores_s2.json`
  y todas las imágenes ya presentes en `fabrica/evaluacion/registro-t1/manifiesto.jsonl`.
- Clases: todas las clases de `coordinacion/taxonomia/objetos.json` mapeadas en Open Images V7 que NO están en
  el vocabulario de 32 clases de `coordinacion/solicitudes/claude-20261204-recepcion-t1.json` (65 clases >= 60).
- Recortes: cajas `xclick` con `Confidence == 1`, `IsGroupOf == 0`, `IsDepiction == 0`, `min(w, h) >= 0.08`,
  `w * h >= 0.01`, licencia `CC BY 2.0` comprobada imagen a imagen con atribución (`OriginalTitle` incluido),
  `Rotation == 0.0`.
- Privacidad: filtro obligatorio A5 por cajas oficiales (persona y partes del cuerpo con solape >= 0,10, o
  cualquier intersección con cara, cabeza o matrícula; caja sensible inválida descarta la imagen entera).
- Particiones: `fabrica/comun/particiones_f1.py` v2.0 (`entrenamiento`, `calibracion`, `desarrollo`), con tope
  de <= 120 recortes por clase y objetivo total entre 5000 y 8000 recortes.
- Red y presupuesto: llama estrictamente a `descargar.hosts_autorizados_presupuesto()` sobre `presupuesto.json`
  sin eludirlo. No publica imágenes, recortes ni vectores en git.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import math
import os
import resource
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import auditar_f1  # noqa: E402
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import descargar as oi  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import fila_f1  # noqa: E402
import huellas  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

ROLES_T1B = ("entrenamiento", "calibracion", "desarrollo")
PRIORIDAD_ROLES = {"desarrollo": 0, "calibracion": 1, "entrenamiento": 2}
MIN_CLASES_OOV = 60
MAX_POR_CLASE_TOTAL = 120
TOPE_DEV_POR_CLASE = 25
TOPE_CAL_POR_CLASE = 25
MIN_TOTAL_RECORTES = 5000
MAX_TOTAL_RECORTES = 8000
FACTOR_RESERVA = 1.25

DIR_META_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta"
DIR_LOCAL_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "t1b-negativos"
RUTA_RECEPCION_T1 = RAIZ / "coordinacion" / "solicitudes" / "claude-20261204-recepcion-t1.json"
RUTA_MANIFIESTO_T1 = RAIZ / "fabrica" / "evaluacion" / "registro-t1" / "manifiesto.jsonl"
RUTA_TAX_OI = RAIZ / "fabrica" / "datos" / "openimages-v7" / "taxonomia.json"


def _topes_por_rol_para_clase(disp_cal: int, disp_dev: int) -> dict[str, int]:
    """Reparte hasta MAX_POR_CLASE_TOTAL (120) priorizando desarrollo y calibración y completando con entrenamiento."""
    tope_dev = min(disp_dev, TOPE_DEV_POR_CLASE, part.LIMITES["desarrollo"]["por_clase"])
    tope_cal = min(disp_cal, TOPE_CAL_POR_CLASE, part.LIMITES["calibracion"]["por_clase"])
    tope_ent = min(MAX_POR_CLASE_TOTAL - tope_dev - tope_cal, part.LIMITES["entrenamiento"]["por_clase"])
    return {"desarrollo": tope_dev, "calibracion": tope_cal, "entrenamiento": max(0, tope_ent)}


def construir_cola_y_disponibilidad(
    dir_meta: Path = DIR_META_DEFECTO,
    dir_local: Path = DIR_LOCAL_DEFECTO,
    dir_informes: Path = CARPETA,
    *,
    ruta_recepcion_t1: Path = RUTA_RECEPCION_T1,
    ruta_manifiesto_t1: Path = RUTA_MANIFIESTO_T1,
    ruta_tax_oi: Path = RUTA_TAX_OI,
) -> dict:
    """Construye la cola determinista de negativos fuera de vocabulario usando solo metadatos locales (0 B HTTP)."""
    t0 = time.monotonic()
    tc0 = time.process_time()

    contrato = json.loads((RAIZ / "coordinacion" / "contratos" / "particiones-f1.json").read_text(encoding="utf-8"))
    sha_part = axiom3.sha256_archivo(RAIZ / contrato["implementacion"]["ruta"])
    if sha_part != contrato["implementacion"]["sha256"]:
        raise ValueError("El SHA-256 de fabrica/comun/particiones_f1.py no coincide con particiones-f1.json")

    recepcion = json.loads(ruta_recepcion_t1.read_text(encoding="utf-8"))
    vocab_t1 = set(recepcion["vocabulario"])

    imgs_t1: set[str] = set()
    clases_en_t1: set[str] = set()
    if ruta_manifiesto_t1.is_file():
        with ruta_manifiesto_t1.open("r", encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    reg = json.loads(ln)
                    if reg.get("conjunto") == oi.CONJUNTO:
                        if reg.get("imagen"):
                            imgs_t1.add(reg["imagen"].strip().lower())
                        if reg.get("clase") and reg.get("clase") != "desconocido":
                            clases_en_t1.add(reg["clase"])

    tax_oi = json.loads(ruta_tax_oi.read_text(encoding="utf-8"))
    jerarquia = json.loads((dir_meta / "bbox_labels_600_hierarchy.json").read_text(encoding="utf-8"))

    tax_comun = json.loads((RAIZ / "coordinacion" / "taxonomia" / "objetos.json").read_text(encoding="utf-8"))
    clases_tax_activas = {c["id"] for c in tax_comun["clases"]}

    clases_excluidas_t1 = vocab_t1 | clases_en_t1
    mid_a_clase_oov: dict[str, str] = {}
    for clase_tax, lista in tax_oi["clases_detalle"].items():
        if clase_tax in clases_excluidas_t1 or clase_tax not in clases_tax_activas:
            continue
        for elem in lista:
            mid_a_clase_oov[elem["mid"]] = clase_tax
    clases_oov = sorted(set(mid_a_clase_oov.values()))

    mids_sens_map = tax_oi["sensibles"]["mids"]
    mids_sensibles = oi.expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human face"]})
    mids_cabeza = oi.expandir_subarbol(jerarquia, {mids_sens_map["Human head"]})
    mids_matricula = oi.expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})

    excl_s2 = part.autores_s2()
    ids_sellados = {e["id"].lower() for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    desc_meta = Counter()
    validas: dict[str, tuple] = {}
    for subset, csv_p in (
        ("validation", dir_meta / "validation-images-with-rotation.csv"),
        ("train", dir_meta / "train-images-with-rotation.csv"),
    ):
        if not csv_p.is_file():
            raise FileNotFoundError(f"Falta metadato local de imágenes: {csv_p}")
        with csv_p.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            cab = next(r)
            idx = {k: i for i, k in enumerate(cab)}
            i_id = idx["ImageID"]
            i_ap = idx["AuthorProfileURL"]
            i_aut = idx["Author"]
            i_lic = idx["License"]
            i_rot = idx["Rotation"]
            i_md5 = idx["OriginalMD5"]
            i_sz = idx["OriginalSize"]
            i_url = idx["OriginalURL"]
            i_land = idx["OriginalLandingURL"]
            i_tit = idx.get("Title")
            for row in r:
                img_id = row[i_id].strip().lower()
                if not img_id:
                    desc_meta["sin_id"] += 1
                    continue
                if img_id in ids_sellados:
                    desc_meta["sellada_k5_o_s2"] += 1
                    continue
                if img_id in imgs_t1:
                    desc_meta["ya_en_registro_t1"] += 1
                    continue
                if row[i_lic].strip() != oi.LICENCIA_CC_BY_2:
                    desc_meta["licencia_no_cc_by_2"] += 1
                    continue
                autor = row[i_aut].strip()
                ap = row[i_ap].strip()
                if not autor or not ap:
                    desc_meta["sin_autor_o_perfil"] += 1
                    continue
                rot_raw = row[i_rot].strip()
                if rot_raw not in ("0", "0.0"):
                    try:
                        if rot_raw == "" or float(rot_raw) != 0.0:
                            desc_meta["rotacion_no_cero"] += 1
                            continue
                    except ValueError:
                        desc_meta["rotacion_no_cero"] += 1
                        continue
                clave = part.clave_autor(img_id, ap)
                rol_img = part.rol(clave, subset, excluidos=excl_s2)
                if rol_img == "excluida_autor_s2":
                    desc_meta["autor_en_s2"] += 1
                    continue
                if rol_img not in ROLES_T1B:
                    desc_meta["rol_sin_uso_o_piloto"] += 1
                    continue
                res_a = part.resumen(clave)
                sz_raw = row[i_sz].strip()
                tit = row[i_tit].strip() if i_tit is not None else ""
                validas[img_id] = (
                    subset,
                    rol_img,
                    clave,
                    res_a,
                    part.cubeta_de_resumen(res_a),
                    autor,
                    ap,
                    row[i_md5].strip(),
                    int(sz_raw) if sz_raw.isdigit() else None,
                    row[i_url].strip(),
                    row[i_land].strip(),
                    tit,
                )

    c_act = privacidad._clases_activas_ids()
    c_exc = privacidad._clases_excluidas_ids()
    mids_interes = set(mid_a_clase_oov) | mids_sensibles

    desc_cajas_motivo = Counter()
    desc_cajas_clase: dict[str, Counter] = defaultdict(Counter)
    reg_priv = privacidad.RegistroDescartes()
    cands_por_rol_clase: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for csv_p in (
        dir_meta / "validation-annotations-bbox.csv",
        dir_meta / "oidv6-train-annotations-bbox.csv",
    ):
        if not csv_p.is_file():
            raise FileNotFoundError(f"Falta metadato local de cajas: {csv_p}")
        img_act: str | None = None
        cajas_obj: list[tuple] = []
        cajas_sens: list[privacidad.CajaSensible] = []
        sens_bad = False

        def cerrar(iid: str) -> None:
            if not cajas_obj:
                return
            if sens_bad:
                desc_cajas_motivo["imagen_caja_sensible_invalida"] += len(cajas_obj)
                for cl, *_ in cajas_obj:
                    desc_cajas_clase[cl]["imagen_caja_sensible_invalida"] += 1
                return
            _, rol_img, clave, res_a, *_ = validas[iid]
            mejor_por_c: dict[str, tuple[float, dict]] = {}
            for cl, mid, src, xywh, xyxy in cajas_obj:
                ev = privacidad.evaluar_recorte(
                    xywh,
                    cajas_sens,
                    clase=cl,
                    registro=reg_priv,
                    clases_activas=c_act,
                    clases_excluidas=c_exc,
                )
                if ev["descartada"]:
                    mot = str(ev.get("motivo") or "privacidad_a5")
                    desc_cajas_motivo[mot] += 1
                    desc_cajas_clase[cl][mot] += 1
                    continue
                area = xywh[2] * xywh[3]
                prev = mejor_por_c.get(cl)
                if prev is None or area > prev[0]:
                    mejor_por_c[cl] = (
                        area,
                        {
                            "imagen": iid,
                            "clave_autor": clave,
                            "resumen_autor": res_a,
                            "clase": cl,
                            "clase_origen": mid,
                            "source": src,
                            "origen_etiqueta": f"humana-{src}",
                            "caja": [round(v, 6) for v in xyxy],
                            "caja_xywh": [round(v, 6) for v in xywh],
                            "solape_persona": float(ev["solape_persona"]),
                            "caja_id": f"{-area:012.6f}:{mid}:{xyxy[0]:.4f}:{xyxy[2]:.4f}",
                        },
                    )
            for cl, (_, c_obj) in mejor_por_c.items():
                cands_por_rol_clase[(rol_img, cl)].append(c_obj)

        with csv_p.open("r", encoding="utf-8", newline="") as f:
            r = csv.reader(f)
            cab = next(r)
            idx = {k: i for i, k in enumerate(cab)}
            i_id, i_src, i_lbl, i_conf = idx["ImageID"], idx["Source"], idx["LabelName"], idx["Confidence"]
            i_x0, i_x1, i_y0, i_y1 = idx["XMin"], idx["XMax"], idx["YMin"], idx["YMax"]
            i_grp, i_dep = idx["IsGroupOf"], idx["IsDepiction"]

            for row in r:
                mid = row[i_lbl]
                if mid not in mids_interes:
                    continue
                iid = row[i_id].strip().lower()
                meta = validas.get(iid)
                if meta is None:
                    continue
                if iid != img_act:
                    if img_act is not None:
                        cerrar(img_act)
                    img_act = iid
                    cajas_obj = []
                    cajas_sens = []
                    sens_bad = False

                if mid in mids_sensibles:
                    try:
                        x0, x1, y0, y1 = float(row[i_x0]), float(row[i_x1]), float(row[i_y0]), float(row[i_y1])
                        if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                            raise ValueError("rango")
                        t = (
                            "matricula"
                            if mid in mids_matricula
                            else "rostro"
                            if mid in mids_rostro
                            else "cabeza"
                            if mid in mids_cabeza
                            else "persona"
                        )
                        cajas_sens.append(privacidad.CajaSensible((x0, y0, x1 - x0, y1 - y0), tipo=t))
                    except ValueError:
                        sens_bad = True
                    continue

                cl = mid_a_clase_oov[mid]
                if row[i_conf] != "1":
                    desc_cajas_motivo["confidence_distinta_1"] += 1
                    desc_cajas_clase[cl]["confidence_distinta_1"] += 1
                    continue
                if row[i_grp] != "0":
                    desc_cajas_motivo["is_group_of"] += 1
                    desc_cajas_clase[cl]["is_group_of"] += 1
                    continue
                if row[i_dep] != "0":
                    desc_cajas_motivo["is_depiction"] += 1
                    desc_cajas_clase[cl]["is_depiction"] += 1
                    continue
                src = row[i_src]
                if src != "xclick":
                    desc_cajas_motivo["no_xclick"] += 1
                    desc_cajas_clase[cl]["no_xclick"] += 1
                    continue
                try:
                    x0, x1, y0, y1 = float(row[i_x0]), float(row[i_x1]), float(row[i_y0]), float(row[i_y1])
                    if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                        raise ValueError("rango")
                    w, h = x1 - x0, y1 - y0
                except ValueError:
                    desc_cajas_motivo["caja_invalida"] += 1
                    desc_cajas_clase[cl]["caja_invalida"] += 1
                    continue
                if min(w, h) < oi.LADO_MIN or (w * h) < oi.AREA_MIN:
                    desc_cajas_motivo["tamano_menor_minimo"] += 1
                    desc_cajas_clase[cl]["tamano_menor_minimo"] += 1
                    continue
                cajas_obj.append((cl, mid, src, (x0, y0, w, h), [x0, x1, y0, y1]))

            if img_act is not None:
                cerrar(img_act)

    # Selección determinista con topes de particiones_f1 + tope global <= 120 por clase
    cola_por_img: dict[str, dict] = {}
    resumen_clases: dict[str, dict] = {}
    tot_objetivo_rol = Counter()
    tot_cola_rol = Counter()

    for cl in clases_oov:
        sel_base = {r: part.seleccionar(cands_por_rol_clase.get((r, cl), []), r) for r in ROLES_T1B}
        topes = _topes_por_rol_para_clase(len(sel_base["calibracion"]), len(sel_base["desarrollo"]))
        info_c = {}
        for r in ROLES_T1B:
            lim = part.LIMITES[r]
            objetivo = topes[r]
            tope_cola = min(lim["por_clase"], int(math.ceil(objetivo * FACTOR_RESERVA))) if objetivo > 0 else 0
            cands = sorted(cands_por_rol_clase.get((r, cl), []), key=lambda x: (part.orden(x["imagen"]), x["caja_id"]))
            por_aut: Counter[str] = Counter()
            vistas: set[str] = set()
            n_sel = 0
            for c in cands:
                if n_sel >= tope_cola:
                    break
                if c["imagen"] in vistas or por_aut[c["clave_autor"]] >= lim["por_autor_y_clase"]:
                    continue
                vistas.add(c["imagen"])
                por_aut[c["clave_autor"]] += 1
                iid = c["imagen"]
                meta = validas[iid]
                reg_img = cola_por_img.get(iid)
                if reg_img is None:
                    reg_img = {
                        "imagen": iid,
                        "subset": meta[0],
                        "fuente": f"openimages-v7-{meta[0]}",
                        "particion": meta[1],
                        "grupo": f"autor:{meta[3]}",
                        "cubeta": meta[4],
                        "instancia_fisica": f"oi:{iid}",
                        "autor": meta[5],
                        "autor_url": meta[6],
                        "original_md5": meta[7],
                        "original_size": meta[8],
                        "original_url": meta[9],
                        "landing_url": meta[10],
                        "titulo": meta[11],
                        "orden_v2": part.orden(iid),
                        "recortes": [],
                    }
                    cola_por_img[iid] = reg_img
                es_primaria = n_sel < objetivo
                reg_img["recortes"].append(
                    {
                        "clase": cl,
                        "clase_origen": c["clase_origen"],
                        "origen_etiqueta": c["origen_etiqueta"],
                        "caja": c["caja"],
                        "caja_xywh": c["caja_xywh"],
                        "solape_persona": c["solape_persona"],
                        "en_seleccion_primaria": es_primaria,
                        "posicion_clase_rol": n_sel,
                        "tope_objetivo_rol_clase": objetivo,
                    }
                )
                if es_primaria:
                    tot_objetivo_rol[r] += 1
                tot_cola_rol[r] += 1
                n_sel += 1

            info_c[r] = {
                "elegibles_limpios": len(cands),
                "disponibles_particion": len(sel_base[r]),
                "objetivo_con_tope_120": objetivo,
                "en_cola_con_reserva": n_sel,
            }
        resumen_clases[cl] = info_c

    ordenadas = sorted(
        cola_por_img.values(),
        key=lambda x: (
            0 if any(rc["en_seleccion_primaria"] for rc in x["recortes"]) else 1,
            PRIORIDAD_ROLES[x["particion"]],
            x["orden_v2"],
        ),
    )

    dir_local.mkdir(parents=True, exist_ok=True)
    ruta_cola = dir_local / "cola-t1b-negativos.jsonl"
    tmp_cola = ruta_cola.with_suffix(".jsonl.part")
    with tmp_cola.open("w", encoding="utf-8") as f:
        for it in ordenadas:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp_cola, ruta_cola)

    tot_objetivo = sum(tot_objetivo_rol.values())
    clases_con_datos = sum(1 for cl in clases_oov if sum(resumen_clases[cl][r]["objetivo_con_tope_120"] for r in ROLES_T1B) > 0)
    imgs_primarias = sum(1 for x in ordenadas if any(rc["en_seleccion_primaria"] for rc in x["recortes"]))

    descartes_info = {
        "hito": "F2-T1b-D",
        "fase_registro": "metadatos_y_privacidad_a5_prerregistro",
        "descartes_imagenes_metadatos": dict(sorted(desc_meta.items())),
        "descartes_cajas_por_motivo": dict(sorted(desc_cajas_motivo.items())),
        "privacidad_primaria_a5": reg_priv.resumen(),
        "descartes_cajas_por_clase": {cl: dict(sorted(cnt.items())) for cl, cnt in sorted(desc_cajas_clase.items())},
        "descartes_descarga_y_dedup": {"pendiente_autorizacion_hosts_f2": True},
    }
    dir_informes.mkdir(parents=True, exist_ok=True)
    (dir_informes / "descartes.json").write_text(json.dumps(descartes_info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    resumen_vol = {
        "hito": "F2-T1b-D",
        "protocolo": "docs/axiom3/plan-t1b.md §2.1",
        "estado": "cola_determinista_lista_pendiente_descarga_s3",
        "particion_test_tocada": False,
        "bytes_http_consumidos": 0,
        "clases_fuera_vocabulario_totales": len(clases_oov),
        "clases_con_objetivo_gt_0": clases_con_datos,
        "min_clases_requerido": MIN_CLASES_OOV,
        "max_por_clase_requerido": MAX_POR_CLASE_TOTAL,
        "rango_total_requerido": [MIN_TOTAL_RECORTES, MAX_TOTAL_RECORTES],
        "recortes_objetivo_totales": tot_objetivo,
        "recortes_objetivo_por_rol": {r: tot_objetivo_rol[r] for r in ROLES_T1B},
        "recortes_en_cola_con_reserva": sum(tot_cola_rol.values()),
        "imagenes_unicas_primarias": imgs_primarias,
        "imagenes_unicas_con_reserva": len(ordenadas),
        "estimacion_descarga_s3_gb_primarias": round(imgs_primarias * 287096.0 / (1024**3), 3),
        "segundos_reloj": round(time.monotonic() - t0, 2),
        "segundos_cpu": round(time.process_time() - tc0, 2),
        "por_clase": resumen_clases,
    }
    (dir_informes / "resumen-volumen.json").write_text(json.dumps(resumen_vol, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in resumen_vol.items() if k != "por_clase"}


def descargar_y_ensamblar(
    dir_local: Path = DIR_LOCAL_DEFECTO,
    dir_informes: Path = CARPETA,
    *,
    ruta_presupuesto: Path = oi.RUTA_PRESUPUESTO,
    ruta_manifiesto_t1: Path = RUTA_MANIFIESTO_T1,
    base_url_s3: str = fab.BASE_URL_S3,
    max_reloj_tanda_s: float = 420.0,
    max_bytes_trabajo: int = 18 * 1024 * 1024 * 1024,
) -> dict:
    """Descarga imágenes autorizadas por presupuesto.json, verifica MD5/dHash/PNG y emite manifiesto fila-f1/1."""
    t0 = time.monotonic()
    tc0 = time.process_time()

    # Comprobación estricta contra coordinacion/presupuesto.json (no se elude nunca)
    oi.exigir_condiciones_openimages("train", 1, ruta_presupuesto=ruta_presupuesto)
    hosts_d2 = oi.hosts_autorizados_presupuesto(ruta_presupuesto=ruta_presupuesto, carril="antigravity", proposito="datos")
    oi.validar_host_autorizado(base_url_s3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)

    ruta_cola = dir_local / "cola-t1b-negativos.jsonl"
    if not ruta_cola.is_file():
        raise FileNotFoundError(f"Falta la cola determinista {ruta_cola}; ejecuta primero --solo-cola.")

    dir_recortes = dir_local / "recortes"
    dir_recortes.mkdir(parents=True, exist_ok=True)
    ruta_resultados = dir_local / "resultados_t1b.jsonl"
    ruta_estado = dir_local / "estado_descarga_t1b.json"

    procesadas, estado_prev = fab._cargar_checkpoint(ruta_resultados, ruta_estado)
    bytes_prev = int(estado_prev.get("bytes_http_acumulados", 0))
    cpu_prev = float(estado_prev.get("segundos_cpu_acumulados", 0.0))
    rel_prev = float(estado_prev.get("segundos_reloj_acumulados", 0.0))

    presupuesto = oi.PresupuestoBytes(max(1, max_bytes_trabajo - bytes_prev))
    cola = [json.loads(ln) for ln in ruta_cola.read_text(encoding="utf-8").splitlines() if ln.strip()]

    # Contadores acumulados para parar por clase/rol cuando cubrimos el objetivo (sin descargar exceso)
    aceptados_rc: Counter[tuple[str, str]] = Counter()
    aceptados_rcg: Counter[tuple[str, str, str]] = Counter()
    for reg in procesadas.values():
        if reg.get("estado") != "ok":
            continue
        for rc in reg.get("recortes_guardados", []):
            aceptados_rc[(reg["particion"], rc["clase"])] += 1
            aceptados_rcg[(reg["particion"], rc["clase"], reg["grupo"])] += 1

    pendientes: list[dict] = []
    for it in cola:
        if it["imagen"] in procesadas:
            continue
        # Solo descargar si al menos un recorte todavía hace falta para su tope objetivo
        necesita = False
        for rc in it["recortes"]:
            rol, cl, gr = it["particion"], rc["clase"], it["grupo"]
            lim = part.LIMITES[rol]
            tope_obj = rc.get("tope_objetivo_rol_clase", lim["por_clase"])
            if aceptados_rc[(rol, cl)] < tope_obj and aceptados_rcg[(rol, cl, gr)] < lim["por_autor_y_clase"]:
                necesita = True
                break
        if necesita:
            pendientes.append(it)

    url_orig = fab.BASE_URL_S3
    fab.BASE_URL_S3 = base_url_s3
    desc_dl = Counter()
    desc_dl_clase: dict[str, Counter] = defaultdict(Counter)
    completo = True
    nuevas = 0

    def _descargar(it: dict):
        cuerpo, err, brec, intentos = fab._descargar_bytes_s3(
            it["imagen"],
            it["subset"],
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
        )
        return it, cuerpo, err, brec, intentos

    try:
        with ruta_resultados.open("a", encoding="utf-8") as f_res, ThreadPoolExecutor(max_workers=4) as pool:
            for ini in range(0, len(pendientes), 16):
                if (time.monotonic() - t0) >= max_reloj_tanda_s or presupuesto.restante() <= 1024 * 1024:
                    completo = False
                    break
                # Filtrar bloque dinámicamente respecto a aceptados actuales
                bloque_req = []
                for it in pendientes[ini : ini + 16]:
                    for rc in it["recortes"]:
                        rol, cl, gr = it["particion"], rc["clase"], it["grupo"]
                        lim = part.LIMITES[rol]
                        if aceptados_rc[(rol, cl)] < rc["tope_objetivo_rol_clase"] and aceptados_rcg[(rol, cl, gr)] < lim["por_autor_y_clase"]:
                            bloque_req.append(it)
                            break
                if not bloque_req:
                    continue

                descargadas = list(pool.map(_descargar, bloque_req))
                for it, cuerpo, err, brec, _ in descargadas:
                    iid = it["imagen"]
                    nuevas += 1
                    if cuerpo is None:
                        reg = {"imagen": iid, "particion": it["particion"], "grupo": it["grupo"], "estado": "error_http", "motivo": err, "bytes_http": brec}
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        desc_dl[err or "error_http"] += 1
                        continue

                    sha_orig = hashlib.sha256(cuerpo).hexdigest()
                    md5_esp = (it.get("original_md5") or "").strip()
                    orig_sz = it.get("original_size")
                    md5_aplica = bool(md5_esp) and (orig_sz is None or len(cuerpo) == int(orig_sz))
                    if md5_aplica:
                        md5_real = base64.b64encode(hashlib.md5(cuerpo).digest()).decode("ascii")
                        if md5_real != md5_esp:
                            reg = {"imagen": iid, "particion": it["particion"], "grupo": it["grupo"], "estado": "descartada", "motivo": "md5_original_invalido", "bytes_http": brec}
                            f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                            procesadas[iid] = reg
                            desc_dl["md5_original_invalido"] += 1
                            continue
                    try:
                        im = Image.open(io.BytesIO(cuerpo))
                        im.load()
                        rgb = im.convert("RGB")
                    except Exception:
                        reg = {"imagen": iid, "particion": it["particion"], "grupo": it["grupo"], "estado": "descartada", "motivo": "imagen_corrupta", "bytes_http": brec}
                        f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                        procesadas[iid] = reg
                        desc_dl["imagen_corrupta"] += 1
                        continue

                    dh_orig = huellas.a_hex(huellas.dhash(rgb))
                    w_o, h_o = rgb.size
                    recs_ok = []
                    for idx_c, rc in enumerate(it["recortes"]):
                        rol, cl, gr = it["particion"], rc["clase"], it["grupo"]
                        lim = part.LIMITES[rol]
                        if aceptados_rc[(rol, cl)] >= rc["tope_objetivo_rol_clase"] or aceptados_rcg[(rol, cl, gr)] >= lim["por_autor_y_clase"]:
                            continue
                        x0, x1, y0, y1 = rc["caja"]
                        px0 = max(0, int(round(x0 * w_o)))
                        py0 = max(0, int(round(y0 * h_o)))
                        px1 = min(w_o, max(px0 + 1, int(round(x1 * w_o))))
                        py1 = min(h_o, max(py0 + 1, int(round(y1 * h_o))))
                        rec_im = rgb.crop((px0, py0, px1, py1))
                        dest = dir_recortes / rol / f"{iid}_{idx_c}.png"
                        sha_png, tam_png = fab._guardar_png_sin_icc_atomico(rec_im, dest)
                        recs_ok.append(
                            {
                                "n_caja": idx_c,
                                "clase": cl,
                                "clase_origen": rc["clase_origen"],
                                "origen_etiqueta": rc["origen_etiqueta"],
                                "caja": rc["caja"],
                                "solape_persona": rc["solape_persona"],
                                "sha256_png": sha_png,
                                "bytes_png": tam_png,
                            }
                        )
                        aceptados_rc[(rol, cl)] += 1
                        aceptados_rcg[(rol, cl, gr)] += 1

                    reg = {
                        "imagen": iid,
                        "subset": it["subset"],
                        "particion": it["particion"],
                        "grupo": it["grupo"],
                        "sha256_original": sha_orig,
                        "dhash": dh_orig,
                        "md5_aplicable": md5_aplica,
                        "bytes_http": brec,
                        "estado": "ok" if recs_ok else "descartada",
                        "recortes_guardados": recs_ok,
                    }
                    f_res.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    procesadas[iid] = reg
                f_res.flush()
    finally:
        fab.BASE_URL_S3 = url_orig

    dt_r = round(time.monotonic() - t0, 2)
    dt_c = round(time.process_time() - tc0, 2)
    tel = {
        "completo": completo,
        "bytes_http_tanda": presupuesto.consumidos,
        "bytes_http_acumulados": bytes_prev + presupuesto.consumidos,
        "segundos_reloj_tanda": dt_r,
        "segundos_reloj_acumulados": round(rel_prev + dt_r, 2),
        "segundos_cpu_tanda": dt_c,
        "segundos_cpu_acumulados": round(cpu_prev + dt_c, 2),
        "memoria_rss_max_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "originales_en_disco": 0,
    }
    tmp_est = ruta_estado.with_suffix(".json.part")
    tmp_est.write_text(json.dumps(tel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_est, ruta_estado)

    if not completo:
        return {"estado": "parcial_reanudar", "telemetria": tel}

    # Ensamblaje final determinista: dedup dHash (Hamming <= 6) contra registro-t1 e inter-roles, y tope <= 120/clase
    import numpy as np

    desc_dl = Counter(
        (r.get("motivo") or "descartada")
        for r in procesadas.values()
        if r.get("estado") != "ok"
    )

    dhash_por_rol: dict[str, list[int]] = defaultdict(list)
    sha_orig_rol: dict[str, set[str]] = {}
    filas_t1: list[dict] = []
    clases_en_t1: set[str] = set()
    if ruta_manifiesto_t1.is_file():
        with ruta_manifiesto_t1.open("r", encoding="utf-8") as f:
            for ln in f:
                if ln.strip():
                    reg = json.loads(ln)
                    filas_t1.append(reg)
                    if reg.get("conjunto") == oi.CONJUNTO and reg.get("clase") and reg.get("clase") != "desconocido":
                        clases_en_t1.add(reg["clase"])
                    if reg.get("dhash"):
                        dhash_por_rol[reg["particion"]].append(int(reg["dhash"], 16))
                    if reg.get("sha256_original"):
                        sha_orig_rol.setdefault(reg["sha256_original"], set()).add(reg["particion"])

    arr_dhash_rol: dict[str, np.ndarray] = {
        r: np.array(vals, dtype=np.uint64) for r, vals in dhash_por_rol.items()
    }
    buf_dhash_rol: dict[str, list[int]] = defaultdict(list)

    meta_por_img = {it["imagen"]: it for it in cola}
    candidatas_ok = sorted(
        (r for r in procesadas.values() if r.get("estado") == "ok" and r.get("recortes_guardados")),
        key=lambda r: (PRIORIDAD_ROLES[r["particion"]], part.orden(r["imagen"])),
    )

    excl_s2 = part.autores_s2()
    sha_rol: dict[str, set[str]] = {}
    conteo_clase_total: Counter[str] = Counter()
    conteo_rc: Counter[tuple[str, str]] = Counter()
    conteo_rcg: Counter[tuple[str, str, str]] = Counter()
    descartes_ens: Counter[str] = Counter()

    filas_finales: list[dict] = []
    imgs_usadas: set[str] = set()
    for reg in candidatas_ok:
        iid = reg["imagen"]
        rol = reg["particion"]
        dh_int = int(reg["dhash"], 16)
        dh_u64 = np.uint64(dh_int)
        if reg["sha256_original"] in sha_orig_rol and rol not in sha_orig_rol[reg["sha256_original"]]:
            descartes_ens["sha256_original_en_otro_rol"] += 1
            continue
        es_dup_dhash = False
        for r_v in set(arr_dhash_rol) | set(buf_dhash_rol):
            if r_v == rol:
                continue
            arr = arr_dhash_rol.get(r_v)
            if arr is not None and len(arr) > 0:
                if np.any(huellas._popcount(arr ^ dh_u64) <= huellas.HAMMING_MAX):
                    es_dup_dhash = True
                    break
            for d_v in buf_dhash_rol.get(r_v, ()):
                if deduplicar.distancia_hamming(dh_int, d_v) <= huellas.HAMMING_MAX:
                    es_dup_dhash = True
                    break
            if es_dup_dhash:
                break
        if es_dup_dhash:
            descartes_ens["casi_duplicado_dhash_inter_rol"] += 1
            continue
        meta = meta_por_img[iid]
        añadida = False
        for rc in reg["recortes_guardados"]:
            cl = rc["clase"]
            if cl in clases_en_t1:
                descartes_ens["clase_ya_presente_en_registro_t1"] += 1
                desc_dl_clase[cl]["clase_ya_presente_en_registro_t1"] += 1
                continue
            lim = part.LIMITES[rol]
            if conteo_clase_total[cl] >= MAX_POR_CLASE_TOTAL:
                descartes_ens["tope_120_por_clase"] += 1
                desc_dl_clase[cl]["tope_120_por_clase"] += 1
                continue
            if conteo_rc[(rol, cl)] >= lim["por_clase"] or conteo_rcg[(rol, cl, reg["grupo"])] >= lim["por_autor_y_clase"]:
                descartes_ens["tope_particion"] += 1
                continue
            # Evitar mismo SHA-256 de PNG en dos roles distintos
            if rc["sha256_png"] in sha_rol and rol not in sha_rol[rc["sha256_png"]]:
                descartes_ens["sha256_png_en_otro_rol"] += 1
                continue
            fila_out, err_f = fila_f1.desde_openimages(
                image_id=iid,
                n_caja=rc["n_caja"],
                subset=reg["subset"],
                author_profile_url=meta["autor_url"],
                clase=cl,
                label_name=rc["clase_origen"],
                caja=rc["caja"],
                csv={"Source": "xclick", "IsGroupOf": "0", "IsDepiction": "0", "Confidence": "1"},
                sha256_png=rc["sha256_png"],
                dhash_original=reg["dhash"],
                solape_persona=rc["solape_persona"],
                excluidos=excl_s2,
                sha256_original=reg["sha256_original"],
            )
            if err_f or fila_out is None:
                descartes_ens[f"fila_f1_{err_f}"] += 1
                continue
            fila_out["atribucion"] = "atribuciones-t1b-negativos.jsonl"
            fila_out["privacidad"]["metodo"] = "cajas_oficiales_a5"
            filas_finales.append(fila_out)
            conteo_clase_total[cl] += 1
            conteo_rc[(rol, cl)] += 1
            conteo_rcg[(rol, cl, reg["grupo"])] += 1
            sha_rol.setdefault(rc["sha256_png"], set()).add(rol)
            añadida = True
        if añadida:
            buf_dhash_rol[rol].append(dh_int)
            sha_orig_rol.setdefault(reg["sha256_original"], set()).add(rol)
            imgs_usadas.add(iid)

    aud = auditar_f1.auditar(filas_finales, con_huellas=False)
    if not aud["ok"]:
        raise RuntimeError(f"Auditoría F1 sin huellas falló: {aud['errores']}")
    aud_comb = auditar_f1.auditar(filas_t1 + filas_finales, con_huellas=False) if filas_t1 else aud
    if not aud_comb["ok"]:
        raise RuntimeError(f"Auditoría F1 combinada T1+T1b sin huellas falló: {aud_comb['errores']}")

    ruta_man = dir_informes / "manifiesto-t1b-negativos.jsonl"
    ruta_atr = dir_informes / "atribuciones-t1b-negativos.jsonl"
    ruta_man.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_finales), encoding="utf-8")
    atribs = [
        fila_f1.atribucion(
            image_id=iid,
            author=meta_por_img[iid]["autor"],
            author_profile_url=meta_por_img[iid]["autor_url"],
            original_landing_url=meta_por_img[iid]["landing_url"],
            titulo=meta_por_img[iid].get("titulo", ""),
        )
        for iid in sorted(imgs_usadas)
    ]
    ruta_atr.write_text("".join(json.dumps(a, ensure_ascii=False) + "\n" for a in atribs), encoding="utf-8")

    # Actualizar descartes.json y resumen-volumen.json con las cifras finales
    ruta_desc = dir_informes / "descartes.json"
    desc_prev = json.loads(ruta_desc.read_text(encoding="utf-8")) if ruta_desc.is_file() else {}
    desc_prev["fase_registro"] = "completo"
    desc_prev["descartes_descarga_y_dedup"] = {
        "http_y_validacion": dict(sorted(desc_dl.items())),
        "ensamblaje_y_topes": dict(sorted(descartes_ens.items())),
        "por_clase_descarga_y_topes": {cl: dict(sorted(cnt.items())) for cl, cnt in sorted(desc_dl_clase.items())},
    }
    ruta_desc.write_text(json.dumps(desc_prev, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    por_cl_final = {
        cl: {r: conteo_rc[(r, cl)] for r in ROLES_T1B} | {"total": conteo_clase_total[cl]}
        for cl in sorted(conteo_clase_total)
    }
    resumen_final = {
        "hito": "F2-T1b-D",
        "estado": "completo",
        "clases_activas": len(conteo_clase_total),
        "recortes_totales": len(filas_finales),
        "imagenes_unicas": len(imgs_usadas),
        "por_rol": aud["por_rol"],
        "auditoria_k3_sin_huellas_ok": aud["ok"],
        "auditoria_k3_combinada_t1_t1b_sin_huellas_ok": aud_comb["ok"],
        "filas_combinadas_t1_t1b": aud_comb["filas"],
        "manifiesto_sha256": axiom3.sha256_archivo(ruta_man),
        "atribuciones_sha256": axiom3.sha256_archivo(ruta_atr),
        "telemetria": tel,
        "por_clase": por_cl_final,
    }
    (dir_informes / "resumen-volumen.json").write_text(json.dumps(resumen_final, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {k: v for k, v in resumen_final.items() if k != "por_clase"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--solo-cola", action="store_true", help="Solo construye cola determinista e informes desde metadatos locales (0 HTTP).")
    ap.add_argument("--descargar", action="store_true", help="Descarga y ensambla el manifiesto final respetando presupuesto.json.")
    ap.add_argument("--dir-meta", type=Path, default=DIR_META_DEFECTO)
    ap.add_argument("--dir-local", type=Path, default=DIR_LOCAL_DEFECTO)
    ap.add_argument("--dir-informes", type=Path, default=CARPETA)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=420.0)
    args = ap.parse_args()

    if args.solo_cola:
        res = construir_cola_y_disponibilidad(args.dir_meta, args.dir_local, args.dir_informes)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    if args.descargar:
        res = descargar_y_ensamblar(args.dir_local, args.dir_informes, max_reloj_tanda_s=args.max_reloj_tanda_s)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
