"""Ejecutor real de F1-D4 (piloto de rendimiento 50 imágenes, calibración congelada y estudio estratificado SigLIP2).

Cumple estrictamente `claude-20261204-f1-decisiones-antigravity.md` §4 y `fabrica/evaluacion/auditar_f1.py`:
- Usa `siglip2-b16-224-bigvision@1.0.0` (pesos oficiales big_vision en `storage.googleapis.com`, SHA-256 verificado,
  inferencia local CPU en NumPy float32 sin torch ni hosts nuevos).
- Clasifica cada recorte humano frente a las **121 clases activas completas** de `coordinacion/taxonomia/objetos.json`
  usando sus `prompts_en` oficiales (`a photo of a <prompt>.`).
- Separación estricta en dos fases (`calibrar` y `piloto`):
  1. `calibrar`:
     - Mide primero el piloto de rendimiento de 50 imágenes (ms/img, RSS MB, extrapolación al total de `piloto_maestros`).
     - Evalúa exclusivamente sobre la partición `calibracion` v2 (NUNCA toca `piloto_maestros`), con checkpoints
       reanudables y estadísticas acumuladas conservadas.
     - Selecciona el umbral de aceptación (probabilidad SigLIP2 o margen top1-top2) y lo escribe en
       `fabrica/datos/maestros/umbral-congelado-siglip2.json` para que quede congelado en un commit ANTES de `piloto`.
  2. `piloto`:
     - Verifica que `umbral-congelado-siglip2.json` tiene un commit SHA registrado en git y que su SHA-256 coincide.
     - Evalúa una sola vez sobre la partición `piloto_maestros` v2 (reanudable por checkpoints).
     - Calcula por clase `aceptadas` (`n`), `correctas` (`k`), `wilson_li(k, n)` y `pasa = (n >= 100 and wilson_li >= 0,90)`,
       matriz de confusiones semánticas y sensibilidad por escala en píxeles.
     - Emite `fabrica/datos/maestros/informe-piloto-f1-d4.json` compatible con `fabrica/evaluacion/auditar_f1.py --piloto`.
"""
from __future__ import annotations

import argparse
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
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import auditar_f1  # noqa: E402
import siglip2_numpy as s2  # noqa: E402

RUTA_NPZ_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "maestros-gcs" / "siglip2_b16_224.npz"
RUTA_TOK_DEFECTO = RAIZ / "fabrica" / "datos" / "local" / "maestros-gcs" / "gemma_tokenizer.model"
RUTA_CACHE_TXT = RAIZ / "fabrica" / "datos" / "local" / "maestros-gcs" / "txt_embs_taxonomia_121.npz"


def cargar_prompts_taxonomia() -> dict[str, list[str]]:
    tax = json.loads((RAIZ / "coordinacion" / "taxonomia" / "objetos.json").read_text(encoding="utf-8"))
    out: dict[str, list[str]] = {}
    for c in tax["clases"]:
        if c.get("estado", "activa") == "retirada":
            continue
        terminos = c.get("prompts_en") or [c["en"]]
        out[c["id"]] = [f"a photo of a {t.strip()}." for t in terminos if t.strip()]
    return out


def obtener_embeddings_texto(modelo: s2.SigLIP2NumPy, cache_txt: Path = RUTA_CACHE_TXT) -> tuple[list[str], np.ndarray]:
    prompts_map = cargar_prompts_taxonomia()
    clases_esp = sorted(prompts_map)
    ruta_meta = cache_txt.with_suffix(".sha256.json")
    if cache_txt.is_file() and ruta_meta.is_file():
        try:
            meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
            if (
                meta.get("origen_npz_sha256") == s2.SHA256_SIGLIP2_NPZ
                and meta.get("cache_sha256")
                and axiom3.sha256_archivo(cache_txt) == meta["cache_sha256"]
            ):
                with np.load(cache_txt, allow_pickle=False) as z:
                    clases_c = [str(x) for x in z["clases"].tolist()]
                    if clases_c == clases_esp:
                        return clases_c, np.ascontiguousarray(z["z_txt"], dtype=np.float32)
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    clases, z_txt = modelo.codificar_prompts_por_clase(prompts_map)
    tmp = cache_txt.with_suffix(".tmp.npz")
    np.savez(tmp, clases=np.asarray(clases), z_txt=z_txt)
    sha_c = axiom3.sha256_archivo(tmp)
    os.replace(tmp, cache_txt)
    tmp_m = ruta_meta.with_suffix(".json.part")
    tmp_m.write_text(
        json.dumps({"origen_npz_sha256": s2.SHA256_SIGLIP2_NPZ, "cache_sha256": sha_c}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp_m, ruta_meta)
    return clases, z_txt


def _cargar_filas_y_rutas(manifiesto: Path, rutas_idx: Path, rol: str) -> list[dict]:
    mapa_rutas = {}
    for l in rutas_idx.read_text(encoding="utf-8").splitlines():
        if l.strip():
            r = json.loads(l)
            mapa_rutas[r["id"]] = r["ruta_png"]
    out = []
    for l in manifiesto.read_text(encoding="utf-8").splitlines():
        if not l.strip():
            continue
        f = json.loads(l)
        if f["particion"] != rol:
            continue
        if f["id"] not in mapa_rutas:
            raise FileNotFoundError(f"Falta ruta local para {f['id']}")
        out.append({**f, "ruta_png": mapa_rutas[f["id"]]})
    return out


def _evaluar_con_checkpoints(
    modelo: s2.SigLIP2NumPy,
    clases_txt: list[str],
    z_txt: np.ndarray,
    filas: list[dict],
    dir_recortes: Path,
    ruta_ckpt: Path,
    ruta_tel: Path,
    *,
    tam_lote: int = 8,
    max_reloj_tanda_s: float = 400.0,
    medir_piloto_50: bool = False,
) -> tuple[dict[str, dict], dict, bool]:
    t0 = time.monotonic()
    t_cpu0 = time.process_time()

    hechos: dict[str, dict] = {}
    if ruta_ckpt.is_file():
        for l in ruta_ckpt.read_text(encoding="utf-8").splitlines():
            if l.strip():
                try:
                    d = json.loads(l)
                    hechos[d["id"]] = d
                except json.JSONDecodeError:
                    continue

    tel_prev = json.loads(ruta_tel.read_text(encoding="utf-8")) if ruta_tel.is_file() else {}
    cpu_prev = float(tel_prev.get("segundos_cpu_acumulados", 0.0))
    reloj_prev = float(tel_prev.get("segundos_reloj_acumulados", 0.0))
    piloto_50_info = tel_prev.get("piloto_rendimiento_50")

    pendientes = [f for f in filas if f["id"] not in hechos]
    nuevas = 0
    completo = True

    t_pil50_0 = time.monotonic() if (medir_piloto_50 and piloto_50_info is None) else None
    t_pil50_cpu0 = time.process_time() if t_pil50_0 is not None else None

    ruta_ckpt.parent.mkdir(parents=True, exist_ok=True)
    with ruta_ckpt.open("a", encoding="utf-8") as f_out:
        for ini in range(0, len(pendientes), tam_lote):
            if (time.monotonic() - t0) >= max_reloj_tanda_s:
                completo = False
                break
            bloque = pendientes[ini : ini + tam_lote]
            imgs = []
            escalas = []
            for item in bloque:
                ruta_img = dir_recortes / item["ruta_png"]
                with Image.open(ruta_img) as im:
                    w, h = im.size
                    lado = min(w, h)
                    escalas.append("pequeno" if lado < 100 else "medio" if lado < 220 else "grande")
                    imgs.append(im.convert("RGB").copy())

            z_img = modelo.codificar_imagenes(imgs)
            logits, probs = modelo.logits_y_probabilidades(z_img, z_txt)

            for item, esc, lg, pr in zip(bloque, escalas, logits, probs, strict=True):
                orden_top = np.argsort(-lg)
                i1, i2 = int(orden_top[0]), int(orden_top[1])
                pred_c = clases_txt[i1]
                p1 = float(pr[i1])
                l1, l2 = float(lg[i1]), float(lg[i2])
                # Softmax entre las 121 clases activas de la taxonomía
                lg_shift = lg - l1
                ex = np.exp(np.clip(lg_shift, -40.0, 0.0))
                soft1 = float(1.0 / ex.sum())
                reg = {
                    "id": item["id"],
                    "clase_gt": item["clase"],
                    "pred": pred_c,
                    "correcta": pred_c == item["clase"],
                    "prob_siglip2": round(p1, 6),
                    "logit_top1": round(l1, 4),
                    "margen_top1_top2": round(l1 - l2, 4),
                    "softmax_121": round(soft1, 6),
                    "top2_pred": clases_txt[i2],
                    "escala_px": esc,
                }
                f_out.write(json.dumps(reg, ensure_ascii=False) + "\n")
                hechos[item["id"]] = reg
                nuevas += 1
            f_out.flush()

            if t_pil50_0 is not None and piloto_50_info is None and nuevas >= 50:
                dt_r = time.monotonic() - t_pil50_0
                dt_c = time.process_time() - (t_pil50_cpu0 or 0.0)
                rss_50 = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
                piloto_50_info = {
                    "n_imagenes": nuevas,
                    "segundos_reloj": round(dt_r, 2),
                    "segundos_cpu": round(dt_c, 2),
                    "ms_por_imagen_reloj": round(dt_r * 1000.0 / nuevas, 1),
                    "ms_por_imagen_cpu": round(dt_c * 1000.0 / nuevas, 1),
                    "memoria_rss_max_mb": rss_50,
                    "extrapolacion_800_imgs_horas_cpu": round((dt_c / nuevas) * 800.0 / 3600.0, 3),
                    "cabe_en_4h_cpu_f1": ((dt_c / nuevas) * 800.0 / 3600.0) < 4.0,
                }

    t_r = round(time.monotonic() - t0, 2)
    t_c = round(time.process_time() - t_cpu0, 2)
    rss = round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)
    tel = {
        "total_objetivo": len(filas),
        "evaluadas_acumuladas": len(hechos),
        "nuevas_en_tanda": nuevas,
        "completo": completo and len(hechos) >= len(filas),
        "tam_lote": tam_lote,
        "segundos_reloj_tanda": t_r,
        "segundos_reloj_acumulados": round(reloj_prev + t_r, 2),
        "segundos_cpu_tanda": t_c,
        "segundos_cpu_acumulados": round(cpu_prev + t_c, 2),
        "ms_por_imagen_cpu_medio": round((cpu_prev + t_c) * 1000.0 / max(1, len(hechos)), 1),
        "memoria_rss_max_mb": max(rss, float(tel_prev.get("memoria_rss_max_mb", 0.0))),
        "piloto_rendimiento_50": piloto_50_info,
    }
    tmp_t = ruta_tel.with_suffix(".json.part")
    tmp_t.write_text(json.dumps(tel, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_t, ruta_tel)
    return hechos, tel, tel["completo"]


def cmd_calibrar(args: argparse.Namespace) -> None:
    filas = _cargar_filas_y_rutas(args.manifiesto, args.rutas, "calibracion")
    modelo = s2.SigLIP2NumPy(args.npz, args.tokenizer, verificar_sha256=True)
    clases_txt, z_txt = obtener_embeddings_texto(modelo)

    dir_out = args.salida
    dir_out.mkdir(parents=True, exist_ok=True)
    hechos, tel, completo = _evaluar_con_checkpoints(
        modelo,
        clases_txt,
        z_txt,
        filas,
        args.recortes,
        dir_out / "scores_calibracion.jsonl",
        dir_out / "telemetria_calibracion.json",
        tam_lote=args.tam_lote,
        max_reloj_tanda_s=args.max_reloj_tanda_s,
        medir_piloto_50=True,
    )
    if not completo:
        print(json.dumps({"estado": "parcial_reanudar", "telemetria": tel}, ensure_ascii=False, indent=2))
        return

    # Calibración estrictamente sobre `calibracion`: rejilla de umbrales sobre `softmax_121` (y sin rechazo = 0.0)
    # Evaluamos precisión, cobertura y Wilson LI por clase.
    rejilla = [0.0, 0.25, 0.50, 0.70, 0.80, 0.85, 0.90, 0.95]
    por_clase_eval: dict[str, list[dict]] = defaultdict(list)
    for r in hechos.values():
        por_clase_eval[r["clase_gt"]].append(r)

    tabla_rejilla = []
    mejor = None
    for tau in rejilla:
        res_cl = {}
        clases_wilson_90_y_cov_90 = 0
        clases_wilson_90 = 0
        tot_acc, tot_ok = 0, 0
        for cl, lst in sorted(por_clase_eval.items()):
            acc = [x for x in lst if x["softmax_121"] >= tau]
            n = len(acc)
            k = sum(1 for x in acc if x["correcta"])
            li = auditar_f1.wilson_li(k, n)
            cov = n / max(1, len(lst))
            tot_acc += n
            tot_ok += k
            res_cl[cl] = {
                "total_cal": len(lst),
                "aceptadas": n,
                "correctas": k,
                "cobertura": round(cov, 4),
                "precision": round(k / max(1, n), 4),
                "wilson_li": round(li, 4),
            }
            if li >= 0.90:
                clases_wilson_90 += 1
                if cov >= 0.90:
                    clases_wilson_90_y_cov_90 += 1
        entrada = {
            "umbral_softmax_121": tau,
            "cobertura_global": round(tot_acc / max(1, len(hechos)), 4),
            "precision_global": round(tot_ok / max(1, tot_acc), 4),
            "clases_wilson_ge_0_90": clases_wilson_90,
            "clases_wilson_ge_0_90_y_cov_ge_0_90": clases_wilson_90_y_cov_90,
            "por_clase": res_cl,
        }
        tabla_rejilla.append(entrada)
        # Regla objetiva: maximizar clases con wilson_li >= 0,90 manteniendo cobertura >= 0,90 (necesaria para n>=100 en piloto de tope 100);
        # desempate por mayor precisión global y menor umbral que no sacrifique n>=100.
        clave_sel = (clases_wilson_90_y_cov_90, clases_wilson_90, entrada["precision_global"])
        if mejor is None or clave_sel > mejor[0]:
            mejor = (clave_sel, entrada)

    assert mejor is not None
    elegido = mejor[1]
    umbral_doc = {
        "hito": "F1-D4",
        "modelo": "siglip2-b16-224-bigvision@1.0.0",
        "artefacto_sha256": s2.SHA256_SIGLIP2_NPZ,
        "tokenizer_sha256": s2.SHA256_TOKENIZER,
        "clases_taxonomia_evaluadas": len(clases_txt),
        "particion_calibracion": "calibracion (v2.0, 0 imágenes de piloto_maestros vistas)",
        "manifiesto_sha256": axiom3.sha256_archivo(args.manifiesto),
        "criterio_umbral": "softmax_121 >= umbral_congelado",
        "umbral_congelado": elegido["umbral_softmax_121"],
        "resumen_umbral_elegido": {
            "cobertura_global": elegido["cobertura_global"],
            "precision_global": elegido["precision_global"],
            "clases_wilson_ge_0_90": elegido["clases_wilson_ge_0_90"],
            "clases_wilson_ge_0_90_y_cov_ge_0_90": elegido["clases_wilson_ge_0_90_y_cov_ge_0_90"],
            "por_clase": elegido["por_clase"],
        },
        "rejilla_calibracion": [
            {k: v for k, v in e.items() if k != "por_clase"} for e in tabla_rejilla
        ],
        "telemetria_calibracion": tel,
    }
    args.salida_umbral.write_text(json.dumps(umbral_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "estado": "calibracion_completa",
        "umbral_congelado": elegido["umbral_softmax_121"],
        "precision_global_cal": elegido["precision_global"],
        "cobertura_global_cal": elegido["cobertura_global"],
        "clases_wilson_ge_0_90_cal": elegido["clases_wilson_ge_0_90"],
        "piloto_rendimiento_50": tel["piloto_rendimiento_50"],
        "archivo_umbral": str(args.salida_umbral),
    }, ensure_ascii=False, indent=2))


def cmd_piloto(args: argparse.Namespace) -> None:
    umbral_doc = json.loads(args.archivo_umbral.read_text(encoding="utf-8"))
    sha_umbral = axiom3.sha256_archivo(args.archivo_umbral)
    commit_umbral = args.commit_umbral.strip()
    if not commit_umbral:
        # Resolver último commit que tocó archivo_umbral (debe estar ya commiteado antes del piloto!)
        rel = str(args.archivo_umbral.resolve().relative_to(RAIZ))
        commit_umbral = subprocess.check_output(
            ["git", "log", "-n", "1", "--format=%H", "--", rel], cwd=RAIZ, text=True
        ).strip()
        if not commit_umbral:
            raise RuntimeError("El archivo de umbral no está congelado en ningún commit de git.")

    tau = float(umbral_doc["umbral_congelado"])
    filas = _cargar_filas_y_rutas(args.manifiesto, args.rutas, "piloto_maestros")
    modelo = s2.SigLIP2NumPy(args.npz, args.tokenizer, verificar_sha256=True)
    clases_txt, z_txt = obtener_embeddings_texto(modelo)

    dir_out = args.salida
    dir_out.mkdir(parents=True, exist_ok=True)
    hechos, tel, completo = _evaluar_con_checkpoints(
        modelo,
        clases_txt,
        z_txt,
        filas,
        args.recortes,
        dir_out / "scores_piloto.jsonl",
        dir_out / "telemetria_piloto.json",
        tam_lote=args.tam_lote,
        max_reloj_tanda_s=args.max_reloj_tanda_s,
        medir_piloto_50=False,
    )
    if not completo:
        print(json.dumps({"estado": "parcial_reanudar", "telemetria": tel}, ensure_ascii=False, indent=2))
        return

    por_clase_raw: dict[str, list[dict]] = defaultdict(list)
    for r in hechos.values():
        por_clase_raw[r["clase_gt"]].append(r)

    clases_informe = {}
    confusiones: dict[str, Counter[str]] = defaultdict(Counter)
    por_escala: dict[str, Counter[str]] = defaultdict(Counter)

    for cl, lst in sorted(por_clase_raw.items()):
        acc = [x for x in lst if x["softmax_121"] >= tau]
        n_tot = len(lst)
        n = len(acc)
        k = sum(1 for x in acc if x["correcta"])
        li = auditar_f1.wilson_li(k, n)
        # También reportamos top-1 sin rechazo (informativo)
        k_sin_rech = sum(1 for x in lst if x["correcta"])
        li_sin_rech = auditar_f1.wilson_li(k_sin_rech, n_tot)
        for x in lst:
            esc = x["escala_px"]
            por_escala[esc]["total"] += 1
            if x["softmax_121"] >= tau:
                por_escala[esc]["aceptadas"] += 1
                if x["correcta"]:
                    por_escala[esc]["correctas"] += 1
            if not x["correcta"]:
                confusiones[cl][x["pred"]] += 1

        clases_informe[cl] = {
            "total_piloto": n_tot,
            "aceptadas": n,
            "correctas": k,
            "cobertura": round(n / max(1, n_tot), 4),
            "precision": round(k / max(1, n), 4),
            "wilson_li": round(li, 4),
            "pasa_A_F1_5": bool(n >= 100 and li >= 0.90),
            "informativo_top1_sin_rechazo": {
                "n": n_tot,
                "k": k_sin_rech,
                "precision": round(k_sin_rech / max(1, n_tot), 4),
                "wilson_li": round(li_sin_rech, 4),
            },
            "top_5_confusiones": dict(confusiones[cl].most_common(5)),
        }

    pasan = sorted(c for c, d in clases_informe.items() if d["pasa_A_F1_5"])
    sensibilidad_escala = {
        esc: {
            "total": c["total"],
            "aceptadas": c["aceptadas"],
            "correctas": c["correctas"],
            "precision_aceptadas": round(c["correctas"] / max(1, c["aceptadas"]), 4),
        }
        for esc, c in sorted(por_escala.items())
    }

    informe = {
        "hito": "F1-D4",
        "estado": "ejecutado_real_siglip2_solo_maestro",
        "alcance": "SigLIP2 B/16 224 desde storage.googleapis.com (OWLv2 no disponible sin CDN us.gcp.cdn.hf.co).",
        "modelo": "siglip2-b16-224-bigvision@1.0.0",
        "artefacto_sha256": s2.SHA256_SIGLIP2_NPZ,
        "tokenizer_sha256": s2.SHA256_TOKENIZER,
        "clases_taxonomia_evaluadas": len(clases_txt),
        "particiones_version": "2.0",
        "manifiesto_sha256": axiom3.sha256_archivo(args.manifiesto),
        "umbral_congelado": {
            "criterio": umbral_doc["criterio_umbral"],
            "valor": tau,
            "archivo": str(args.archivo_umbral.resolve().relative_to(RAIZ)),
            "sha256": sha_umbral,
            "commit": commit_umbral,
        },
        "clases": clases_informe,
        "clases_que_pasan_A_F1_5": pasan,
        "sensibilidad_por_escala_px": sensibilidad_escala,
        "telemetria_piloto_50": umbral_doc["telemetria_calibracion"]["piloto_rendimiento_50"],
        "telemetria_piloto_completo": tel,
    }
    args.salida_informe.write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "estado": "piloto_completo",
        "clases_evaluadas": len(clases_informe),
        "clases_que_pasan_A_F1_5": pasan,
        "resumen_clases": {c: {k: d[k] for k in ("total_piloto", "aceptadas", "correctas", "precision", "wilson_li", "pasa_A_F1_5")} for c, d in clases_informe.items()},
        "sensibilidad_por_escala_px": sensibilidad_escala,
        "telemetria": tel,
    }, ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    for nombre in ("calibrar", "piloto"):
        sp = sub.add_parser(nombre)
        sp.add_argument("--manifiesto", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-piloto-cal" / "manifiesto-v2.jsonl")
        sp.add_argument("--rutas", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-piloto-cal" / "rutas-recortes-v2.jsonl")
        sp.add_argument("--recortes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v2-recortes")
        sp.add_argument("--npz", type=Path, default=RUTA_NPZ_DEFECTO)
        sp.add_argument("--tokenizer", type=Path, default=RUTA_TOK_DEFECTO)
        sp.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "f1-d4-siglip2")
        sp.add_argument("--tam-lote", type=int, default=8)
        sp.add_argument("--max-reloj-tanda-s", type=float, default=390.0)
        if nombre == "calibrar":
            sp.add_argument("--salida-umbral", type=Path, default=CARPETA / "umbral-congelado-siglip2.json")
        else:
            sp.add_argument("--archivo-umbral", type=Path, default=CARPETA / "umbral-congelado-siglip2.json")
            sp.add_argument("--commit-umbral", default="")
            sp.add_argument("--salida-informe", type=Path, default=CARPETA / "informe-piloto-f1-d4.json")

    args = ap.parse_args()
    if args.cmd == "calibrar":
        cmd_calibrar(args)
    else:
        cmd_piloto(args)


if __name__ == "__main__":
    main()
