"""Evaluación empírica prerregistrada de OWLv2 (y comparativa SigLIP2-B/16) como filtro de privacidad no biométrico (F1).

Cumple `fabrica/datos/maestros/protocolo-privacidad-owlv2-f1.json` (congelado en bb50dd7):
- Verifica `torch.cuda.is_available() is False` (solo CPU) y verifica el SHA-256 de `model.safetensors`
  (`e1e130b9...`) y todos los archivos de `manifest_sha256.json` ANTES de cargar con
  `local_files_only=True, trust_remote_code=False`.
- Consultas fijas de OWLv2: `["person", "human face", "human leg", "human foot"]`.
- Subcomandos:
  1. `piloto50`: mide rendimiento (ms/recorte CPU y reloj, RSS, proyección a 11 525 recortes de 29 clases) y
     tasa de descarte en 50 recortes deterministas de `calibracion` (sin `zapato` ni `guitarra`) + diagnóstico
     en los 5 fallos claros de M3 (todo local, 0 bytes HTTP, reanudable por checkpoints).
  2. `recall`: mide sensibilidad (recall) en memoria sobre Open Images V7 `validation` fuera de S2
     (`Person`, `Human face`, `Human head`, `Human leg`, `Human foot`; 0 imágenes escritas en disco, reanudable).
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
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import descargar_owlv2 as dowl  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

RUTA_PROTOCOLO = CARPETA / "protocolo-privacidad-owlv2-f1.json"
DIR_META = RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta"
DIR_RECORTES = RAIZ / "fabrica" / "datos" / "local" / "openimages-v2-recortes"
RUTA_MANIFIESTO = RAIZ / "fabrica" / "datos" / "openimages-v7" / "manifiesto-t1-36clases.jsonl"
RUTA_RUTAS_V2 = RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-t1-36clases" / "rutas-recortes-v2.jsonl"

FALLOS_CLAROS_M3 = [
    ("004c8cf01e26f754#0", "guitarra", "persona con cara visible"),
    ("02098130462b5376#0", "cojin", "piernas vestidas (>=10%)"),
    ("3e7824f15cd6ea80#0", "zapato", "pierna con zapato puesto"),
    ("3d536e05812982b0#0", "zapato", "piernas con botas de agua"),
    ("826b75cd4eb2bd38#0", "zapato", "piernas con zapatillas"),
]


def wilson_95(k: int, n: int) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    z = 1.959963984540054
    p = k / n
    denom = 1.0 + z * z / n
    centro = (p + z * z / (2.0 * n)) / denom
    margen = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [max(0.0, round(centro - margen, 4)), min(1.0, round(centro + margen, 4))]


def _commit_protocolo() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "log", "-n", "1", "--format=%H", "--", str(RUTA_PROTOCOLO.relative_to(RAIZ))],
            cwd=str(RAIZ),
            text=True,
        ).strip() or None
    except Exception:
        return None


def _verificar_y_cargar_owlv2(dir_modelo: Path, *, hilos: int = 2):
    import torch
    from transformers import Owlv2ForObjectDetection, Owlv2Processor

    if torch.cuda.is_available():
        raise RuntimeError("GPU detectada y prohibida por coordinacion/presupuesto.json (gpu=false)")
    torch.set_num_threads(hilos)

    dir_modelo = dir_modelo.resolve()
    ruta_meta = dir_modelo / "manifest_sha256.json"
    if not ruta_meta.is_file():
        raise FileNotFoundError(f"Falta {ruta_meta}; ejecutar descargar_owlv2.py primero")
    meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
    if meta.get("revision") != dowl.REVISION:
        raise ValueError(f"Revisión inesperada en manifest_sha256.json: {meta.get('revision')}")
    if meta["archivos"]["model.safetensors"]["sha256"] != dowl.SHA256_SAFETENSORS:
        raise ValueError("SHA-256 registrado en manifest_sha256.json no coincide con el contrato")
    for nombre, info in meta["archivos"].items():
        ruta = dir_modelo / nombre
        if not ruta.is_file() or axiom3.sha256_archivo(ruta) != info["sha256"]:
            raise ValueError(f"Integridad SHA-256 fallida en {ruta}")

    proc = Owlv2Processor.from_pretrained(str(dir_modelo), local_files_only=True, trust_remote_code=False)
    modelo = Owlv2ForObjectDetection.from_pretrained(str(dir_modelo), local_files_only=True, trust_remote_code=False)
    modelo.eval()
    return torch, proc, modelo


def _inferir_owlv2_una(torch, proc, modelo, im: Image.Image, consultas: list[str], umbral_guardar: float = 0.03) -> dict:
    t0 = time.monotonic()
    tc0 = time.process_time()
    rgb = im.convert("RGB")
    w, h = rgb.size
    inputs = proc(text=[consultas], images=rgb, return_tensors="pt")
    with torch.no_grad():
        outputs = modelo(**inputs)
    target_sizes = torch.tensor([[h, w]])
    res = proc.post_process_grounded_object_detection(outputs=outputs, target_sizes=target_sizes, threshold=umbral_guardar)[0]

    max_por_consulta = {c: 0.0 for c in consultas}
    cajas_det = []
    scores = res["scores"].cpu().numpy()
    labels = res["labels"].cpu().numpy()
    boxes = res["boxes"].cpu().numpy()  # x0, y0, x1, y1 en píxeles
    for sc, lbl, box in zip(scores, labels, boxes, strict=True):
        c_nom = consultas[int(lbl)]
        scf = float(sc)
        if scf > max_por_consulta[c_nom]:
            max_por_consulta[c_nom] = round(scf, 5)
        x0, y0, x1, y1 = [float(v) for v in box]
        bx0 = max(0.0, min(1.0, x0 / max(1, w)))
        by0 = max(0.0, min(1.0, y0 / max(1, h)))
        bx1 = max(0.0, min(1.0, x1 / max(1, w)))
        by1 = max(0.0, min(1.0, y1 / max(1, h)))
        if bx1 > bx0 and by1 > by0:
            cajas_det.append({
                "consulta": c_nom,
                "puntuacion": round(scf, 5),
                "caja_xywh": [round(bx0, 5), round(by0, 5), round(bx1 - bx0, 5), round(by1 - by0, 5)],
            })

    return {
        "max_global": round(max(max_por_consulta.values()) if max_por_consulta else 0.0, 5),
        "max_por_consulta": max_por_consulta,
        "detecciones": cajas_det[:30],
        "ms_reloj": round((time.monotonic() - t0) * 1000.0, 1),
        "ms_cpu": round((time.process_time() - tc0) * 1000.0, 1),
    }


def _cargar_ckpt(ruta: Path) -> dict[str, dict]:
    hechos = {}
    if ruta.is_file():
        for l in ruta.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    d = json.loads(l)
                    hechos[d["id"]] = d
                except json.JSONDecodeError:
                    continue
    return hechos


def cmd_piloto50(args: argparse.Namespace) -> None:
    proto = json.loads(RUTA_PROTOCOLO.read_text(encoding="utf-8"))
    consultas = list(proto["consultas_fijas"])
    rejilla = [float(x) for x in proto["fases_evaluacion"]["fase_2_sensibilidad_validation"]["rejilla_umbrales_owlv2"]]

    # Mapear id -> ruta_png desde rutas-recortes-v2.jsonl
    mapa_rutas = {}
    for l in RUTA_RUTAS_V2.read_text(encoding="utf-8").splitlines():
        if l.strip():
            r = json.loads(l)
            mapa_rutas[r["id"]] = r["ruta_png"]

    # Seleccionar 50 recortes deterministas de calibracion (sin zapato ni guitarra) del manifiesto limpio
    filas_cal = []
    for l in RUTA_MANIFIESTO.read_text(encoding="utf-8").splitlines():
        if not l.strip():
            continue
        f = json.loads(l)
        if f["particion"] == "calibracion" and f["clase"] not in ("zapato", "guitarra", "desconocido"):
            filas_cal.append(f)
    filas_cal.sort(key=lambda x: x["id"])
    muestra_50 = filas_cal[:50]

    # Tareas: primero los 5 fallos claros de M3, luego los 50 recortes de calibracion
    tareas = []
    for cid, cl, mot in FALLOS_CLAROS_M3:
        if cid in mapa_rutas and (DIR_RECORTES / mapa_rutas[cid]).is_file():
            tareas.append({"id": cid, "grupo_eval": "fallo_m3", "clase": cl, "motivo_m3": mot, "ruta_png": mapa_rutas[cid]})
    for f in muestra_50:
        tareas.append({"id": f["id"], "grupo_eval": "calibracion_50", "clase": f["clase"], "ruta_png": mapa_rutas[f["id"]]})

    args.salida.mkdir(parents=True, exist_ok=True)
    ruta_ckpt = args.salida / "scores_piloto50_owlv2.jsonl"
    hechos = _cargar_ckpt(ruta_ckpt)
    pendientes = [t for t in tareas if t["id"] not in hechos]

    t0_tanda = time.monotonic()
    tc0_tanda = time.process_time()
    torch, proc, modelo = _verificar_y_cargar_owlv2(args.modelo, hilos=args.hilos)
    completo = True
    nuevas = 0

    with ruta_ckpt.open("a", encoding="utf-8") as f_out:
        for item in pendientes:
            if (time.monotonic() - t0_tanda) >= args.max_reloj_tanda_s:
                completo = False
                break
            with Image.open(DIR_RECORTES / item["ruta_png"]) as im:
                res = _inferir_owlv2_una(torch, proc, modelo, im, consultas)
            reg = {
                "id": item["id"],
                "grupo_eval": item["grupo_eval"],
                "clase": item["clase"],
                **({"motivo_m3": item["motivo_m3"]} if "motivo_m3" in item else {}),
                **res,
            }
            f_out.write(json.dumps(reg, ensure_ascii=False) + "\n")
            f_out.flush()
            hechos[item["id"]] = reg
            nuevas += 1

    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    if not completo or len(hechos) < len(tareas):
        print(json.dumps({
            "completo": False,
            "evaluadas": len(hechos),
            "objetivo": len(tareas),
            "nuevas_tanda": nuevas,
            "segundos_reloj_tanda": round(time.monotonic() - t0_tanda, 2),
            "segundos_cpu_tanda": round(time.process_time() - tc0_tanda, 2),
            "memoria_rss_max_mb": rss_mb,
        }, ensure_ascii=False, indent=2))
        return

    regs_cal = [hechos[t["id"]] for t in tareas if t["grupo_eval"] == "calibracion_50"]
    regs_m3 = [hechos[t["id"]] for t in tareas if t["grupo_eval"] == "fallo_m3"]
    ms_cpu = [r["ms_cpu"] for r in regs_cal]
    ms_rel = [r["ms_reloj"] for r in regs_cal]
    media_cpu_ms = sum(ms_cpu) / max(1, len(ms_cpu))
    media_rel_ms = sum(ms_rel) / max(1, len(ms_rel))

    rejilla_res = []
    for tau in rejilla:
        desc_cal = sum(1 for r in regs_cal if r["max_global"] >= tau)
        det_m3 = sum(1 for r in regs_m3 if r["max_global"] >= tau)
        rejilla_res.append({
            "umbral": tau,
            "calibracion_50_descartados": desc_cal,
            "calibracion_50_tasa_descarte": round(desc_cal / max(1, len(regs_cal)), 4),
            "fallos_m3_detectados": det_m3,
            "fallos_m3_total": len(regs_m3),
        })

    informe = {
        "hito": "A-F1-2-OWLv2-piloto50",
        "protocolo_sha256": axiom3.sha256_archivo(RUTA_PROTOCOLO),
        "protocolo_commit_git": _commit_protocolo(),
        "modelo": proto["modelo"]["id"],
        "revision": dowl.REVISION,
        "safetensors_sha256": dowl.SHA256_SAFETENSORS,
        "consultas_fijas": consultas,
        "hilos_torch": args.hilos,
        "cuda_disponible": False,
        "rendimiento_50_recortes": {
            "n_recortes": len(regs_cal),
            "media_ms_reloj": round(media_rel_ms, 1),
            "media_ms_cpu": round(media_cpu_ms, 1),
            "p50_ms_cpu": round(float(np.percentile(ms_cpu, 50)), 1),
            "p90_ms_cpu": round(float(np.percentile(ms_cpu, 90)), 1),
            "memoria_rss_max_mb": rss_mb,
            "proyeccion_11525_recortes_horas_cpu": round((media_cpu_ms / 1000.0) * 11525.0 / 3600.0, 2),
            "proyeccion_11525_recortes_horas_reloj": round((media_rel_ms / 1000.0) * 11525.0 / 3600.0, 2),
            "cabe_en_un_trabajo_4h_cpu": ((media_cpu_ms / 1000.0) * 11525.0 / 3600.0) <= 4.0,
        },
        "rejilla_umbrales": rejilla_res,
        "diagnostico_fallos_m3": [
            {
                "id": r["id"],
                "clase": r["clase"],
                "motivo_m3": r.get("motivo_m3"),
                "max_global": r["max_global"],
                "max_por_consulta": r["max_por_consulta"],
            }
            for r in regs_m3
        ],
    }
    ruta_inf = CARPETA / "informe-piloto50-owlv2-privacidad.json"
    tmp = ruta_inf.with_suffix(".json.part")
    tmp.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_inf)
    print(json.dumps(informe, ensure_ascii=False, indent=2))


def _seleccionar_muestra_validation(proto: dict) -> list[dict]:
    f2 = proto["fases_evaluacion"]["fase_2_sensibilidad_validation"]
    mids = f2["categorias_sensibles"]
    mid_a_nom = {v: k for k, v in mids.items()}
    obj = int(f2["muestreo_determinista"]["imagenes_objetivo_por_categoria"])
    max_aut = int(f2["muestreo_determinista"]["max_por_autor_y_categoria"])

    excluidos_s2 = set(part.autores_s2())
    ids_sellados = {e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    imgs_ok: dict[str, tuple[str, str]] = {}
    with (DIR_META / "validation-images-with-rotation.csv").open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        for fila in lec:
            img_id = fila[idx["ImageID"]].strip()
            if img_id in ids_sellados:
                continue
            if fila[idx["License"]].strip() != oi.LICENCIA_CC_BY_2:
                continue
            if fila[idx["Rotation"]].strip() not in ("0", "0.0"):
                continue
            grp = part.clave_autor(fila[idx["AuthorProfileURL"]].strip(), fila[idx["Author"]].strip()) or f"sin_autor:{img_id}"
            if grp in excluidos_s2:
                continue
            imgs_ok[img_id] = (grp, part.orden(img_id))

    cajas_por_img: dict[str, dict[str, list[list[float]]]] = defaultdict(lambda: defaultdict(list))
    with (DIR_META / "validation-annotations-bbox.csv").open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        for fila in lec:
            img_id = fila[idx["ImageID"]].strip()
            if img_id not in imgs_ok:
                continue
            lbl = fila[idx["LabelName"]].strip()
            if lbl not in mid_a_nom:
                continue
            if fila[idx["Source"]].strip() != "xclick":
                continue
            if fila[idx["IsDepiction"]].strip() == "1" or fila[idx["IsGroupOf"]].strip() == "1":
                continue
            x0, x1, y0, y1 = float(fila[idx["XMin"]]), float(fila[idx["XMax"]]), float(fila[idx["YMin"]]), float(fila[idx["YMax"]])
            if 0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0:
                cajas_por_img[img_id][mid_a_nom[lbl]].append([round(x0, 5), round(x1, 5), round(y0, 5), round(y1, 5)])

    sel: dict[str, dict] = {}
    for cat in sorted(mids):
        cands = sorted(
            ((imgs_ok[iid][1], iid, imgs_ok[iid][0]) for iid, cs in cajas_por_img.items() if cat in cs),
            key=lambda x: (x[0], x[1]),
        )
        aut_c: Counter[str] = Counter()
        n_c = 0
        for ord_v2, iid, grp in cands:
            if n_c >= obj:
                break
            if aut_c[grp] >= max_aut:
                continue
            aut_c[grp] += 1
            n_c += 1
            if iid not in sel:
                sel[iid] = {"id": iid, "orden_v2": ord_v2, "categorias": {}}
            sel[iid]["categorias"][cat] = cajas_por_img[iid][cat]

    return sorted(sel.values(), key=lambda x: (x["orden_v2"], x["id"]))


def cmd_recall(args: argparse.Namespace) -> None:
    proto = json.loads(RUTA_PROTOCOLO.read_text(encoding="utf-8"))
    consultas = list(proto["consultas_fijas"])
    rejilla = [float(x) for x in proto["fases_evaluacion"]["fase_2_sensibilidad_validation"]["rejilla_umbrales_owlv2"]]

    oi.exigir_condiciones_openimages("validation", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto(proposito="datos")
    oi.validar_host_autorizado(fab.BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    presupuesto = oi.PresupuestoBytes(500 * 1024 * 1024)

    muestra = _seleccionar_muestra_validation(proto)
    args.salida.mkdir(parents=True, exist_ok=True)
    ruta_ckpt = args.salida / "scores_recall_validation_owlv2.jsonl"
    hechos = _cargar_ckpt(ruta_ckpt)
    pendientes = [m for m in muestra if m["id"] not in hechos]

    t0_tanda = time.monotonic()
    tc0_tanda = time.process_time()
    torch, proc, modelo = _verificar_y_cargar_owlv2(args.modelo, hilos=args.hilos)
    completo = True
    nuevas = 0

    with ruta_ckpt.open("a", encoding="utf-8") as f_out:
        for item in pendientes:
            if (time.monotonic() - t0_tanda) >= args.max_reloj_tanda_s:
                completo = False
                break
            cuerpo, err, b_rec, _ = fab._descargar_bytes_s3(
                item["id"],
                "validation",
                presupuesto=presupuesto,
                hosts_d2=hosts_d2,
                max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
            )
            if cuerpo is None:
                reg = {"id": item["id"], "ok": False, "error": err, "bytes_http": b_rec}
            else:
                with Image.open(io.BytesIO(cuerpo)) as im:
                    im.load()
                    res = _inferir_owlv2_una(torch, proc, modelo, im, consultas, umbral_guardar=0.04)
                # Calcular solape por caja GT para cada umbral sin persistir ninguna imagen en disco
                cajas_res = {}
                for cat, cajas in item["categorias"].items():
                    max_sc_cajas = []
                    for x0, x1, y0, y1 in cajas:
                        c_xywh = (x0, y0, x1 - x0, y1 - y0)
                        mejor_sc = 0.0
                        for d in res["detecciones"]:
                            if privacidad.area_interseccion(c_xywh, d["caja_xywh"]) > 0.0 and d["puntuacion"] > mejor_sc:
                                mejor_sc = d["puntuacion"]
                        max_sc_cajas.append(round(mejor_sc, 5))
                    cajas_res[cat] = max_sc_cajas
                reg = {
                    "id": item["id"],
                    "ok": True,
                    "bytes_http": b_rec,
                    "max_global": res["max_global"],
                    "cajas_max_score_solape_pos": cajas_res,
                    "ms_reloj": res["ms_reloj"],
                    "ms_cpu": res["ms_cpu"],
                }
            f_out.write(json.dumps(reg, ensure_ascii=False) + "\n")
            f_out.flush()
            hechos[item["id"]] = reg
            nuevas += 1

    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    if not completo or len(hechos) < len(muestra):
        print(json.dumps({
            "completo": False,
            "evaluadas": len(hechos),
            "objetivo": len(muestra),
            "nuevas_tanda": nuevas,
            "bytes_http_tanda": presupuesto.consumidos,
            "segundos_reloj_tanda": round(time.monotonic() - t0_tanda, 2),
            "segundos_cpu_tanda": round(time.process_time() - tc0_tanda, 2),
            "memoria_rss_max_mb": rss_mb,
        }, ensure_ascii=False, indent=2))
        return

    # Resumir recall por categoría y umbral
    resumen_umbrales = {}
    cats = sorted(proto["fases_evaluacion"]["fase_2_sensibilidad_validation"]["categorias_sensibles"])
    for tau in rejilla:
        por_cat = {}
        for cat in cats:
            n_img, k_img, n_cj, k_cj = 0, 0, 0, 0
            for m in muestra:
                r = hechos[m["id"]]
                if not r.get("ok") or cat not in r["cajas_max_score_solape_pos"]:
                    continue
                n_img += 1
                if r["max_global"] >= tau:
                    k_img += 1
                for sc_c in r["cajas_max_score_solape_pos"][cat]:
                    n_cj += 1
                    if sc_c >= tau:
                        k_cj += 1
            por_cat[cat] = {
                "imagenes": n_img,
                "recall_imagen": round(k_img / max(1, n_img), 4),
                "cajas": n_cj,
                "recall_caja_solape_pos": round(k_cj / max(1, n_cj), 4),
                "wilson_95_caja": wilson_95(k_cj, n_cj),
            }
        resumen_umbrales[f"{tau:.2f}"] = por_cat

    informe = {
        "hito": "A-F1-2-OWLv2-recall-validation",
        "protocolo_sha256": axiom3.sha256_archivo(RUTA_PROTOCOLO),
        "protocolo_commit_git": _commit_protocolo(),
        "modelo": proto["modelo"]["id"],
        "revision": dowl.REVISION,
        "safetensors_sha256": dowl.SHA256_SAFETENSORS,
        "consultas_fijas": consultas,
        "imagenes_unicas_muestra": len(muestra),
        "imagenes_ok": sum(1 for r in hechos.values() if r.get("ok")),
        "imagenes_persistidas_en_disco": 0,
        "memoria_rss_max_mb": rss_mb,
        "recall_por_umbral_y_categoria": resumen_umbrales,
    }
    ruta_inf = CARPETA / "informe-recall-validation-owlv2.json"
    tmp = ruta_inf.with_suffix(".json.part")
    tmp.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, ruta_inf)
    print(json.dumps(informe, ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for nom in ("piloto50", "recall"):
        sp = sub.add_parser(nom)
        sp.add_argument("--modelo", type=Path, default=dowl.DIR_DESTINO_DEFECTO)
        sp.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-owlv2-privacidad")
        sp.add_argument("--hilos", type=int, default=2)
        sp.add_argument("--max-reloj-tanda-s", type=float, default=360.0)
    args = ap.parse_args()
    if args.cmd == "piloto50":
        cmd_piloto50(args)
    else:
        cmd_recall(args)


if __name__ == "__main__":
    main()
