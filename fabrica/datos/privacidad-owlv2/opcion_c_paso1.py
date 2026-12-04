"""Paso 1'' prerregistrado de F1-P1 Opción C (docs/axiom3/plan-f1-f2.md §6.5): sensibilidad A/B de F ∪ P ∪ M.

Cumple exactamente `docs/axiom3/plan-f1-f2.md` §6.5:
- **Detectores no biométricos sobre el recorte (todos con licencia Apache-2.0 verificada en ficha primaria):**
  - **F:** MediaPipe `blaze_face_short_range.tflite` (128×128, máxima de cara `s_F`).
  - **P:** MediaPipe `efficientdet_lite2.tflite` int8 (448×448, máxima clase `person` `s_P`).
  - **M:** MediaPipe `selfie_multiclass_256x256.tflite` (256×256, fracción de píxeles en piel cuerpo/cara, pelo o ropa `s_M`).
- **Referencia:** exacta a §6.4 (las 2 281 imágenes elegibles de `validation`, semilla `20261209`, par → A, impar → B,
  descarga estrictamente en memoria con 0 originales y 0 recortes persistidos en disco).
  Se registra explícitamente la limitación de §6.5: la mitad B ya se utilizó una vez en §6.4 (sin ajustar en ella).
- **Rejilla (5 × 5 × 5 = 125 combinaciones):**
  - `t_F` ∈ {0,3, 0,4, 0,5, 0,6, 0,7}
  - `t_P` ∈ {0,10, 0,15, 0,20, 0,30, 0,40}
  - `t_M` ∈ {0,02, 0,05, 0,10, 0,15, 0,20}
- **Descarte:** `s_F >= t_F` o `s_P >= t_P` o `s_M >= t_M`.
- **Elección en A:** entre las combinaciones con `recall_total >= 0,97` y `recall_cara_cabeza >= 0,97`, gana la de
  menor `tasa_descarte_negativos`; empate → umbrales más altos por orden `t_M`, `t_P`, `t_F`. Si ninguna llega,
  gana la de mayor `recall_total`.
- **Aceptación en B (una vez):** `recall_total >= 0,95`, `wilson_li_95_total >= 0,92`, `recall_cara_cabeza >= 0,95`.
- Publica `fabrica/datos/privacidad-owlv2/opcion-c-sensibilidad.json` antes de aplicar nada al paquete.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import resource
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "openimages-v7"))
import axiom3  # noqa: E402
import descargar as oi  # noqa: E402
import fabricar_v2_f1 as fab  # noqa: E402
import opcion_c_mediapipe as oc  # noqa: E402
import paso1_sensibilidad as p1  # noqa: E402

REJILLA_TF = [0.3, 0.4, 0.5, 0.6, 0.7]
REJILLA_TP = [0.10, 0.15, 0.20, 0.30, 0.40]
REJILLA_TM = [0.02, 0.05, 0.10, 0.15, 0.20]

DIR_TRABAJO_DEFECTO = RAIZ / "fabrica" / "datos" / "salida" / "f1-p1-opcion-c"
RUTA_INFORME_DEFECTO = CARPETA / "opcion-c-sensibilidad.json"


def _evaluar_predicado(registros: list[dict], pred) -> dict:
    pos_cara = [r for r in registros if r["verdad_ref"] == "positivo_cara_cabeza"]
    pos_cuer = [r for r in registros if r["verdad_ref"] == "positivo_cuerpo"]
    pos_tot = pos_cara + pos_cuer
    negs = [r for r in registros if r["verdad_ref"] == "negativo"]
    inters = [r for r in registros if r["verdad_ref"] == "intermedio"]

    k_tot = sum(1 for r in pos_tot if pred(r))
    k_cara = sum(1 for r in pos_cara if pred(r))
    k_cuer = sum(1 for r in pos_cuer if pred(r))
    k_neg = sum(1 for r in negs if pred(r))
    k_int = sum(1 for r in inters if pred(r))

    return {
        "positivos_total": len(pos_tot),
        "detectados_total": k_tot,
        "recall_total": round(k_tot / max(1, len(pos_tot)), 4),
        "wilson_95_total": list(p1.wilson_95(k_tot, len(pos_tot))),
        "positivos_cara_cabeza": len(pos_cara),
        "detectados_cara_cabeza": k_cara,
        "recall_cara_cabeza": round(k_cara / max(1, len(pos_cara)), 4),
        "wilson_95_cara_cabeza": list(p1.wilson_95(k_cara, len(pos_cara))),
        "positivos_cuerpo": len(pos_cuer),
        "detectados_cuerpo": k_cuer,
        "recall_cuerpo": round(k_cuer / max(1, len(pos_cuer)), 4),
        "wilson_95_cuerpo": list(p1.wilson_95(k_cuer, len(pos_cuer))),
        "negativos_total": len(negs),
        "negativos_descartados": k_neg,
        "tasa_descarte_negativos": round(k_neg / max(1, len(negs)), 4),
        "intermedios_total": len(inters),
        "intermedios_descartados": k_int,
        "tasa_descarte_intermedios": round(k_int / max(1, len(inters)), 4),
    }


def evaluar_terna(registros: list[dict], t_f: float, t_p: float, t_m: float, *, con_desglose: bool = True) -> dict:
    """Evalúa la unión F ∪ P ∪ M en un conjunto de registros, con desglose por detector y tamaño."""
    pred_union = lambda r: (r["s_F"] >= t_f) or (r["s_P"] >= t_p) or (r["s_M"] >= t_m)
    res = {"t_F": t_f, "t_P": t_p, "t_M": t_m, **_evaluar_predicado(registros, pred_union)}
    if not con_desglose:
        return res

    pos_tot = [r for r in registros if r["verdad_ref"] in ("positivo_cara_cabeza", "positivo_cuerpo")]
    pos_cara = [r for r in registros if r["verdad_ref"] == "positivo_cara_cabeza"]
    negs = [r for r in registros if r["verdad_ref"] == "negativo"]

    por_tam = {}
    for esc in ("pequeno", "medio", "grande"):
        sub_p = [r for r in pos_tot if r["escala_px"] == esc]
        sub_c = [r for r in pos_cara if r["escala_px"] == esc]
        sub_n = [r for r in negs if r["escala_px"] == esc]
        kp = sum(1 for r in sub_p if pred_union(r))
        kc = sum(1 for r in sub_c if pred_union(r))
        kn = sum(1 for r in sub_n if pred_union(r))
        por_tam[esc] = {
            "positivos": len(sub_p),
            "recall_total": round(kp / max(1, len(sub_p)), 4),
            "wilson_95_total": list(p1.wilson_95(kp, len(sub_p))),
            "cara_cabeza": len(sub_c),
            "recall_cara_cabeza": round(kc / max(1, len(sub_c)), 4),
            "negativos": len(sub_n),
            "tasa_descarte_negativos": round(kn / max(1, len(sub_n)), 4),
        }

    por_detector = {
        "solo_F": _evaluar_predicado(registros, lambda r: r["s_F"] >= t_f),
        "solo_P": _evaluar_predicado(registros, lambda r: r["s_P"] >= t_p),
        "solo_M": _evaluar_predicado(registros, lambda r: r["s_M"] >= t_m),
        "union_F_P": _evaluar_predicado(registros, lambda r: (r["s_F"] >= t_f) or (r["s_P"] >= t_p)),
        "union_F_M": _evaluar_predicado(registros, lambda r: (r["s_F"] >= t_f) or (r["s_M"] >= t_m)),
        "union_P_M": _evaluar_predicado(registros, lambda r: (r["s_P"] >= t_p) or (r["s_M"] >= t_m)),
    }
    res["por_tamano"] = por_tam
    res["por_detector"] = por_detector
    return res


def elegir_en_A_y_verificar_en_B(regs_a: list[dict], regs_b: list[dict]) -> dict:
    """Aplica las reglas exactas de §6.5 para seleccionar (t_F, t_P, t_M) en A y verificar una sola vez en B."""
    rejilla_a: list[dict] = []
    cumplen_a: list[dict] = []
    for t_f in REJILLA_TF:
        for t_p in REJILLA_TP:
            for t_m in REJILLA_TM:
                ev_a = evaluar_terna(regs_a, t_f, t_p, t_m, con_desglose=False)
                resumen = {
                    "t_F": t_f,
                    "t_P": t_p,
                    "t_M": t_m,
                    "recall_total": ev_a["recall_total"],
                    "recall_cara_cabeza": ev_a["recall_cara_cabeza"],
                    "recall_cuerpo": ev_a["recall_cuerpo"],
                    "tasa_descarte_negativos": ev_a["tasa_descarte_negativos"],
                }
                rejilla_a.append(resumen)
                if ev_a["recall_total"] >= 0.97 and ev_a["recall_cara_cabeza"] >= 0.97:
                    cumplen_a.append(resumen)

    if cumplen_a:
        # Menor descarte en negativos; empate -> umbrales más altos por orden t_M, t_P, t_F
        cumplen_a.sort(key=lambda r: (r["tasa_descarte_negativos"], -r["t_M"], -r["t_P"], -r["t_F"]))
        elegido = cumplen_a[0]
        regla = "cumple_097_en_A_min_descarte_negativos"
    else:
        # Ninguna terna llega a 0,97/0,97 en A -> gana la de mayor recall_total
        rejilla_a_ord = sorted(
            rejilla_a,
            key=lambda r: (-r["recall_total"], -r["recall_cara_cabeza"], r["tasa_descarte_negativos"], -r["t_M"], -r["t_P"], -r["t_F"]),
        )
        elegido = rejilla_a_ord[0]
        regla = "ninguna_terna_llega_097_en_A_max_recall"

    t_f, t_p, t_m = elegido["t_F"], elegido["t_P"], elegido["t_M"]
    ev_a_final = evaluar_terna(regs_a, t_f, t_p, t_m, con_desglose=True)
    ev_b_final = evaluar_terna(regs_b, t_f, t_p, t_m, con_desglose=True)

    pasa_b = (
        ev_b_final["recall_total"] >= 0.95
        and ev_b_final["wilson_95_total"][0] >= 0.92
        and ev_b_final["recall_cara_cabeza"] >= 0.95
    )

    return {
        "eleccion_en_A": {
            "regla": regla,
            "ternas_que_cumplen_097_en_A": len(cumplen_a),
            "t_F_elegido": t_f,
            "t_P_elegido": t_p,
            "t_M_elegido": t_m,
            "metricas_A": ev_a_final,
        },
        "verificacion_unica_en_B": {
            "criterios": {
                "recall_total_min": 0.95,
                "wilson_li_95_total_min": 0.92,
                "recall_cara_cabeza_min": 0.95,
            },
            "pasa_paso_1_doble_prima": pasa_b,
            "aplicar_al_paquete_en_este_paso": False,
            "metricas_B": ev_b_final,
        },
        "rejilla_completa_A": rejilla_a,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Paso 1'' F1-P1 Opción C (§6.5): sensibilidad A/B F ∪ P ∪ M.")
    ap.add_argument("--dir-trabajo", type=Path, default=DIR_TRABAJO_DEFECTO)
    ap.add_argument("--salida-informe", type=Path, default=RUTA_INFORME_DEFECTO)
    ap.add_argument("--max-reloj-tanda-s", type=float, default=380.0)
    ap.add_argument("--hilos", type=int, default=2)
    args = ap.parse_args()

    t0 = time.monotonic()
    tc0 = time.process_time()

    oi.exigir_condiciones_openimages("validation", 1)
    licencias = oc.verificar_fichas_y_licencias()
    hosts_d2 = oi.hosts_autorizados_presupuesto(proposito="datos")
    oi.validar_host_autorizado(fab.BASE_URL_S3, hosts_d2, esquemas_permitidos=oi.ESQUEMAS_SOLO_HTTPS)
    presupuesto = oi.PresupuestoBytes(2 * 1024 * 1024 * 1024)

    args.dir_trabajo.mkdir(parents=True, exist_ok=True)
    ruta_ckpt = args.dir_trabajo / "scores_validation_ab.jsonl"
    ruta_tel = args.dir_trabajo / "telemetria_opcion_c.json"

    seleccion, meta_ref = p1.construir_referencia_ab()

    hechos_img: dict[str, list[dict]] = defaultdict(list)
    imgs_hechas: set[str] = set()
    if ruta_ckpt.is_file():
        with ruta_ckpt.open("r", encoding="utf-8") as f:
            for ln in f:
                if not ln.strip():
                    continue
                try:
                    d = json.loads(ln)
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
    det = oc.DetectorOpcionC(hilos=args.hilos)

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
                    s_f, s_p, s_m = det.puntuar_recorte(rec_im)
                    reg = {
                        "id": rec["id"],
                        "imagen": rec["imagen"],
                        "mitad": item["mitad"],
                        "clase": rec["clase"],
                        "verdad_ref": rec["verdad_ref"],
                        "escala_px": esc,
                        "s_F": s_f,
                        "s_P": s_p,
                        "s_M": s_m,
                        "ok": True,
                    }
                    f_out.write(json.dumps(reg, ensure_ascii=False) + "\n")
                    hechos_img[rec["imagen"]].append(reg)
                    nuevos_recortes += 1
                imgs_hechas.add(item["imagen"])
                nuevas_imgs += 1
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
        print(json.dumps({"estado": "parcial_reanudar", "telemetria": tel}, ensure_ascii=False, indent=2))
        return 0

    regs_a = [r for item in seleccion if item["mitad"] == "A" for r in hechos_img.get(item["imagen"], [])]
    regs_b = [r for item in seleccion if item["mitad"] == "B" for r in hechos_img.get(item["imagen"], [])]
    eval_ab = elegir_en_A_y_verificar_en_B(regs_a, regs_b)

    informe = {
        "hito": "F1-P1",
        "paso": "paso_1_doble_prima_opcion_c_sensibilidad_ab",
        "protocolo": "docs/axiom3/plan-f1-f2.md §6.5",
        "limitacion_mitad_B": (
            "Conforme a docs/axiom3/plan-f1-f2.md §6.5, la mitad B ya se utilizó una vez en §6.4 "
            "(EfficientDet-Lite0 + SigLIP2-B). No se ajustó ningún umbral sobre B, pero esta segunda "
            "verificación sobre B consta expresamente como limitación."
        ),
        "modelos": licencias,
        "lockfile_dependencias": str(oc.RUTA_LOCKFILE.relative_to(RAIZ)),
        "lockfile_sha256": axiom3.sha256_archivo(oc.RUTA_LOCKFILE),
        "semilla_referencia": p1.SEMILLA,
        "referencia_validation": meta_ref,
        "rejilla": {
            "t_F": REJILLA_TF,
            "t_P": REJILLA_TP,
            "t_M": REJILLA_TM,
        },
        **eval_ab,
        "telemetria": tel,
    }
    args.salida_informe.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    resumen = {
        "estado": "completo",
        "pasa_paso_1_doble_prima": eval_ab["verificacion_unica_en_B"]["pasa_paso_1_doble_prima"],
        "terna_elegida": (
            eval_ab["eleccion_en_A"]["t_F_elegido"],
            eval_ab["eleccion_en_A"]["t_P_elegido"],
            eval_ab["eleccion_en_A"]["t_M_elegido"],
        ),
        "A": {k: eval_ab["eleccion_en_A"]["metricas_A"][k] for k in ("recall_total", "wilson_95_total", "recall_cara_cabeza", "tasa_descarte_negativos")},
        "B": {k: eval_ab["verificacion_unica_en_B"]["metricas_B"][k] for k in ("recall_total", "wilson_95_total", "recall_cara_cabeza", "tasa_descarte_negativos")},
        "telemetria": tel,
    }
    print(json.dumps(resumen, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
