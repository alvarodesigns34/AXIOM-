"""Medición empírica prerregistrada del recall de EfficientDet-Lite0 sobre cajas humanas (A-F1-2).

Cumple `protocolo-recall-privacidad-a-f1-2.json` y `claude-20261204-decisiones-propietario-f1-antigravity.md`:
- Usa únicamente Open Images V7 `validation` fuera de autores de S2 (`particiones_f1.autores_s2()`),
  `Rotation == 0`, licencia CC-BY-2.0, cajas humanas `xclick` (`IsDepiction != 1`, `IsGroupOf != 1`).
- Orden determinista `particiones_f1.orden(ImageID)` con tope <= 1 imagen por autor y categoría.
- Descarga solo HTTPS sobre `open-images-dataset.s3.amazonaws.com` estrictamente en memoria:
  **CERO imágenes y CERO recortes escritos en disco** en ningún momento.
- Mide por categoría (`Person`, `Human face`, `Human head`):
  - recall a nivel de imagen (al menos una detección `person >= 0,30`),
  - recall a nivel de caja (solape `>= 0,10` con la caja humana oficial),
  - tasa de falsos negativos con intervalo de Wilson 95 % (límite inferior y superior),
  - desglose por área relativa de la caja (`pequena < 2 %`, `media 2-10 %`, `grande >= 10 %`).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import resource
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import particiones_f1 as part  # noqa: E402
import segunda_opinion_efficientdet as se  # noqa: E402
import sellado  # noqa: E402

RUTA_PROTOCOLO = CARPETA / "protocolo-recall-privacidad-a-f1-2.json"
RUTA_INFORME = CARPETA / "informe-recall-privacidad-a-f1-2.json"
DIR_META = RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta"


def wilson_95(k: int, n: int) -> tuple[float, float]:
    """Intervalo de confianza de Wilson al 95 % (z = 1,959964)."""
    if n <= 0:
        return 0.0, 1.0
    z = 1.959963984540054
    p = k / n
    denom = 1.0 + z * z / n
    centro = (p + z * z / (2.0 * n)) / denom
    margen = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return max(0.0, round(centro - margen, 4)), min(1.0, round(centro + margen, 4))


def _commit_protocolo() -> str | None:
    try:
        out = subprocess.check_output(
            ["git", "log", "-n", "1", "--format=%H", "--", str(RUTA_PROTOCOLO.relative_to(RAIZ))],
            cwd=str(RAIZ),
            text=True,
        ).strip()
        return out or None
    except Exception:
        return None


def seleccionar_muestra_validation(protocolo: dict) -> list[dict]:
    """Selecciona determinísticamente la muestra de validation según el protocolo prerregistrado."""
    mids = protocolo["categorias_sensibles"]  # nombre -> mid
    mid_a_nombre = {v: k for k, v in mids.items()}
    obj_por_cat = int(protocolo["muestreo_determinista"]["imagenes_objetivo_por_categoria"])
    max_aut = int(protocolo["muestreo_determinista"]["max_por_autor_y_categoria"])

    excluidos_s2 = set(part.autores_s2())
    ids_sellados = {e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    ruta_imgs = DIR_META / "validation-images-with-rotation.csv"
    ruta_cajas = DIR_META / "validation-annotations-bbox.csv"
    if not ruta_imgs.is_file() or not ruta_cajas.is_file():
        raise FileNotFoundError(f"Faltan CSVs locales de validation en {DIR_META}")

    # 1. Filtrar imágenes válidas de validation (fuera de S2, rotación 0, CC-BY-2.0)
    imgs_validas: dict[str, tuple[str, str]] = {}  # img_id -> (grupo_autor, orden_v2)
    with ruta_imgs.open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        i_id, i_lic, i_rot = idx["ImageID"], idx["License"], idx["Rotation"]
        i_aut = idx["Author"]
        i_url = idx["AuthorProfileURL"]
        for fila in lec:
            if len(fila) <= max(i_id, i_lic, i_rot, i_aut, i_url):
                continue
            img_id = fila[i_id].strip()
            if img_id in ids_sellados:
                continue
            if fila[i_lic].strip() != oi.LICENCIA_CC_BY_2:
                continue
            rot = fila[i_rot].strip()
            if rot not in ("0", "0.0"):
                continue
            clave_aut = part.clave_autor(fila[i_url].strip(), fila[i_aut].strip()) or f"sin_autor:{img_id}"
            if clave_aut in excluidos_s2:
                continue
            imgs_validas[img_id] = (clave_aut, part.orden(img_id))

    # 2. Leer cajas humanas xclick de las 3 categorías sensibles
    cajas_por_img: dict[str, dict[str, list[list[float]]]] = defaultdict(lambda: defaultdict(list))
    with ruta_cajas.open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        i_id, i_src, i_lbl = idx["ImageID"], idx["Source"], idx["LabelName"]
        i_x0, i_x1, i_y0, i_y1 = idx["XMin"], idx["XMax"], idx["YMin"], idx["YMax"]
        i_dep, i_grp = idx["IsDepiction"], idx["IsGroupOf"]
        for fila in lec:
            img_id = fila[i_id].strip()
            if img_id not in imgs_validas:
                continue
            lbl = fila[i_lbl].strip()
            if lbl not in mid_a_nombre:
                continue
            if fila[i_src].strip() != "xclick":
                continue
            if fila[i_dep].strip() == "1" or fila[i_grp].strip() == "1":
                continue
            x0, x1, y0, y1 = float(fila[i_x0]), float(fila[i_x1]), float(fila[i_y0]), float(fila[i_y1])
            if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                continue
            cajas_por_img[img_id][mid_a_nombre[lbl]].append([round(x0, 6), round(x1, 6), round(y0, 6), round(y1, 6)])

    # 3. Selección determinista por orden_v2 con tope <= 1 por autor y categoría
    seleccionadas: dict[str, dict] = {}
    for nombre_cat in sorted(mids):
        candidatas = [
            (imgs_validas[img_id][1], img_id, imgs_validas[img_id][0])
            for img_id, cats in cajas_por_img.items()
            if nombre_cat in cats
        ]
        candidatas.sort(key=lambda x: (x[0], x[1]))
        aut_usados: Counter[str] = Counter()
        elegidas = 0
        for orden_v2, img_id, grp in candidatas:
            if elegidas >= obj_por_cat:
                break
            if aut_usados[grp] >= max_aut:
                continue
            aut_usados[grp] += 1
            elegidas += 1
            if img_id not in seleccionadas:
                seleccionadas[img_id] = {
                    "imagen": img_id,
                    "orden_v2": orden_v2,
                    "categorias_asignadas": {},
                }
            seleccionadas[img_id]["categorias_asignadas"][nombre_cat] = cajas_por_img[img_id][nombre_cat]

    return sorted(seleccionadas.values(), key=lambda x: (x["orden_v2"], x["imagen"]))


def ejecutar_estudio(ruta_protocolo: Path = RUTA_PROTOCOLO, ruta_informe: Path = RUTA_INFORME) -> dict:
    t0 = time.monotonic()
    t_cpu0 = time.process_time()

    protocolo = json.loads(ruta_protocolo.read_text(encoding="utf-8"))
    sha_proto = axiom3.sha256_archivo(ruta_protocolo)
    commit_proto = _commit_protocolo()

    oi.exigir_condiciones_openimages("validation", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto(proposito="datos")
    oi.validar_host_autorizado(fab.BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    topes = oi.resolver_topes_efectivos(
        bytes_prefijo_cajas=oi.MAX_BYTES_PREFIJO_CAJAS_F0,
        max_bytes_imagenes_csv=oi.MAX_BYTES_IMAGENES_CSV_F0,
        max_bytes_total=2 * 1024 * 1024 * 1024,
        max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
    )
    presupuesto = oi.PresupuestoBytes(topes["max_bytes_total"])

    muestra = seleccionar_muestra_validation(protocolo)
    det_meta = se.DetectorPersonasEfficientDet(hilos=1)
    if det_meta.sha256 != protocolo["detector_evaluado"]["sha256_esperado"]:
        raise ValueError(f"SHA-256 de detector inesperado: {det_meta.sha256}")

    det_local = threading.local()

    def _det_hilo() -> se.DetectorPersonasEfficientDet:
        d = getattr(det_local, "d", None)
        if d is None:
            d = se.DetectorPersonasEfficientDet(hilos=1)
            det_local.d = d
        return d

    def _evaluar_una(item: dict) -> dict:
        cuerpo, err, bytes_rec, _ = fab._descargar_bytes_s3(
            item["imagen"],
            "validation",
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=topes["max_bytes_imagen"],
        )
        if cuerpo is None:
            return {"ok": False, "error": err, "bytes_http": bytes_rec}
        try:
            im = Image.open(io.BytesIO(cuerpo))
            im.load()
        except Exception:
            return {"ok": False, "error": "imagen_corrupta", "bytes_http": bytes_rec}

        with im:
            det = _det_hilo()
            dets_persona = det.detectar_personas(im)

        res_cats = {}
        hay_det = len(dets_persona) > 0
        for cat, cajas in item["categorias_asignadas"].items():
            cajas_eval = []
            for x0, x1, y0, y1 in cajas:
                w, h = x1 - x0, y1 - y0
                area = w * h
                escala = "pequena" if area < 0.02 else "media" if area < 0.10 else "grande"
                reg_so, sol = det.evaluar_recorte((x0, y0, w, h), dets_persona)
                cajas_eval.append({"detectada": bool(reg_so["descartada"]), "solape": round(float(sol), 4), "escala": escala})
            res_cats[cat] = {"imagen_detectada": hay_det, "cajas": cajas_eval}
        return {"ok": True, "bytes_http": bytes_rec, "categorias": res_cats}

    resultados = []
    with ThreadPoolExecutor(max_workers=oi.MAX_WORKERS_DESCARGA) as pool:
        for r in pool.map(_evaluar_una, muestra):
            resultados.append(r)

    errores = Counter()
    stats_cat = {}
    for cat in sorted(protocolo["categorias_sensibles"]):
        imgs_tot = 0
        imgs_det = 0
        cajas_tot = 0
        cajas_det = 0
        por_esc = {e: [0, 0] for e in ("pequena", "media", "grande")}
        for r in resultados:
            if not r["ok"]:
                continue
            if cat not in r["categorias"]:
                continue
            info = r["categorias"][cat]
            imgs_tot += 1
            if info["imagen_detectada"]:
                imgs_det += 1
            for c in info["cajas"]:
                cajas_tot += 1
                por_esc[c["escala"]][1] += 1
                if c["detectada"]:
                    cajas_det += 1
                    por_esc[c["escala"]][0] += 1

        fn_cajas = cajas_tot - cajas_det
        rec_img_li, rec_img_ls = wilson_95(imgs_det, imgs_tot)
        rec_caja_li, rec_caja_ls = wilson_95(cajas_det, cajas_tot)
        fn_caja_li, fn_caja_ls = wilson_95(fn_cajas, cajas_tot)
        stats_cat[cat] = {
            "imagenes_evaluadas": imgs_tot,
            "imagenes_con_persona_detectada": imgs_det,
            "recall_imagen": round(imgs_det / max(1, imgs_tot), 4),
            "recall_imagen_wilson_95": [rec_img_li, rec_img_ls],
            "cajas_humanas_evaluadas": cajas_tot,
            "cajas_detectadas_solape_0_10": cajas_det,
            "falsos_negativos_caja": fn_cajas,
            "recall_caja": round(cajas_det / max(1, cajas_tot), 4),
            "recall_caja_wilson_95": [rec_caja_li, rec_caja_ls],
            "tasa_falso_negativo_caja": round(fn_cajas / max(1, cajas_tot), 4),
            "tasa_falso_negativo_wilson_95": [fn_caja_li, fn_caja_ls],
            "por_escala_area": {
                esc: {
                    "cajas": tot_e,
                    "detectadas": det_e,
                    "recall": round(det_e / max(1, tot_e), 4),
                    "wilson_95": list(wilson_95(det_e, tot_e)),
                }
                for esc, (det_e, tot_e) in por_esc.items()
            },
        }

    for r in resultados:
        if not r["ok"]:
            errores[r["error"]] += 1

    informe = {
        "hito": "A-F1-2",
        "protocolo_archivo": str(ruta_protocolo.relative_to(RAIZ)),
        "protocolo_sha256": sha_proto,
        "protocolo_commit_git": commit_proto,
        "detector": {
            "modelo": det_meta.modelo,
            "sha256": det_meta.sha256,
            "umbral_persona": det_meta.umbral_persona,
            "umbral_solape": det_meta.umbral_solape,
        },
        "imagenes_muestra_unicas": len(muestra),
        "imagenes_evaluadas_ok": sum(1 for r in resultados if r["ok"]),
        "errores_descarga": dict(sorted(errores.items())),
        "imagenes_persistidas_en_disco": 0,
        "recortes_persistidos_en_disco": 0,
        "bytes_http_consumidos": presupuesto.consumidos,
        "segundos_reloj": round(time.monotonic() - t0, 2),
        "segundos_cpu": round(time.process_time() - t_cpu0, 2),
        "memoria_rss_max_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2),
        "resultados_por_categoria": stats_cat,
        "notas": (
            "Evaluación estrictamente en memoria sobre Open Images V7 validation (excluyendo autores S2). "
            "Mide la capacidad de la segunda opinión no biométrica EfficientDet-Lite0 para detectar cajas humanas "
            "cuando faltasen etiquetas primarias de Open Images. No sustituye la auditoría visual de residuo de Claude."
        ),
    }
    tmp = ruta_informe.with_suffix(".json.part")
    tmp.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_informe)
    return informe


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--protocolo", type=Path, default=RUTA_PROTOCOLO)
    ap.add_argument("--informe", type=Path, default=RUTA_INFORME)
    args = ap.parse_args()
    res = ejecutar_estudio(args.protocolo.resolve(), args.informe.resolve())
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
