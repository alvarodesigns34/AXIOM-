"""Análisis real de metadatos completos de Open Images V7 train y solapamiento de autores con validation (F1-D1).

Cumple estrictamente las reglas F1:
- Solo HTTPS y hosts autorizados desde coordinacion/presupuesto.json (storage.googleapis.com).
- Nunca descarga ni lee la partición test (reservada para S2 sellado).
- Aplica exactamente las mismas reglas de licencia (CC-BY-2.0, autor no vacío), orientación (Rotation == 0.0),
  privacidad conservadora A3.2/A5 (caja sensible inválida descarta imagen entera; solape persona >= 0,1;
  intersección > 0 con rostro/cabeza/matrícula/documento/arma) y tamaño mínimo (lado >= 0,08, área >= 0,01).
- Mide solapamiento real de AuthorProfileURL entre train y validation.
- Evalúa alternativas cuantificadas de partición disjunta por autor para calibracion, desarrollo y piloto_maestros.
- Genera un índice estratificado local (fuera de git) y el plan ~20 000 recortes (JSON en git) con <= 3/autor/clase.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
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
import privacidad  # noqa: E402
import sellado  # noqa: E402

MAX_BYTES_TRAIN_CAJAS = 4 * 1024 * 1024 * 1024  # 4 GB (oidv6-train-annotations-bbox.csv ~2.2 GB)
MAX_POR_AUTOR_CLASE = 3
TOPE_CANDIDATAS_POR_CLASE = 400


def bucket_autor(autor_url: str) -> int:
    return int(hashlib.sha256(autor_url.encode("utf-8")).hexdigest()[:8], 16) % 100


def _clave_orden(img_id: str, semilla: int) -> str:
    return hashlib.sha256(f"{semilla}:{img_id}".encode("utf-8")).hexdigest()


def cargar_autores_validation(ruta_val_csv: Path) -> tuple[set[str], int]:
    autores: set[str] = set()
    filas = 0
    with ruta_val_csv.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            filas += 1
            ap = (row.get("AuthorProfileURL") or "").strip()
            if ap:
                autores.add(ap)
    return autores, filas


def cargar_imagenes_train_validas(
    ruta_train_csv: Path,
    autores_val: set[str],
    ids_sellados: set[str],
) -> tuple[dict[str, tuple], dict]:
    """Devuelve img_id -> (autor, autor_url, en_val, original_md5, original_size, original_url, landing_url)."""
    validas: dict[str, tuple] = {}
    est = Counter()
    autores_train_totales: set[str] = set()
    autores_train_validos: set[str] = set()
    autores_solapados_val: set[str] = set()

    with ruta_train_csv.open("r", encoding="utf-8", newline="") as f:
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
            ap = row[i_ap].strip()
            if ap:
                autores_train_totales.add(ap)
                if ap in autores_val:
                    autores_solapados_val.add(ap)
            if img_id in ids_sellados:
                est["selladas_descartadas"] += 1
                continue
            orig_url = row[i_url].strip()
            land_url = row[i_land].strip()
            if not land_url and not orig_url:
                est["sin_url"] += 1
                continue
            if row[i_lic].strip() != oi.LICENCIA_CC_BY_2:
                est["licencia_no_cc_by_2"] += 1
                continue
            autor = row[i_aut].strip()
            if not autor or not ap:
                est["sin_autor_o_perfil"] += 1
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

            en_val = ap in autores_val
            if en_val:
                est["validas_con_autor_en_validation"] += 1
            else:
                est["validas_autor_disjunto_validation"] += 1

            autores_train_validos.add(ap)
            sz_raw = row[i_sz].strip()
            orig_size = int(sz_raw) if sz_raw.isdigit() else None
            validas[img_id] = (autor, ap, en_val, row[i_md5].strip(), orig_size, orig_url, land_url)

    resumen = {
        **dict(est),
        "imagenes_validas_totales": len(validas),
        "autores_train_totales": len(autores_train_totales),
        "autores_train_validos": len(autores_train_validos),
        "autores_validation_totales": len(autores_val),
        "autores_solapados_train_validation": len(autores_solapados_val),
        "proporcion_autores_validation_en_train": round(
            len(autores_solapados_val) / max(1, len(autores_val)), 4
        ),
    }
    return validas, resumen


def analizar_train_completo(
    dir_meta: Path,
    *,
    salida_resumen: Path,
    salida_plan: Path,
    salida_candidatas: Path,
    semilla: int = 20261204,
    objetivo_recortes_plan: int = 20000,
) -> dict:
    t0 = time.monotonic()
    t_cpu0 = time.process_time()

    oi.exigir_condiciones_openimages("train", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto()
    topes = oi.resolver_topes_efectivos(
        max_bytes_total=MAX_BYTES_TRAIN_CAJAS + 64 * 1024 * 1024,
        bytes_prefijo_cajas=MAX_BYTES_TRAIN_CAJAS,
        max_bytes_imagenes_csv=700 * 1024 * 1024,
        max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
    )
    presupuesto = oi.PresupuestoBytes(topes["max_bytes_total"])

    dir_meta.mkdir(parents=True, exist_ok=True)
    rutas_meta = {
        "clases": dir_meta / "oidv7-class-descriptions-boxable.csv",
        "jerarquia": dir_meta / "bbox_labels_600_hierarchy.json",
        "val_imagenes": dir_meta / "validation-images-with-rotation.csv",
        "train_imagenes": dir_meta / "train-images-with-rotation.csv",
        "train_cajas": dir_meta / "oidv6-train-annotations-bbox.csv",
    }

    bytes_descargados = {}
    for clave, url_key, max_b in (
        ("clases", "clases", 2 * 1024 * 1024),
        ("jerarquia", "jerarquia", 2 * 1024 * 1024),
        ("val_imagenes", "validation_imagenes", 64 * 1024 * 1024),
        ("train_cajas", "train_cajas", MAX_BYTES_TRAIN_CAJAS),
    ):
        ruta = rutas_meta[clave]
        if not ruta.is_file() or ruta.stat().st_size == 0:
            b = oi.descargar_archivo_acotado(
                oi.URLS_OFICIALES[url_key],
                ruta,
                presupuesto=presupuesto,
                max_bytes=max_b,
                hosts_autorizados=hosts_d2,
                esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS,
            )
            esp = oi.SHA256_OFICIALES.get(ruta.name)
            if esp and axiom3.sha256_archivo(ruta) != esp:
                raise ValueError(f"SHA-256 inesperado para {ruta.name}")
            bytes_descargados[clave] = b
        else:
            bytes_descargados[clave] = 0

    if not rutas_meta["train_imagenes"].is_file():
        raise FileNotFoundError(f"Falta caché local de {rutas_meta['train_imagenes']}")

    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
    jerarquia = json.loads(rutas_meta["jerarquia"].read_text(encoding="utf-8"))

    mid_a_clase: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase[elem["mid"]] = clase_tax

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

    ids_sellados = {
        e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e
    }

    autores_val, _ = cargar_autores_validation(rutas_meta["val_imagenes"])
    validas, est_imgs = cargar_imagenes_train_validas(rutas_meta["train_imagenes"], autores_val, ids_sellados)

    est_cajas = Counter()
    reg_priv = privacidad.RegistroDescartes()
    clases_activas_set = privacidad._clases_activas_ids()
    clases_excluidas_set = privacidad._clases_excluidas_ids()
    por_clase_total_imgs: Counter[str] = Counter()
    por_clase_total_recortes: Counter[str] = Counter()
    por_clase_autor_conteo: dict[str, Counter[str]] = defaultdict(Counter)
    por_clase_disj_autor_conteo: dict[str, Counter[str]] = defaultdict(Counter)
    por_clase_bucket_eff: dict[str, list[int]] = {c: [0] * 100 for c in set(mid_a_clase.values())}
    candidatas_img: dict[str, dict] = {}
    clases_conteo_cand: Counter[str] = Counter()
    autor_clase_cand: dict[str, Counter[str]] = defaultdict(Counter)

    img_actual: str | None = None
    cajas_obj_actual: list[tuple[str, str, tuple[float, float, float, float]]] = []
    cajas_sens_actual: list[privacidad.CajaSensible] = []
    sens_invalida_actual = False
    vistas_ids: set[str] = set()
    no_contiguas = 0
    cache_bucket: dict[str, int] = {}

    def _bucket_cached(ap: str) -> int:
        b = cache_bucket.get(ap)
        if b is None:
            b = bucket_autor(ap)
            cache_bucket[ap] = b
        return b

    def cerrar_imagen(img_id: str) -> None:
        nonlocal cajas_obj_actual, cajas_sens_actual, sens_invalida_actual
        if not cajas_obj_actual:
            return
        if sens_invalida_actual:
            est_cajas["imagenes_descartadas_caja_sensible_invalida"] += 1
            return
        autor, ap, en_val, orig_md5, orig_size, orig_url, land_url = validas[img_id]
        b_aut = _bucket_cached(ap)

        recortes_aceptados: list[dict] = []
        clases_en_img: set[str] = set()
        for clase, mid, caja in cajas_obj_actual:
            res_priv = privacidad.evaluar_recorte(
                caja,
                cajas_sens_actual,
                clase=clase,
                registro=reg_priv,
                clases_activas=clases_activas_set,
                clases_excluidas=clases_excluidas_set,
            )
            if res_priv["descartada"]:
                continue
            est_cajas["recortes_aceptados"] += 1
            recortes_aceptados.append(
                {
                    "clase": clase,
                    "mid_oi": mid,
                    "caja": [round(v, 6) for v in caja],
                    "privacidad": res_priv,
                }
            )
            clases_en_img.add(clase)

        if not recortes_aceptados:
            return

        est_cajas["imagenes_con_recortes_aceptados"] += 1
        if en_val:
            est_cajas["imagenes_aceptadas_autor_en_validation"] += 1
        else:
            est_cajas["imagenes_aceptadas_autor_disjunto_validation"] += 1

        for clase in clases_en_img:
            por_clase_total_imgs[clase] += 1
            por_clase_autor_conteo[clase][ap] += 1
            if not en_val:
                prev = por_clase_disj_autor_conteo[clase][ap]
                por_clase_disj_autor_conteo[clase][ap] = prev + 1
                if prev < MAX_POR_AUTOR_CLASE:
                    por_clase_bucket_eff[clase][b_aut] += 1
        for rec in recortes_aceptados:
            por_clase_total_recortes[rec["clase"]] += 1

        if not en_val:
            aporta = any(
                clases_conteo_cand[c] < TOPE_CANDIDATAS_POR_CLASE and autor_clase_cand[c][ap] < MAX_POR_AUTOR_CLASE
                for c in clases_en_img
            )
            if aporta:
                candidatas_img[img_id] = {
                    "conjunto": oi.CONJUNTO,
                    "id": img_id,
                    "particion": "entrenamiento",
                    "particion_origen": "train",
                    "autor": autor,
                    "autor_url": ap,
                    "grupo": ap,
                    "bucket_autor": b_aut,
                    "licencia": "CC-BY-2.0",
                    "original_md5": orig_md5,
                    "original_size": orig_size,
                    "original_url": orig_url,
                    "landing_url": land_url,
                    "rotacion": 0.0,
                    "clases": sorted(clases_en_img),
                    "recortes": recortes_aceptados,
                }
                for c in clases_en_img:
                    if autor_clase_cand[c][ap] < MAX_POR_AUTOR_CLASE:
                        autor_clase_cand[c][ap] += 1
                        clases_conteo_cand[c] += 1

    mids_interes = set(mid_a_clase) | mids_sensibles
    filas_leidas = 0
    with rutas_meta["train_cajas"].open("r", encoding="utf-8", newline="") as f:
        lector = csv.reader(f)
        cab = next(lector)
        idx = {nombre: i for i, nombre in enumerate(cab)}
        i_id = idx["ImageID"]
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
            if img_id not in validas:
                continue
            if img_id != img_actual:
                if img_actual is not None:
                    cerrar_imagen(img_actual)
                    vistas_ids.add(img_actual)
                if img_id in vistas_ids:
                    no_contiguas += 1
                img_actual = img_id
                cajas_obj_actual = []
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
                    est_cajas["cajas_coordenadas_invalidas"] += 1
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

            if row[i_conf] != "1" or row[i_grp] == "1" or row[i_dep] == "1":
                est_cajas["recortes_grupo_o_dibujo"] += 1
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
                est_cajas["recortes_caja_invalida"] += 1
                continue
            if min(w, h) < oi.LADO_MIN or (w * h) < oi.AREA_MIN:
                est_cajas["recortes_pequenos"] += 1
                continue
            cajas_obj_actual.append((mid_a_clase[mid], mid, (x0, y0, w, h)))

    est_cajas["filas_cajas_leidas"] = filas_leidas
    if img_actual is not None:
        cerrar_imagen(img_actual)

    todas_clases = sorted(set(mid_a_clase.values()))
    por_clase: dict[str, dict] = {}
    for c in todas_clases:
        eff_total = sum(min(MAX_POR_AUTOR_CLASE, n) for n in por_clase_autor_conteo[c].values())
        eff_disj = sum(min(MAX_POR_AUTOR_CLASE, n) for n in por_clase_disj_autor_conteo[c].values())
        buckets = por_clase_bucket_eff[c]
        # Propuesta A (bloques disjuntos por AuthorProfileURL dentro de train-disjunto-val):
        #   0..74 (75 %) entrenamiento
        #   75..82 (8 %) calibracion
        #   83..90 (8 %) desarrollo
        #   91..99 (9 %) piloto_maestros
        ent_a = sum(buckets[0:75])
        cal_a = sum(buckets[75:83])
        dev_a = sum(buckets[83:91])
        pil_a = sum(buckets[91:100])
        # Propuesta B (más presupuesto de piloto/val): 0..69 ent (70%), 70..79 cal (10%), 80..89 dev (10%), 90..99 piloto (10%)
        ent_b = sum(buckets[0:70])
        cal_b = sum(buckets[70:80])
        dev_b = sum(buckets[80:90])
        pil_b = sum(buckets[90:100])
        por_clase[c] = {
            "imagenes_elegibles_total": por_clase_total_imgs[c],
            "recortes_elegibles_total": por_clase_total_recortes[c],
            "autores_unicos_total": len(por_clase_autor_conteo[c]),
            "instancias_efectivas_total_max3": eff_total,
            "autores_unicos_disjuntos_val": len(por_clase_disj_autor_conteo[c]),
            "instancias_efectivas_disjuntas_val_max3": eff_disj,
            "candidatas_en_indice": clases_conteo_cand[c],
            "propuesta_75_8_8_9": {"entrenamiento": ent_a, "calibracion": cal_a, "desarrollo": dev_a, "piloto_maestros": pil_a},
            "propuesta_70_10_10_10": {"entrenamiento": ent_b, "calibracion": cal_b, "desarrollo": dev_b, "piloto_maestros": pil_b},
        }

    # Guardar índice local de candidatas (fuera de git)
    salida_candidatas.parent.mkdir(parents=True, exist_ok=True)
    tmp_cand = salida_candidatas.with_suffix(".jsonl.part")
    with tmp_cand.open("w", encoding="utf-8") as f:
        for img_id in sorted(candidatas_img, key=lambda x: _clave_orden(x, semilla)):
            f.write(json.dumps(candidatas_img[img_id], ensure_ascii=False) + "\n")
    os.replace(tmp_cand, salida_candidatas)

    # Plan estratificado de ~20 000 recortes (equilibrando clases con tope por clase y <= 3/autor/clase)
    # Solo sobre bucket_autor 0..69 (70 % entrenamiento seguro, disjunto de validation y de 70..99).
    ent_candidatas = [c for c in candidatas_img.values() if c["bucket_autor"] < 70]
    ent_candidatas.sort(key=lambda x: _clave_orden(x["id"], semilla))
    plan_recortes_por_clase: Counter[str] = Counter()
    plan_imgs_elegidas = 0
    plan_recortes_total = 0
    cuota_rec_clase = max(220, objetivo_recortes_plan // max(1, len(todas_clases)) + 60)
    for item in ent_candidatas:
        if plan_recortes_total >= objetivo_recortes_plan:
            break
        if any(plan_recortes_por_clase[c] < cuota_rec_clase for c in item["clases"]):
            plan_imgs_elegidas += 1
            for rec in item["recortes"]:
                plan_recortes_por_clase[rec["clase"]] += 1
                plan_recortes_total += 1

    # Resumen agregado
    clases_200_disj = [c for c, v in por_clase.items() if v["instancias_efectivas_disjuntas_val_max3"] >= 200]
    clases_100_disj = [c for c, v in por_clase.items() if v["instancias_efectivas_disjuntas_val_max3"] >= 100]
    clases_50_disj = [c for c, v in por_clase.items() if v["instancias_efectivas_disjuntas_val_max3"] >= 50]
    clases_0_disj = [c for c, v in por_clase.items() if v["instancias_efectivas_disjuntas_val_max3"] == 0]

    def resumir_propuesta(clave: str) -> dict:
        return {
            "clases_ent_ge_200": sum(1 for v in por_clase.values() if v[clave]["entrenamiento"] >= 200),
            "clases_ent_ge_100": sum(1 for v in por_clase.values() if v[clave]["entrenamiento"] >= 100),
            "clases_cal_ge_30": sum(1 for v in por_clase.values() if v[clave]["calibracion"] >= 30),
            "clases_dev_ge_30": sum(1 for v in por_clase.values() if v[clave]["desarrollo"] >= 30),
            "clases_piloto_ge_100": sum(1 for v in por_clase.values() if v[clave]["piloto_maestros"] >= 100),
            "clases_piloto_ge_100_y_dev_ge_30": sum(
                1 for v in por_clase.values() if v[clave]["piloto_maestros"] >= 100 and v[clave]["desarrollo"] >= 30
            ),
            "clases_piloto_ge_100_lista": sorted(
                c for c, v in por_clase.items() if v[clave]["piloto_maestros"] >= 100
            ),
        }

    t_reloj = round(time.monotonic() - t0, 2)
    t_cpu = round(time.process_time() - t_cpu0, 2)

    resumen = {
        "hito": "F1-D1",
        "particion_analizada": "train",
        "particion_test_tocada": False,
        "semilla": semilla,
        "max_por_autor_clase": MAX_POR_AUTOR_CLASE,
        "bytes_descargados_metadatos": bytes_descargados,
        "bytes_http_totales": presupuesto.consumidos,
        "segundos_reloj": t_reloj,
        "segundos_cpu": t_cpu,
        "ids_no_contiguos_en_csv": no_contiguas,
        "metadatos_imagenes": est_imgs,
        "metadatos_cajas": dict(est_cajas),
        "privacidad": reg_priv.resumen(),
        "cobertura_97_clases_openimages": {
            "total_clases_mapeadas": len(todas_clases),
            "clases_ge_200_efectivas_disjuntas_val": len(clases_200_disj),
            "clases_ge_100_efectivas_disjuntas_val": len(clases_100_disj),
            "clases_ge_50_efectivas_disjuntas_val": len(clases_50_disj),
            "clases_con_0_ejemplos": clases_0_disj,
        },
        "simulacion_particiones_disjuntas_por_autor": {
            "propuesta_75_8_8_9": resumir_propuesta("propuesta_75_8_8_9"),
            "propuesta_70_10_10_10": resumir_propuesta("propuesta_70_10_10_10"),
        },
        "indice_local_candidatas": {
            "ruta_local": str(salida_candidatas.relative_to(RAIZ)),
            "imagenes_en_indice": len(candidatas_img),
            "clases_en_indice": sum(1 for n in clases_conteo_cand.values() if n > 0),
            "sha256": axiom3.sha256_archivo(salida_candidatas),
        },
        "por_clase": por_clase,
    }

    plan_doc = {
        "hito": "F1-D1",
        "objetivo_recortes": objetivo_recortes_plan,
        "bucket_entrenamiento_usado": "0..69 (disjunto de validation y de 70..99)",
        "imagenes_planificadas": plan_imgs_elegidas,
        "recortes_planificados": plan_recortes_total,
        "clases_cubiertas": sum(1 for n in plan_recortes_por_clase.values() if n > 0),
        "cuota_recortes_por_clase": cuota_rec_clase,
        "estimacion_transferencia_s3_gb_desde_piloto200": round(plan_imgs_elegidas * 293727.3 / (1024**3), 3),
        "estimacion_vectorizacion_lote1_horas_cpu_265ms": round(plan_recortes_total * 0.265 / 3600.0, 2),
        "recortes_por_clase": dict(sorted(plan_recortes_por_clase.items())),
    }

    salida_resumen.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    salida_plan.write_text(json.dumps(plan_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"resumen_claves": {k: v for k, v in resumen.items() if k != "por_clase"}, "plan": plan_doc}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--metadatos", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta")
    ap.add_argument("--salida-resumen", type=Path, default=CARPETA / "analisis-train-f1.json")
    ap.add_argument("--salida-plan", type=Path, default=CARPETA / "plan-f1-d1-resumen.json")
    ap.add_argument(
        "--salida-candidatas",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta" / "candidatas-train-f1.jsonl",
    )
    args = ap.parse_args()
    out = analizar_train_completo(
        args.metadatos.resolve(),
        salida_resumen=args.salida_resumen.resolve(),
        salida_plan=args.salida_plan.resolve(),
        salida_candidatas=args.salida_candidatas.resolve(),
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
