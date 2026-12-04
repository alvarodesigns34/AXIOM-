"""Paso 1' prerregistrado de F1-P1 (docs/axiom3/plan-f1-f2.md §6.4): sensibilidad A/B de E + S sobre el recorte.

Cumple exactamente `docs/axiom3/plan-f1-f2.md` §6.4:
- **E.** EfficientDet-Lite0 (`public/models/detector.tflite`, SHA-256 `0720bf24...`), sobre el recorte ampliado a
  320×320. `s_E` = puntuación máxima de la clase `person`.
- **S.** SigLIP2-B/16-224 (`google/siglip2-base-patch16-224@75de2d55...`, `model.safetensors` SHA-256 `61292338...`,
  `local_files_only=True`, `trust_remote_code=False`, torch CPU sin GPU), sobre el recorte. `s_S` = máximo sobre
  las 7 consultas fijas de §6.3 (con texto «a photo of <consulta>») de `sigmoid(logit)`.
- **Descarte:** `s_E >= t_E` o `s_S >= t_S`.
- **Referencia:** imágenes de Open Images V7 `validation` fuera del paquete y fuera de autores S2, `CC-BY-2.0`,
  `Rotation == 0`, ordenadas con `random.Random(20261209)`; imagen k par -> mitad A, impar -> mitad B; recortes de
  las 29 clases con las mismas reglas de fabricación (caja `xclick` más grande por imagen y clase, sin filtros de
  personas), recorriendo la lista hasta que cada mitad alcance >= 300 positivos y >= 80 de cara/cabeza, o hasta
  agotar la lista. Descarga estrictamente en memoria (0 originales y 0 recortes persistidos en disco).
- **Elección en A y aceptación única en B** con las rejillas y criterios exactos de §6.4.
- Publica `fabrica/datos/privacidad-owlv2/sensibilidad.json` antes de tocar el paquete.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import random
import resource
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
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
import descargar_siglip2 as dsig  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import particiones_f1 as part  # noqa: E402
import privacidad  # noqa: E402
import segunda_opinion_efficientdet as se  # noqa: E402
import sellado  # noqa: E402

SEMILLA = 20261209
DIR_META = RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta"
RUTA_MANIFIESTO = RAIZ / "fabrica" / "datos" / "openimages-v7" / "manifiesto-t1-36clases.jsonl"
RUTA_TAX = RAIZ / "fabrica" / "datos" / "openimages-v7" / "taxonomia.json"

# 7 consultas fijas de §6.3 con prefijo «a photo of <consulta>» (§6.4, sin duplicar "a photo of" en la primera)
CONSULTAS_SIGLIP2 = [
    "a photo of a person",
    "a photo of a human face",
    "a photo of a human head",
    "a photo of a human leg",
    "a photo of a human foot",
    "a photo of a human arm",
    "a photo of a human torso",
]

REJILLA_TE = [0.10, 0.15, 0.20, 0.25, 0.30, 0.40]
REJILLA_TS = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5]


def wilson_95(k: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 1.0
    z = 1.959963984540054
    p = k / n
    denom = 1.0 + z * z / n
    centro = (p + z * z / (2.0 * n)) / denom
    margen = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return max(0.0, round(centro - margen, 4)), min(1.0, round(centro + margen, 4))


def construir_referencia_ab() -> tuple[list[dict], dict]:
    """Construye la lista determinista exacta de imágenes y recortes A/B de validation según §6.4."""
    nom_a_mid: dict[str, str] = {}
    with (DIR_META / "oidv7-class-descriptions-boxable.csv").open("r", encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            if len(row) >= 2:
                nom_a_mid[row[1].strip()] = row[0].strip()

    mids_cara = {nom_a_mid[n] for n in ("Human face", "Human head")}
    mids_cuerpo = {
        nom_a_mid[n]
        for n in ("Person", "Man", "Woman", "Boy", "Girl", "Human body", "Human leg", "Human foot", "Human arm")
    }
    mids_humanos_todos = mids_cara | mids_cuerpo | {
        nom_a_mid[n]
        for n in ("Human hand", "Human beard", "Human hair", "Human ear", "Human eye", "Human nose", "Human mouth")
        if n in nom_a_mid
    }
    mid_matricula = nom_a_mid["Vehicle registration plate"]

    filas_paq = [json.loads(l) for l in RUTA_MANIFIESTO.read_text(encoding="utf-8").splitlines() if l.strip()]
    imgs_paquete = {f["imagen"] for f in filas_paq}
    cpr = Counter((f["particion"], f["clase"]) for f in filas_paq)
    clases_29 = sorted(
        c
        for c in {f["clase"] for f in filas_paq if f["clase"] != "desconocido"}
        if c not in ("zapato", "guitarra") and cpr[("entrenamiento", c)] >= 200 and cpr[("desarrollo", c)] >= 30
    )
    assert len(clases_29) == 29

    tax = json.loads(RUTA_TAX.read_text(encoding="utf-8"))
    mid_a_clase29: dict[str, str] = {}
    for cl, lista in tax["clases_detalle"].items():
        if cl in clases_29:
            for elem in lista:
                mid_a_clase29[elem["mid"]] = cl

    excl_s2 = set(part.autores_s2())
    ids_sellados = {e["id"] for e in sellado.entradas() if e.get("conjunto") == oi.CONJUNTO and "id" in e}

    imgs_val_ok: set[str] = set()
    with (DIR_META / "validation-images-with-rotation.csv").open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        for fila in lec:
            iid = fila[idx["ImageID"]].strip()
            if iid in imgs_paquete or iid in ids_sellados:
                continue
            if fila[idx["License"]].strip() != oi.LICENCIA_CC_BY_2:
                continue
            if fila[idx["Rotation"]].strip() not in ("0", "0.0"):
                continue
            grp = part.clave_autor(fila[idx["AuthorProfileURL"]].strip(), fila[idx["Author"]].strip()) or f"sin_autor:{iid}"
            if grp in excl_s2:
                continue
            imgs_val_ok.add(iid)

    # Leer cajas de validation
    cajas_obj: dict[str, list[tuple[str, str, list[float]]]] = defaultdict(list)
    cajas_hum: dict[str, list[tuple[str, tuple[float, float, float, float]]]] = defaultdict(list)
    cajas_mat: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
    with (DIR_META / "validation-annotations-bbox.csv").open("r", encoding="utf-8", newline="") as f:
        lec = csv.reader(f)
        cab = next(lec)
        idx = {c: i for i, c in enumerate(cab)}
        for fila in lec:
            iid = fila[idx["ImageID"]].strip()
            if iid not in imgs_val_ok:
                continue
            lbl = fila[idx["LabelName"]].strip()
            try:
                x0, x1, y0, y1 = float(fila[idx["XMin"]]), float(fila[idx["XMax"]]), float(fila[idx["YMin"]]), float(fila[idx["YMax"]])
            except ValueError:
                continue
            if not (0.0 <= x0 < x1 <= 1.0 and 0.0 <= y0 < y1 <= 1.0):
                continue
            xywh = (x0, y0, x1 - x0, y1 - y0)
            if lbl in mids_humanos_todos:
                cajas_hum[iid].append((lbl, xywh))
            if lbl == mid_matricula:
                cajas_mat[iid].append(xywh)
            if lbl in mid_a_clase29:
                if fila[idx["Source"]].strip() != "xclick":
                    continue
                if fila[idx["Confidence"]].strip() != "1":
                    continue
                if fila[idx["IsGroupOf"]].strip() != "0" or fila[idx["IsDepiction"]].strip() != "0":
                    continue
                cajas_obj[iid].append((mid_a_clase29[lbl], lbl, [round(x0, 6), round(x1, 6), round(y0, 6), round(y1, 6)]))

    # Mismas reglas de fabricación que preparar_cola_t1_36.py (sin filtros de personas):
    # - 1 caja más grande por (imagen, clase)
    # - excluir si toca matrícula
    recortes_por_img: dict[str, list[dict]] = {}
    for iid, lista in cajas_obj.items():
        mats = cajas_mat.get(iid, [])
        hs = cajas_hum.get(iid, [])
        mejor_por_c: dict[str, tuple[float, dict]] = {}
        for cl, mid, xyxy in lista:
            x0, x1, y0, y1 = xyxy
            c_xywh = (x0, y0, x1 - x0, y1 - y0)
            if any(privacidad.area_interseccion(c_xywh, m) > 0.0 for m in mats):
                continue
            area = (x1 - x0) * (y1 - y0)
            prev = mejor_por_c.get(cl)
            if prev is None or area > prev[0]:
                es_cara = any(privacidad.area_interseccion(c_xywh, h_box) > 0.0 for h_lbl, h_box in hs if h_lbl in mids_cara)
                es_cuerpo = any(privacidad.fraccion_cubierta(c_xywh, h_box) >= 0.10 for h_lbl, h_box in hs if h_lbl in mids_cuerpo)
                toca_hum = any(privacidad.area_interseccion(c_xywh, h_box) > 0.0 for _, h_box in hs)
                if es_cara:
                    etq = "positivo_cara_cabeza"
                elif es_cuerpo:
                    etq = "positivo_cuerpo"
                elif not toca_hum:
                    etq = "negativo"
                else:
                    etq = "intermedio"
                mejor_por_c[cl] = (
                    area,
                    {
                        "id": f"{iid}#{cl}",
                        "imagen": iid,
                        "clase": cl,
                        "clase_origen": mid,
                        "caja": xyxy,
                        "verdad_ref": etq,
                    },
                )
        if mejor_por_c:
            recortes_por_img[iid] = [v[1] for _, v in sorted(mejor_por_c.items())]

    imgs_ord = sorted(recortes_por_img)
    random.Random(SEMILLA).shuffle(imgs_ord)

    seleccion: list[dict] = []
    cont = {"A": Counter(), "B": Counter()}
    for k, iid in enumerate(imgs_ord):
        mitad = "A" if (k % 2 == 0) else "B"
        a_listo = cont["A"]["pos_total"] >= 300 and cont["A"]["positivo_cara_cabeza"] >= 80
        b_listo = cont["B"]["pos_total"] >= 300 and cont["B"]["positivo_cara_cabeza"] >= 80
        if a_listo and b_listo:
            break
        if (mitad == "A" and a_listo) or (mitad == "B" and b_listo):
            continue
        recs = recortes_por_img[iid]
        for r in recs:
            v = r["verdad_ref"]
            cont[mitad][v] += 1
            if v in ("positivo_cara_cabeza", "positivo_cuerpo"):
                cont[mitad]["pos_total"] += 1
        seleccion.append({"imagen": iid, "mitad": mitad, "orden_k": k, "recortes": recs})

    meta_ref = {
        "imagenes_validation_candidatas": len(imgs_ord),
        "imagenes_seleccionadas": len(seleccion),
        "A": dict(sorted(cont["A"].items())),
        "B": dict(sorted(cont["B"].items())),
        "alcanzo_300_pos_y_80_cara_ambas": (
            cont["A"]["pos_total"] >= 300 and cont["A"]["positivo_cara_cabeza"] >= 80
            and cont["B"]["pos_total"] >= 300 and cont["B"]["positivo_cara_cabeza"] >= 80
        ),
    }
    return seleccion, meta_ref


def _verificar_y_cargar_siglip2(dir_modelo: Path, *, hilos: int = 2):
    import torch
    from transformers import AutoModel, AutoProcessor

    if torch.cuda.is_available():
        raise RuntimeError("GPU detectada y prohibida por coordinacion/presupuesto.json (gpu=false)")
    torch.set_num_threads(hilos)

    dir_modelo = dir_modelo.resolve()
    ruta_meta = dir_modelo / "manifest_sha256.json"
    meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
    if meta.get("revision") != dsig.REVISION:
        raise ValueError(f"Revisión inesperada en {ruta_meta}")
    if meta["archivos"]["model.safetensors"]["sha256"] != dsig.SHA256_SAFETENSORS:
        raise ValueError("SHA-256 registrado de SigLIP2 no coincide")
    for nom, info in meta["archivos"].items():
        ruta = dir_modelo / nom
        if not ruta.is_file() or axiom3.sha256_archivo(ruta) != info["sha256"]:
            raise ValueError(f"Integridad SHA-256 fallida en {ruta}")

    proc = AutoProcessor.from_pretrained(str(dir_modelo), local_files_only=True, trust_remote_code=False)
    mod = AutoModel.from_pretrained(str(dir_modelo), local_files_only=True, trust_remote_code=False)
    mod.eval()
    inp_txt = proc(text=CONSULTAS_SIGLIP2, padding="max_length", max_length=64, return_tensors="pt")
    with torch.no_grad():
        txt_feat = mod.get_text_features(**inp_txt)
        txt_feat = txt_feat / txt_feat.norm(dim=-1, keepdim=True)
        scale = mod.logit_scale.exp().detach()
        bias = mod.logit_bias.detach()
    return torch, proc, mod, txt_feat, scale, bias


def _max_score_person_efficientdet(det: se.DetectorPersonasEfficientDet, im: Image.Image) -> float:
    """Devuelve s_E = máxima puntuación de la clase `person` sobre el recorte ampliado a 320×320."""
    rgb = im.convert("RGB").resize((se.TAM_ENTRADA, se.TAM_ENTRADA), Image.Resampling.BILINEAR)
    entrada = np.asarray(rgb, dtype=np.uint8)[None, ...]
    det._interp.set_tensor(det._inp["index"], entrada)
    det._interp.invoke()
    scores_p = det._interp.get_tensor(det._idx_scores)[0, :, se.INDICE_PERSONA_COCO]
    return round(float(scores_p.max()), 6)


def _evaluar_par(registros: list[dict], t_e: float, t_s: float) -> dict:
    pos_cara = [r for r in registros if r["verdad_ref"] == "positivo_cara_cabeza"]
    pos_cuer = [r for r in registros if r["verdad_ref"] == "positivo_cuerpo"]
    pos_tot = pos_cara + pos_cuer
    negs = [r for r in registros if r["verdad_ref"] == "negativo"]
    inters = [r for r in registros if r["verdad_ref"] == "intermedio"]

    def _hit(r: dict) -> bool:
        return (r["s_E"] >= t_e) or (r["s_S"] >= t_s)

    k_tot = sum(1 for r in pos_tot if _hit(r))
    k_cara = sum(1 for r in pos_cara if _hit(r))
    k_cuer = sum(1 for r in pos_cuer if _hit(r))
    k_neg = sum(1 for r in negs if _hit(r))
    k_int = sum(1 for r in inters if _hit(r))

    # Desglose por tamaño del recorte
    por_tam = {}
    for esc in ("pequeno", "medio", "grande"):
        sub_p = [r for r in pos_tot if r["escala_px"] == esc]
        sub_c = [r for r in pos_cara if r["escala_px"] == esc]
        sub_n = [r for r in negs if r["escala_px"] == esc]
        kp = sum(1 for r in sub_p if _hit(r))
        kc = sum(1 for r in sub_c if _hit(r))
        kn = sum(1 for r in sub_n if _hit(r))
        por_tam[esc] = {
            "positivos": len(sub_p),
            "recall_total": round(kp / max(1, len(sub_p)), 4),
            "wilson_95_total": list(wilson_95(kp, len(sub_p))),
            "cara_cabeza": len(sub_c),
            "recall_cara_cabeza": round(kc / max(1, len(sub_c)), 4),
            "negativos": len(sub_n),
            "tasa_descarte_negativos": round(kn / max(1, len(sub_n)), 4),
        }

    # Desglose por componente (solo E, solo S, unión E o S) y por consulta SigLIP2
    k_solo_e = sum(1 for r in pos_tot if r["s_E"] >= t_e)
    k_solo_s = sum(1 for r in pos_tot if r["s_S"] >= t_s)
    por_consulta = {}
    for idx_q, q in enumerate(CONSULTAS_SIGLIP2):
        kq_tot = sum(1 for r in pos_tot if r["s_S_por_consulta"][idx_q] >= t_s)
        kq_cara = sum(1 for r in pos_cara if r["s_S_por_consulta"][idx_q] >= t_s)
        kq_neg = sum(1 for r in negs if r["s_S_por_consulta"][idx_q] >= t_s)
        por_consulta[q] = {
            "recall_total": round(kq_tot / max(1, len(pos_tot)), 4),
            "recall_cara_cabeza": round(kq_cara / max(1, len(pos_cara)), 4),
            "tasa_descarte_negativos": round(kq_neg / max(1, len(negs)), 4),
        }

    w_tot_li, w_tot_ls = wilson_95(k_tot, len(pos_tot))
    w_cara_li, w_cara_ls = wilson_95(k_cara, len(pos_cara))
    w_cuer_li, w_cuer_ls = wilson_95(k_cuer, len(pos_cuer))
    return {
        "t_E": t_e,
        "t_S": t_s,
        "positivos_total": len(pos_tot),
        "detectados_total": k_tot,
        "recall_total": round(k_tot / max(1, len(pos_tot)), 4),
        "wilson_95_total": [w_tot_li, w_tot_ls],
        "positivos_cara_cabeza": len(pos_cara),
        "detectados_cara_cabeza": k_cara,
        "recall_cara_cabeza": round(k_cara / max(1, len(pos_cara)), 4),
        "wilson_95_cara_cabeza": [w_cara_li, w_cara_ls],
        "positivos_cuerpo": len(pos_cuer),
        "detectados_cuerpo": k_cuer,
        "recall_cuerpo": round(k_cuer / max(1, len(pos_cuer)), 4),
        "wilson_95_cuerpo": [w_cuer_li, w_cuer_ls],
        "negativos_total": len(negs),
        "negativos_descartados": k_neg,
        "tasa_descarte_negativos": round(k_neg / max(1, len(negs)), 4),
        "intermedios_total": len(inters),
        "intermedios_descartados": k_int,
        "tasa_descarte_intermedios": round(k_int / max(1, len(inters)), 4),
        "recall_total_solo_E": round(k_solo_e / max(1, len(pos_tot)), 4),
        "recall_total_solo_S": round(k_solo_s / max(1, len(pos_tot)), 4),
        "por_tamano": por_tam,
        "por_consulta_siglip2": por_consulta,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-p1-paso1-prima")
    ap.add_argument("--hilos", type=int, default=2)
    ap.add_argument("--tam-lote-siglip", type=int, default=8)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=380.0)
    args = ap.parse_args()

    t0 = time.monotonic()
    tc0 = time.process_time()

    oi.exigir_condiciones_openimages("validation", 1)
    hosts_d2 = oi.hosts_autorizados_presupuesto(proposito="datos")
    oi.validar_host_autorizado(fab.BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    presupuesto = oi.PresupuestoBytes(2 * 1024 * 1024 * 1024)

    seleccion, meta_ref = construir_referencia_ab()
    args.salida.mkdir(parents=True, exist_ok=True)
    ruta_ckpt = args.salida / "scores_validation_ab.jsonl"
    ruta_tel = args.salida / "telemetria_paso1_prima.json"

    hechos_img: dict[str, list[dict]] = defaultdict(list)
    imgs_hechas: set[str] = set()
    if ruta_ckpt.is_file():
        for l in ruta_ckpt.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    d = json.loads(l)
                    imgs_hechas.add(d["imagen"])
                    if d.get("ok", True) and "id" in d:
                        hechos_img[d["imagen"]].append(d)
                except json.JSONDecodeError:
                    continue

    tel_prev = json.loads(ruta_tel.read_text(encoding="utf-8")) if ruta_tel.is_file() else {}
    bytes_prev = int(tel_prev.get("bytes_http_acumulados", 0))
    cpu_prev = float(tel_prev.get("segundos_cpu_acumulados", 0.0))
    rel_prev = float(tel_prev.get("segundos_reloj_acumulados", 0.0))

    pendientes = [x for x in seleccion if x["imagen"] not in imgs_hechas]
    det = se.DetectorPersonasEfficientDet(hilos=1)
    torch, proc, mod, txt_feat, scale, bias = _verificar_y_cargar_siglip2(dsig.DIR_DESTINO_DEFECTO, hilos=args.hilos)

    completo = True
    nuevas_imgs = 0
    nuevos_recortes = 0
    TAM_BLOQUE_DL = 16

    def _dl_una(item: dict):
        cuerpo, err, brec, _ = fab._descargar_bytes_s3(
            item["imagen"],
            "validation",
            presupuesto=presupuesto,
            hosts_d2=hosts_d2,
            max_bytes_imagen=oi.MAX_BYTES_POR_IMAGEN,
        )
        return item, cuerpo, err, brec

    with ruta_ckpt.open("a", encoding="utf-8") as f_out, ThreadPoolExecutor(max_workers=4) as pool:
        for ini in range(0, len(pendientes), TAM_BLOQUE_DL):
            if (time.monotonic() - t0) >= args.max_reloj_tanda_s:
                completo = False
                break
            bloque = pendientes[ini : ini + TAM_BLOQUE_DL]
            descargadas = list(pool.map(_dl_una, bloque))

            # Extraer recortes en memoria y calcular s_E inmediatamente
            cola_recortes: list[tuple[dict, Image.Image, float, str]] = []
            for item, cuerpo, err, brec in descargadas:
                if cuerpo is None:
                    reg_err = {"imagen": item["imagen"], "mitad": item["mitad"], "ok": False, "error": err, "bytes_http": brec}
                    f_out.write(json.dumps(reg_err, ensure_ascii=False) + "\n")
                    imgs_hechas.add(item["imagen"])
                    nuevas_imgs += 1
                    continue
                try:
                    im = Image.open(io.BytesIO(cuerpo))
                    im.load()
                    rgb = im.convert("RGB")
                except Exception:
                    reg_err = {"imagen": item["imagen"], "mitad": item["mitad"], "ok": False, "error": "corrupta", "bytes_http": brec}
                    f_out.write(json.dumps(reg_err, ensure_ascii=False) + "\n")
                    imgs_hechas.add(item["imagen"])
                    nuevas_imgs += 1
                    continue
                w_o, h_o = rgb.size
                for rec in item["recortes"]:
                    x0, x1, y0, y1 = rec["caja"]
                    px0 = max(0, int(round(x0 * w_o)))
                    py0 = max(0, int(round(y0 * h_o)))
                    px1 = min(w_o, max(px0 + 1, int(round(x1 * w_o))))
                    py1 = min(h_o, max(py0 + 1, int(round(y1 * h_o))))
                    rec_im = rgb.crop((px0, py0, px1, py1))
                    lado_min = min(px1 - px0, py1 - py0)
                    esc = "pequeno" if lado_min < 100 else "medio" if lado_min < 220 else "grande"
                    s_e = _max_score_person_efficientdet(det, rec_im)
                    cola_recortes.append(({**rec, "mitad": item["mitad"]}, rec_im, s_e, esc))
                imgs_hechas.add(item["imagen"])
                nuevas_imgs += 1

            # Inferencia por lotes de SigLIP2-B sobre todos los recortes del bloque en memoria
            for b_ini in range(0, len(cola_recortes), args.tam_lote_siglip):
                lote = cola_recortes[b_ini : b_ini + args.tam_lote_siglip]
                imgs_pil = [x[1] for x in lote]
                inp_img = proc(images=imgs_pil, return_tensors="pt")
                with torch.no_grad():
                    img_feat = mod.get_image_features(**inp_img)
                    img_feat = img_feat / img_feat.norm(dim=-1, keepdim=True)
                    logits = img_feat @ txt_feat.T * scale + bias
                    probs = torch.sigmoid(logits).cpu().numpy()
                for (meta_r, _, s_e, esc), pr in zip(lote, probs, strict=True):
                    pr_list = [round(float(v), 6) for v in pr]
                    reg = {
                        "id": meta_r["id"],
                        "imagen": meta_r["imagen"],
                        "mitad": meta_r["mitad"],
                        "clase": meta_r["clase"],
                        "verdad_ref": meta_r["verdad_ref"],
                        "escala_px": esc,
                        "s_E": s_e,
                        "s_S": max(pr_list),
                        "s_S_por_consulta": pr_list,
                        "ok": True,
                    }
                    f_out.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    hechos_img[meta_r["imagen"]].append(reg)
                    nuevos_recortes += 1
            f_out.flush()

    dt_r = round(time.monotonic() - t0, 2)
    dt_c = round(time.process_time() - tc0, 2)
    rss_mb = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    tel = {
        "completo": completo and len(imgs_hechas) >= len(seleccion),
        "imagenes_objetivo": len(seleccion),
        "imagenes_hechas": len(imgs_hechas),
        "nuevas_imagenes_tanda": nuevas_imgs,
        "nuevos_recortes_tanda": nuevos_recortes,
        "bytes_http_tanda": presupuesto.consumidos,
        "bytes_http_acumulados": bytes_prev + presupuesto.consumidos,
        "segundos_reloj_tanda": dt_r,
        "segundos_reloj_acumulados": round(rel_prev + dt_r, 2),
        "segundos_cpu_tanda": dt_c,
        "segundos_cpu_acumulados": round(cpu_prev + dt_c, 2),
        "horas_cpu_acumuladas": round((cpu_prev + dt_c) / 3600.0, 4),
        "memoria_rss_max_mb": max(rss_mb, float(tel_prev.get("memoria_rss_max_mb", 0.0))),
        "originales_en_disco": 0,
        "recortes_en_disco": 0,
    }
    tmp_t = ruta_tel.with_suffix(".json.part")
    tmp_t.write_text(json.dumps(tel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_t, ruta_tel)

    if not tel["completo"]:
        print(json.dumps({"estado": "parcial_reanudar", "telemetria": tel, "meta_ref": meta_ref}, ensure_ascii=False, indent=2))
        return

    # Evaluación final exacta en A (selección de par t_E, t_S) y verificación única en B
    regs_a = [r for item in seleccion if item["mitad"] == "A" for r in hechos_img.get(item["imagen"], [])]
    regs_b = [r for item in seleccion if item["mitad"] == "B" for r in hechos_img.get(item["imagen"], [])]

    rejilla_a = []
    cumplen_a = []
    for t_e in REJILLA_TE:
        for t_s in REJILLA_TS:
            ev_a = _evaluar_par(regs_a, t_e, t_s)
            resumen_par = {
                "t_E": t_e,
                "t_S": t_s,
                "recall_total": ev_a["recall_total"],
                "recall_cara_cabeza": ev_a["recall_cara_cabeza"],
                "tasa_descarte_negativos": ev_a["tasa_descarte_negativos"],
                "negativos_descartados": ev_a["negativos_descartados"],
            }
            rejilla_a.append(resumen_par)
            if ev_a["recall_total"] >= 0.97 and ev_a["recall_cara_cabeza"] >= 0.97:
                cumplen_a.append(ev_a)

    if cumplen_a:
        # Menor descarte de negativos; desempate: mayor t_S, después mayor t_E (§6.4)
        elegido_a = min(cumplen_a, key=lambda x: (x["tasa_descarte_negativos"], -x["t_S"], -x["t_E"]))
        regla_eleccion = "cumple_097_en_A_min_descarte_negativos"
    else:
        # Ningún par llega a 0,97/0,97 -> gana el de mayor recall total (§6.4)
        todos_a = [_evaluar_par(regs_a, t_e, t_s) for t_e in REJILLA_TE for t_s in REJILLA_TS]
        elegido_a = max(
            todos_a,
            key=lambda x: (x["recall_total"], x["recall_cara_cabeza"], -x["tasa_descarte_negativos"], x["t_S"], x["t_E"]),
        )
        regla_eleccion = "ningun_par_llega_097_en_A_max_recall"

    t_e_fijo = elegido_a["t_E"]
    t_s_fijo = elegido_a["t_S"]
    eval_b = _evaluar_par(regs_b, t_e_fijo, t_s_fijo)

    pasa_b = bool(
        eval_b["recall_total"] >= 0.95
        and eval_b["wilson_95_total"][0] >= 0.92
        and eval_b["recall_cara_cabeza"] >= 0.95
    )

    sensibilidad = {
        "hito": "F1-P1",
        "paso": "paso_1_prima_sensibilidad_ab",
        "protocolo": "docs/axiom3/plan-f1-f2.md §6.4",
        "modelos": {
            "E": {
                "id": se.MODELO_ID,
                "sha256": se.SHA256_ESPERADO,
                "entrada": "recorte ampliado a 320x320",
            },
            "S": {
                "id": "siglip2-base-patch16-224@1.0.0",
                "repo": dsig.REPO,
                "revision": dsig.REVISION,
                "safetensors_sha256": dsig.SHA256_SAFETENSORS,
                "licencia": "Apache-2.0",
                "consultas": CONSULTAS_SIGLIP2,
            },
        },
        "lockfile_dependencias": "fabrica/datos/maestros/requirements-owlv2.lock",
        "lockfile_sha256": axiom3.sha256_archivo(RAIZ / "fabrica" / "datos" / "maestros" / "requirements-owlv2.lock"),
        "semilla_referencia": SEMILLA,
        "referencia_validation": meta_ref,
        "rejilla": {"t_E": REJILLA_TE, "t_S": REJILLA_TS},
        "eleccion_en_A": {
            "regla": regla_eleccion,
            "pares_que_cumplen_097_en_A": len(cumplen_a),
            "t_E_elegido": t_e_fijo,
            "t_S_elegido": t_s_fijo,
            "metricas_A": elegido_a,
        },
        "verificacion_unica_en_B": {
            "criterios": {
                "recall_total_min": 0.95,
                "wilson_li_95_total_min": 0.92,
                "recall_cara_cabeza_min": 0.95,
            },
            "pasa_paso_1_prima": pasa_b,
            "metricas_B": eval_b,
        },
        "rejilla_completa_A": rejilla_a,
        "telemetria": tel,
    }
    ruta_sens = CARPETA / "sensibilidad.json"
    tmp_s = ruta_sens.with_suffix(".json.part")
    tmp_s.write_text(json.dumps(sensibilidad, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_s, ruta_sens)
    print(json.dumps({
        "estado": "paso_1_prima_completo",
        "pasa_paso_1_prima": pasa_b,
        "t_E_elegido": t_e_fijo,
        "t_S_elegido": t_s_fijo,
        "A_recall_total": elegido_a["recall_total"],
        "A_recall_cara": elegido_a["recall_cara_cabeza"],
        "A_descarte_neg": elegido_a["tasa_descarte_negativos"],
        "B_recall_total": eval_b["recall_total"],
        "B_wilson_95_total": eval_b["wilson_95_total"],
        "B_recall_cara": eval_b["recall_cara_cabeza"],
        "B_wilson_95_cara": eval_b["wilson_95_cara_cabeza"],
        "B_descarte_neg": eval_b["tasa_descarte_negativos"],
        "telemetria": tel,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
