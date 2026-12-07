"""Fase 1: Vectoriza las 513 fotos reales de Wikimedia Commons con DINOv2-S T3 (actual) y SigLIP 2 B/16 (candidato),
evalúa la versión actual (T4 v2) en escenas reales nuevas, calcula etiquetas independientes con SigLIP 2 zero-shot
y selecciona los casos más informativos del `pool` (nunca de `reservado`) para revisión con Mistral.
"""
from __future__ import annotations

import base64
import json
import os
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from PIL import Image
from transformers import AutoModel, AutoTokenizer

RAIZ = Path(__file__).resolve().parents[3]
COMMONS_MAN = RAIZ / "local" / "commons" / "manifiesto_fotos.json"
DINO_ONNX = RAIZ / "public" / "models" / "dinov2s-t3-q8.onnx"
T4_V2_HEAD = RAIZ / "public" / "models" / "cabezas" / "t4-cabeza-v2-2.0.0.json"
SIGLIP_Q4 = RAIZ / "local" / "siglip2" / "siglip2-b16-vision-q4.onnx"
HF_CACHE = RAIZ / "local" / "hf_cache"
TAXONOMIA = RAIZ / "coordinacion" / "taxonomia" / "objetos.json"
SALIDA_T5 = RAIZ / "local" / "t5"

MEDIA_IMAGENET = np.array([0.485, 0.456, 0.406], dtype=np.float32)
DESV_IMAGENET = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def l2(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return np.where(n > 1e-12, x / n, x)


def prep_dino(im: Image.Image) -> np.ndarray:
    arr = np.asarray(im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    arr = (arr - MEDIA_IMAGENET) / DESV_IMAGENET
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def prep_siglip(im: Image.Image) -> np.ndarray:
    arr = np.asarray(im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def construir_textos_siglip2(clases_90: list[str]) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Calcula embeddings de texto SigLIP 2 (Apache-2.0) para las 90 clases usando prompts de la taxonomía."""
    cache_npz = SALIDA_T5 / "siglip2_textos_90.npz"
    if cache_npz.exists():
        d = np.load(cache_npz)
        return d["text_emb"], d["neg_emb"], float(d["logit_scale"]), float(d["logit_bias"])

    tax = json.loads(TAXONOMIA.read_text(encoding="utf-8"))
    clases_tax = {c["id"]: c for c in tax.get("clases", [])}

    os.environ["HF_HOME"] = str(HF_CACHE)
    repo = "google/siglip2-base-patch16-224"
    rev = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"
    tok = AutoTokenizer.from_pretrained(repo, revision=rev, cache_dir=str(HF_CACHE))
    model = AutoModel.from_pretrained(repo, revision=rev, cache_dir=str(HF_CACHE))
    model.eval()

    logit_scale = float(model.logit_scale.exp().item())
    logit_bias = float(model.logit_bias.item())

    text_vecs = []
    with torch.no_grad():
        for cid in clases_90:
            info = clases_tax.get(cid, {})
            prompts_en = info.get("prompts_en") or [cid.replace("_", " ")]
            frases = [f"a photo of a {p}" for p in prompts_en[:3]] + [f"a close-up photo of {prompts_en[0]}"]
            inp = tok(frases, padding="max_length", max_length=64, truncation=True, return_tensors="pt")
            emb = model.get_text_features(**inp).numpy().astype(np.float32)
            emb = l2(emb).mean(axis=0)
            text_vecs.append(l2(emb))

        neg_prompts = [
            "an empty wall with a shadow",
            "sunlight reflection on a floor or wall",
            "an empty wooden table surface",
            "floor tiles texture",
            "a wall light switch or electrical outlet",
            "metal keys on a keyring",
            "a padlock",
            "a stapler",
            "a usb flash drive",
            "a door handle",
        ]
        inp_neg = tok(neg_prompts, padding="max_length", max_length=64, truncation=True, return_tensors="pt")
        neg_emb = l2(model.get_text_features(**inp_neg).numpy().astype(np.float32))

    text_arr = np.stack(text_vecs, axis=0).astype(np.float32)
    np.savez(cache_npz, text_emb=text_arr, neg_emb=neg_emb, logit_scale=np.array(logit_scale), logit_bias=np.array(logit_bias))
    return text_arr, neg_emb, logit_scale, logit_bias


def main() -> None:
    SALIDA_T5.mkdir(parents=True, exist_ok=True)
    man = json.loads(COMMONS_MAN.read_text(encoding="utf-8"))
    items = man["items"]

    h = json.loads(T4_V2_HEAD.read_text(encoding="utf-8"))
    clases_90 = h["clases"]
    D_dino = int(h["dimension"])
    W_v2 = np.frombuffer(base64.b64decode(h["pesos"]["datos"]), dtype="<f4").reshape(len(clases_90), D_dino).astype(np.float64)
    b_v2 = np.frombuffer(base64.b64decode(h["sesgo"]), dtype="<f4").astype(np.float64)
    thr_v2 = float(h["umbral"])
    cal_a, cal_b = float(h["calibracion"]["a"]), float(h["calibracion"]["b"])

    # 1. Embeddings DINOv2-S T3 y SigLIP 2 Q4 para las 513 fotos reales
    cache_vec = SALIDA_T5 / "commons_embeddings.npz"
    if cache_vec.exists():
        d = np.load(cache_vec)
        X_dino = d["dino"]
        X_siglip = d["siglip"]
    else:
        opc = ort.SessionOptions()
        opc.intra_op_num_threads = 2
        opc.inter_op_num_threads = 1
        s_dino = ort.InferenceSession(str(DINO_ONNX), opc, providers=["CPUExecutionProvider"])
        s_sig = ort.InferenceSession(str(SIGLIP_Q4), opc, providers=["CPUExecutionProvider"])
        dino_in, dino_out = s_dino.get_inputs()[0].name, s_dino.get_outputs()[0].name
        sig_in, sig_out = s_sig.get_inputs()[0].name, s_sig.get_outputs()[0].name

        vecs_d, vecs_s = [], []
        t0 = time.monotonic()
        for idx, it in enumerate(items):
            with Image.open(RAIZ / it["archivo"]) as im:
                xd = prep_dino(im)
                xs = prep_siglip(im)
            hd = s_dino.run([dino_out], {dino_in: xd})[0][0]
            vecs_d.append(hd[1:].mean(axis=0).astype(np.float32))
            hs = s_sig.run([sig_out], {sig_in: xs})[0][0]
            vecs_s.append(hs.astype(np.float32))
            if (idx + 1) % 100 == 0 or idx + 1 == len(items):
                print(f"[vec] {idx+1}/{len(items)} fotos en {time.monotonic()-t0:.1f}s", flush=True)
        X_dino = np.stack(vecs_d, axis=0)
        X_siglip = np.stack(vecs_s, axis=0)
        np.savez(cache_vec, dino=X_dino, siglip=X_siglip)

    # 2. Verificador independiente SigLIP 2 zero-shot sobre las 513 fotos
    text_emb, neg_emb, logit_scale, logit_bias = construir_textos_siglip2(clases_90)
    Xs_n = l2(X_siglip.astype(np.float32))
    sim_pos = Xs_n @ text_emb.T
    sim_neg = (Xs_n @ neg_emb.T).max(axis=1)
    # Probabilidades SigLIP (sigmoide calibrada por logit_scale y logit_bias)
    logits_pos = sim_pos * logit_scale + logit_bias
    logits_neg = sim_neg * logit_scale + logit_bias
    zs_top1_idx = logits_pos.argmax(axis=1)
    zs_top1_logit = logits_pos[np.arange(len(items)), zs_top1_idx]
    zs_top1_prob = 1.0 / (1.0 + np.exp(-np.clip(zs_top1_logit, -30, 30)))
    zs_neg_prob = 1.0 / (1.0 + np.exp(-np.clip(logits_neg, -30, 30)))

    # 3. Evaluación real de T4 v2 actual sobre Wikimedia Commons (pool y reservado por separado)
    Xd_n = l2(X_dino.astype(np.float64))
    S_v2 = Xd_n @ W_v2.T + b_v2[None, :]
    v2_idx = S_v2.argmax(axis=1)
    v2_s1 = S_v2[np.arange(len(items)), v2_idx]
    part2 = np.partition(S_v2, -2, axis=1)
    v2_margin = v2_s1 - part2[:, -2]
    v2_conf = 1.0 / (1.0 + np.exp(-np.clip(cal_a + cal_b * v2_s1, -40, 40)))

    def evaluar_split(nombre_split: str) -> dict:
        indices = [i for i, it in enumerate(items) if it["particion"] == nombre_split]
        n_pos = n_neg = hit_fuerte = hit_suave = wrong_fuerte = wrong_suave = fp_neg_fuerte = fp_neg_suave = top1_ok = 0
        confusiones = Counter()
        por_clase = defaultdict(lambda: {"n": 0, "hit": 0, "abstain": 0, "wrong": 0})
        for i in indices:
            truth = items[i]["clase_fuente"]
            pred_c = clases_90[v2_idx[i]]
            s1, m, cf = float(v2_s1[i]), float(v2_margin[i]), float(v2_conf[i])
            fuerte = s1 >= thr_v2
            suave = (not fuerte) and (cf >= 0.70 and m >= 0.80)
            if truth == "desconocido":
                n_neg += 1
                if fuerte:
                    fp_neg_fuerte += 1
                    confusiones[("desconocido", pred_c)] += 1
                elif suave:
                    fp_neg_suave += 1
            else:
                n_pos += 1
                if pred_c == truth:
                    top1_ok += 1
                st = por_clase[truth]
                st["n"] += 1
                if fuerte:
                    if pred_c == truth:
                        hit_fuerte += 1
                        st["hit"] += 1
                    else:
                        wrong_fuerte += 1
                        st["wrong"] += 1
                        confusiones[(truth, pred_c)] += 1
                elif suave:
                    if pred_c == truth:
                        hit_suave += 1
                    else:
                        wrong_suave += 1
                    st["abstain"] += 1
                else:
                    st["abstain"] += 1

        emit_f = hit_fuerte + wrong_fuerte + fp_neg_fuerte
        emit_comb = emit_f + hit_suave + wrong_suave + fp_neg_suave
        peores = sorted(por_clase.items(), key=lambda kv: (kv[1]["hit"] / max(1, kv[1]["n"]), -kv[1]["n"]))[:15]
        return {
            "n": len(indices),
            "n_en_voc": n_pos,
            "n_desconocido": n_neg,
            "exactitud_top1_voc": round(top1_ok / max(1, n_pos), 4),
            "cobertura_fuerte": round(hit_fuerte / max(1, n_pos), 4),
            "precision_fuerte": round(hit_fuerte / max(1, emit_f), 4),
            "falsos_avisos_fuerte": wrong_fuerte + fp_neg_fuerte,
            "rechazo_desconocidos_fuerte": round(1 - fp_neg_fuerte / max(1, n_neg), 4),
            "cobertura_con_suave": round((hit_fuerte + hit_suave) / max(1, n_pos), 4),
            "precision_con_suave": round((hit_fuerte + hit_suave) / max(1, emit_comb), 4),
            "confusiones_top12": [{"real": t, "predicho": p, "veces": c} for (t, p), c in confusiones.most_common(12)],
            "peores_clases": [{"clase": c, **st} for c, st in peores],
        }

    # 4. Seleccionar los 40 casos MÁS INFORMATIVOS del `pool` (NUNCA de `reservado`!) para revisión con Mistral:
    #    - errores fuertes de T4 v2 (confusiones reales),
    #    - desacuerdos entre etiqueta de búsqueda Commons y verificador independiente SigLIP 2 zero-shot,
    #    - abstenciones dudosas en las clases más débiles.
    candidatos_mistral = []
    for i, it in enumerate(items):
        if it["particion"] != "pool":
            continue
        truth = it["clase_fuente"]
        pred_v2 = clases_90[v2_idx[i]]
        fuerte = bool(v2_s1[i] >= thr_v2)
        zs_pred = clases_90[zs_top1_idx[i]]
        zs_p = float(zs_top1_prob[i])
        zs_neg = float(zs_neg_prob[i])
        zs_label = "desconocido" if (zs_p < 0.08 or (zs_neg > zs_p and zs_neg > 0.15)) else zs_pred

        motivos = []
        prioridad = 0.0
        if truth == "desconocido" and fuerte:
            motivos.append("fp_desconocido_t4v2")
            prioridad += 5.0 + float(v2_s1[i])
        elif truth != "desconocido" and fuerte and pred_v2 != truth:
            motivos.append("error_fuerte_t4v2")
            prioridad += 4.5 + float(v2_s1[i])
        if zs_label != truth:
            motivos.append("discrepancia_commons_vs_siglip2")
            prioridad += 3.0 + abs(zs_p - 0.5)
        if truth != "desconocido" and (not fuerte) and pred_v2 != truth:
            motivos.append("abstencion_erronea_t4v2")
            prioridad += 2.0
        elif truth != "desconocido" and (not fuerte):
            motivos.append("abstencion_margen_bajo")
            prioridad += 1.0 - float(v2_margin[i]) * 0.2

        if motivos:
            candidatos_mistral.append({
                "idx": i,
                "id": it["id"],
                "archivo": it["archivo"],
                "titulo_commons": it["titulo_commons"],
                "clase_fuente": truth,
                "t4v2_pred": pred_v2,
                "t4v2_score": round(float(v2_s1[i]), 3),
                "t4v2_fuerte": fuerte,
                "siglip2_zs_pred": zs_label,
                "siglip2_zs_prob": round(zs_p, 4),
                "siglip2_neg_prob": round(zs_neg, 4),
                "motivos": motivos,
                "prioridad": round(prioridad, 3),
            })

    # Selección diversa (máximo 2 casos por clase_fuente) de los 40 más informativos del `pool`
    candidatos_mistral.sort(key=lambda r: -r["prioridad"])
    seleccion_mistral = []
    por_cl = Counter()
    for c in candidatos_mistral:
        lim = 6 if c["clase_fuente"] == "desconocido" else 2
        if por_cl[c["clase_fuente"]] >= lim:
            continue
        seleccion_mistral.append(c)
        por_cl[c["clase_fuente"]] += 1
        if len(seleccion_mistral) >= 40:
            break

    # Guardar metadatos enriquecidos del verificador independiente SigLIP 2 sobre todo el conjunto
    enriquecido = []
    for i, it in enumerate(items):
        zs_pred = clases_90[zs_top1_idx[i]]
        zs_p = float(zs_top1_prob[i])
        zs_neg = float(zs_neg_prob[i])
        zs_label = "desconocido" if (zs_p < 0.08 or (zs_neg > zs_p and zs_neg > 0.15)) else zs_pred
        enriquecido.append({
            **it,
            "t4v2_pred": clases_90[v2_idx[i]],
            "t4v2_score": round(float(v2_s1[i]), 4),
            "t4v2_fuerte": bool(v2_s1[i] >= thr_v2),
            "siglip2_zs_label": zs_label,
            "siglip2_zs_prob": round(zs_p, 4),
            "siglip2_neg_prob": round(zs_neg, 4),
        })

    diagnostico = {
        "fecha": "2026-12-07",
        "fuente_escenas_reales": "Wikimedia Commons (CC0 / Public domain / CC BY / CC BY-SA)",
        "baseline_t4v2_en_pool": evaluar_split("pool"),
        "baseline_t4v2_en_reservado": evaluar_split("reservado"),
        "concordancia_commons_vs_siglip2_zs_pool": round(
            sum(1 for r in enriquecido if r["particion"] == "pool" and r["siglip2_zs_label"] == r["clase_fuente"])
            / max(1, sum(1 for r in enriquecido if r["particion"] == "pool")),
            4,
        ),
        "casos_informativos_seleccionados_mistral": len(seleccion_mistral),
    }

    (SALIDA_T5 / "diagnostico_t4v2_commons.json").write_text(json.dumps(diagnostico, indent=2, ensure_ascii=False), encoding="utf-8")
    (SALIDA_T5 / "seleccion_mistral_pool.json").write_text(json.dumps(seleccion_mistral, indent=2, ensure_ascii=False), encoding="utf-8")
    (SALIDA_T5 / "commons_enriquecido.json").write_text(json.dumps(enriquecido, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(diagnostico, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
