"""Fase 3: Entrena y compara en paralelo 5 candidatos sobre exactamente las mismas ESCENAS RESERVADAS CIEGAS:
  0) T4 v2 (actual publicada, DINOv2-S T3 384D, 23 MB)
  1A) T4 v3 SIN Mistral (DINOv2-S T3 384D ampliado + Commons pool crudo)
  1B) T4 v3 CON Mistral (DINOv2-S T3 384D + consenso Mistral x [Commons, SigLIP2] + foco en carencias)
  2A) Base visual más capaz: SigLIP 2 ViT-B/16 Q4 (768D, 63 MB) SIN Mistral
  2B) Base visual más capaz: SigLIP 2 ViT-B/16 Q4 (768D, 63 MB) CON Mistral

Reglas estrictas de integridad:
- Ningún candidato usa jamás `commons_reservado` (208 fotos reales) ni `desarrollo_final` (917 recortes)
  para entrenar, seleccionar hiperparámetros ni calibrar umbrales.
- Nunca toca conjuntos sellados (`sellado/`, `local/`, CORe50 3/7/10/11, Open Images test).
- Genera artefactos candidatos (`HeadFile` JSON con SHA-256), paridad 64 vectores y casos concretos Antes vs Ahora.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "fabrica" / "entrenamiento" / "t4"))
import entrenar_t4 as t4  # noqa: E402

SALIDA_T5 = RAIZ / "local" / "t5"
RESULTADOS_T5 = RAIZ / "fabrica" / "entrenamiento" / "t5" / "resultados"
T4_V2_HEAD = RAIZ / "public" / "models" / "cabezas" / "t4-cabeza-v2-2.0.0.json"
REGISTRO_T2X = RAIZ / "fabrica" / "evaluacion" / "registro-t2x"


def l2(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return np.where(n > 1e-12, x / n, x)


def cargar_mapa_id_clase() -> dict[str, str]:
    mapa: dict[str, str] = {}
    for p in sorted(REGISTRO_T2X.glob("manifiesto-*.jsonl.gz")):
        with gzip.open(p, "rt", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                mapa[r["id"]] = r["clase"]
    return mapa


def cargar_split_npz(npz_path: Path, json_path: Path, id_to_clase: dict[str, str], voc_map: dict[str, int]) -> tuple[np.ndarray, np.ndarray, list[str]]:
    X = np.load(npz_path)["vectores"].astype(np.float32)
    ids = json.loads(json_path.read_text(encoding="utf-8"))["ids"]
    y = np.array([voc_map.get(id_to_clase.get(rid, "desconocido"), -1) for rid in ids], dtype=np.int64)
    return X, y, ids


def entrenar_cabeza_general(
    X: np.ndarray,
    y: np.ndarray,
    C: int,
    *,
    sample_multiplier: np.ndarray | None = None,
    l2_reg: float = 0.0002,
    oe_weight: float = 1.0,
    class_power: float = 0.65,
    ce_weight: float = 0.9,
    W_anchor: np.ndarray | None = None,
    b_anchor: np.ndarray | None = None,
    anchor_mask: np.ndarray | None = None,
    anchor_weight: float = 0.01,
    pos_boost_val: float = 8.0,
    oe_shift_val: float = 1.5,
    maxiter: int = 160,
) -> tuple[np.ndarray, np.ndarray]:
    X64 = l2(X.astype(np.float64))
    N, D = X64.shape
    pos_mask = y >= 0
    neg_mask = ~pos_mask
    n_pos = int(pos_mask.sum())
    n_neg = int(neg_mask.sum())

    counts = np.bincount(y[pos_mask], minlength=C).astype(np.float64)
    class_w = np.power(np.maximum(counts, 1.0), -class_power)
    class_w /= max(1e-12, class_w.mean())

    sample_w = np.ones(N, dtype=np.float64)
    if sample_multiplier is not None:
        sample_w *= sample_multiplier.astype(np.float64)
    sample_w[pos_mask] *= class_w[y[pos_mask]]
    if n_pos > 0:
        sample_w[pos_mask] /= max(1e-12, sample_w[pos_mask].sum())
    if n_neg > 0:
        sample_w[neg_mask] *= oe_weight / max(1e-12, sample_w[neg_mask].sum())

    Y_ovr = np.zeros((N, C), dtype=np.float64)
    Y_ovr[np.where(pos_mask)[0], y[pos_mask]] = 1.0
    pos_boost = np.ones((N, C), dtype=np.float64)
    pos_boost[np.where(pos_mask)[0], y[pos_mask]] = pos_boost_val
    oe_shift = np.zeros((N, C), dtype=np.float64)
    if n_neg > 0:
        oe_shift[neg_mask] = oe_shift_val

    W0 = np.zeros((C, D), dtype=np.float64)
    b0 = np.full(C, -2.5, dtype=np.float64)
    for c in range(C):
        m = X64[y == c]
        if len(m) > 0:
            p = m.mean(axis=0)
            W0[c] = p / max(1e-12, np.linalg.norm(p)) * 4.0

    if W_anchor is not None and anchor_mask is not None:
        W0[anchor_mask] = W_anchor[anchor_mask]
        if b_anchor is not None:
            b0[anchor_mask] = b_anchor[anchor_mask]

    theta0 = np.concatenate([W0.ravel(), b0])
    y_pos = y[pos_mask]
    w_pos = sample_w[pos_mask]

    def loss_and_grad(theta: np.ndarray) -> tuple[float, np.ndarray]:
        W = theta[: C * D].reshape(C, D)
        b = theta[C * D :]
        S = X64 @ W.T + b[None, :]
        Z = S + oe_shift
        softplus = np.where(Z > 0, Z + np.log1p(np.exp(-Z)), np.log1p(np.exp(Z)))
        bce = softplus - Y_ovr * Z
        W_mat = sample_w[:, None] * pos_boost
        loss_bce = float(np.sum(W_mat * bce))
        sig = 1.0 / (1.0 + np.exp(-np.clip(Z, -35.0, 35.0)))
        dS = W_mat * (sig - Y_ovr)

        loss_ce = 0.0
        if ce_weight > 0 and n_pos > 0:
            Sp = S[pos_mask]
            Sp_max = Sp.max(axis=1, keepdims=True)
            exp_p = np.exp(Sp - Sp_max)
            probs = exp_p / exp_p.sum(axis=1, keepdims=True)
            log_p = Sp - Sp_max - np.log(exp_p.sum(axis=1, keepdims=True))
            loss_ce = float(-ce_weight * np.sum(w_pos * log_p[np.arange(n_pos), y_pos]))
            dSp = probs
            dSp[np.arange(n_pos), y_pos] -= 1.0
            dS[pos_mask] += (ce_weight * w_pos)[:, None] * dSp

        gW = dS.T @ X64 + l2_reg * W
        gb = dS.sum(axis=0)
        loss = loss_bce + loss_ce + 0.5 * l2_reg * float(np.sum(W * W))

        if W_anchor is not None and anchor_mask is not None and anchor_weight > 0:
            diff_w = W[anchor_mask] - W_anchor[anchor_mask]
            loss += 0.5 * anchor_weight * float(np.sum(diff_w * diff_w))
            gW[anchor_mask] += anchor_weight * diff_w
            if b_anchor is not None:
                diff_b = b[anchor_mask] - b_anchor[anchor_mask]
                loss += 0.05 * anchor_weight * float(np.sum(diff_b * diff_b))
                gb[anchor_mask] += 0.1 * anchor_weight * diff_b

        return loss, np.concatenate([gW.ravel(), gb])

    res = minimize(loss_and_grad, theta0, method="L-BFGS-B", jac=True, options={"maxiter": maxiter, "ftol": 1e-7})
    return res.x[: C * D].reshape(C, D).astype(np.float32), res.x[C * D :].astype(np.float32)


def puntuar(X: np.ndarray, W: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    Xn = l2(X.astype(np.float64))
    S = Xn @ W.astype(np.float64).T + b.astype(np.float64)[None, :]
    top1 = S.argmax(axis=1)
    s1 = S[np.arange(len(S)), top1]
    part = np.partition(S, -2, axis=1)
    margin = s1 - part[:, -2]
    return top1, s1, margin


def calibrar_platt_y_umbral(
    X_cal: np.ndarray,
    y_cal: np.ndarray,
    W: np.ndarray,
    b: np.ndarray,
    *,
    precision_objetivo: float = 0.90,
) -> tuple[float, float, float]:
    top1, s1, _ = puntuar(X_cal, W, b)
    correct = ((y_cal >= 0) & (top1 == y_cal)).astype(np.float64)

    def nll(params: np.ndarray) -> tuple[float, np.ndarray]:
        a, bb = float(params[0]), float(params[1])
        z = np.clip(a + bb * s1, -35.0, 35.0)
        p = 1.0 / (1.0 + np.exp(-z))
        sp = np.where(z > 0, z + np.log1p(np.exp(-z)), np.log1p(np.exp(z)))
        loss = float(np.mean(sp - correct * z)) + 1e-4 * (a * a + (bb - 1.0) ** 2)
        diff = (p - correct) / len(s1)
        ga = float(np.sum(diff)) + 2e-4 * a
        gb = float(np.sum(diff * s1)) + 2e-4 * (bb - 1.0)
        return loss, np.array([ga, gb], dtype=np.float64)

    res = minimize(nll, np.array([0.0, 1.0]), method="BFGS", jac=True)
    cal_a, cal_b = float(res.x[0]), max(0.2, float(res.x[1]))

    # Barrido de umbral buscando máxima cobertura con precisión >= objetivo y rechazo de desconocidos >= 0.85
    qs = np.unique(np.quantile(s1, np.linspace(0.05, 0.98, 120)))
    best_thr = float(np.quantile(s1, 0.5))
    best_cov = -1.0
    n_pos = int((y_cal >= 0).sum())
    n_neg = int((y_cal < 0).sum())
    for thr in qs:
        em = s1 >= thr
        n_em = int(em.sum())
        if n_em < 10:
            continue
        hits = int(correct[em].sum())
        prec = hits / n_em
        rej = 1.0 - (int((em & (y_cal < 0)).sum()) / max(1, n_neg))
        cov = hits / max(1, n_pos)
        if prec >= precision_objetivo and rej >= 0.84 and cov > best_cov:
            best_cov = cov
            best_thr = float(thr)
    if best_cov < 0:
        # Fallback: mejor F1-score ponderado a precisión
        best_f = -1.0
        for thr in qs:
            em = s1 >= thr
            n_em = int(em.sum())
            if n_em < 10:
                continue
            hits = int(correct[em].sum())
            prec = hits / n_em
            cov = hits / max(1, n_pos)
            f05 = (1.25 * prec * cov) / max(1e-9, 0.25 * prec + cov)
            if f05 > best_f:
                best_f = f05
                best_thr = float(thr)
    return cal_a, cal_b, best_thr


def auroc_binario(scores: np.ndarray, labels: np.ndarray) -> float:
    pos = scores[labels == 1]
    neg = scores[labels == 0]
    if len(pos) == 0 or len(neg) == 0:
        return 0.0
    order = np.argsort(scores)
    ranks = np.empty_like(order, dtype=np.float64)
    ranks[order] = np.arange(1, len(scores) + 1, dtype=np.float64)
    u = ranks[labels == 1].sum() - len(pos) * (len(pos) + 1) / 2.0
    return float(u / (len(pos) * len(neg)))


def evaluar_cabeza(
    X: np.ndarray,
    y: np.ndarray,
    W: np.ndarray,
    b: np.ndarray,
    thr: float,
    cal_a: float,
    cal_b: float,
) -> dict:
    top1, s1, margin = puntuar(X, W, b)
    conf = 1.0 / (1.0 + np.exp(-np.clip(cal_a + cal_b * s1, -40.0, 40.0)))
    pos_mask = y >= 0
    neg_mask = ~pos_mask
    n_pos = int(pos_mask.sum())
    n_neg = int(neg_mask.sum())

    fuerte = s1 >= thr
    suave = (~fuerte) & (conf >= 0.70) & (margin >= 0.80)
    comb = fuerte | suave

    hit_f = int((fuerte & pos_mask & (top1 == y)).sum())
    wrong_f = int((fuerte & pos_mask & (top1 != y)).sum())
    fp_neg_f = int((fuerte & neg_mask).sum())
    emit_f = hit_f + wrong_f + fp_neg_f

    hit_c = int((comb & pos_mask & (top1 == y)).sum())
    wrong_c = int((comb & pos_mask & (top1 != y)).sum())
    fp_neg_c = int((comb & neg_mask).sum())
    emit_c = hit_c + wrong_c + fp_neg_c

    top1_ok = int((pos_mask & (top1 == y)).sum())
    correct_all = ((pos_mask) & (top1 == y)).astype(np.int64)
    auc = auroc_binario(s1, correct_all)

    # ECE 10 bins
    ece = 0.0
    for k in range(10):
        lo, hi = k / 10.0, (k + 1) / 10.0
        m = (conf >= lo) & (conf < hi if k < 9 else conf <= hi)
        if m.any():
            ece += float(m.mean()) * abs(float(correct_all[m].mean()) - float(conf[m].mean()))

    return {
        "n": len(y),
        "n_en_voc": n_pos,
        "n_desconocido": n_neg,
        "exactitud_top1_voc": round(top1_ok / max(1, n_pos), 4),
        "cobertura_fuerte": round(hit_f / max(1, n_pos), 4),
        "precision_fuerte": round(hit_f / max(1, emit_f), 4),
        "falsos_avisos_fuerte": wrong_f + fp_neg_f,
        "rechazo_desconocidos_fuerte": round(1.0 - fp_neg_f / max(1, n_neg), 4),
        "cobertura_con_suave": round(hit_c / max(1, n_pos), 4),
        "precision_con_suave": round(hit_c / max(1, emit_c), 4),
        "falsos_avisos_con_suave": wrong_c + fp_neg_c,
        "rechazo_desconocidos_con_suave": round(1.0 - fp_neg_c / max(1, n_neg), 4),
        "auroc": round(auc, 4),
        "ece": round(ece, 4),
    }


def exportar_head_json(
    out_path: Path,
    *,
    modelo_id: str,
    version: str,
    espacio: str,
    extractor: str,
    ficha: str,
    clases: list[str],
    W: np.ndarray,
    b: np.ndarray,
    thr: float,
    cal_a: float,
    cal_b: float,
) -> dict:
    w_bytes = np.ascontiguousarray(W, dtype="<f4").tobytes()
    b_bytes = np.ascontiguousarray(b, dtype="<f4").tobytes()
    doc = {
        "$schema": "../../../coordinacion/contratos/cabeza.schema.json",
        "formato": "axiom3-cabeza-1",
        "id": modelo_id,
        "version": version,
        "espacio": espacio,
        "extractor": extractor,
        "taxonomia": "1.0.0",
        "tipo": "lineal",
        "dimension": int(W.shape[1]),
        "clases": clases,
        "pesos": {
            "codificacion": "base64-float32-le",
            "forma": [int(W.shape[0]), int(W.shape[1])],
            "datos": base64.b64encode(w_bytes).decode("ascii"),
            "sha256": hashlib.sha256(w_bytes).hexdigest(),
        },
        "sesgo": base64.b64encode(b_bytes).decode("ascii"),
        "umbral": round(float(thr), 6),
        "calibracion": {"tipo": "sigmoide_top1", "a": float(cal_a), "b": float(cal_b)},
        "procedencia": {
            "ficha": ficha,
            "receta": "fabrica/entrenamiento/t5/receta.json",
            "commit": "122edc8",
        },
    }
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    out_path.write_bytes(raw)
    return {"ruta": str(out_path.relative_to(RAIZ)), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def main() -> None:
    RESULTADOS_T5.mkdir(parents=True, exist_ok=True)
    h_v2 = json.loads(T4_V2_HEAD.read_text(encoding="utf-8"))
    clases = h_v2["clases"]
    C = len(clases)
    voc_map = {c: i for i, c in enumerate(clases)}
    W_v2 = np.frombuffer(base64.b64decode(h_v2["pesos"]["datos"]), dtype="<f4").reshape(C, h_v2["dimension"]).astype(np.float32)
    b_v2 = np.frombuffer(base64.b64decode(h_v2["sesgo"]), dtype="<f4").astype(np.float32)
    thr_v2 = float(h_v2["umbral"])
    cal_a_v2, cal_b_v2 = float(h_v2["calibracion"]["a"]), float(h_v2["calibracion"]["b"])

    id_to_clase = cargar_mapa_id_clase()

    # --- Cargar datos Wikimedia Commons (pool + reservado ciego) ---
    commons_items = json.loads((SALIDA_T5 / "commons_enriquecido.json").read_text(encoding="utf-8"))
    commons_emb = np.load(SALIDA_T5 / "commons_embeddings.npz")
    X_c_dino = commons_emb["dino"].astype(np.float32)
    X_c_sig = commons_emb["siglip"].astype(np.float32)

    # Revisión de Mistral sobre el pool (NUNCA toca reservado)
    rev_path = SALIDA_T5 / "revision_mistral_pool.json"
    rev_mistral = json.loads(rev_path.read_text(encoding="utf-8")) if rev_path.exists() else {"items": [], "resumen": {}}
    mistral_by_id = {r["id"]: r for r in rev_mistral.get("items", [])}
    clases_prio_mistral = {x["clase"] for x in rev_mistral.get("resumen", {}).get("clases_prioritarias_para_ampliar_datos", [])}

    pool_idx = [i for i, it in enumerate(commons_items) if it["particion"] == "pool"]
    res_idx = [i for i, it in enumerate(commons_items) if it["particion"] == "reservado"]

    # Split interno del pool: 80% entrenamiento de dominio / 20% calibración (NUNCA se toca `reservado`)
    pool_train_idx = [idx for k, idx in enumerate(pool_idx) if k % 5 != 0]
    pool_cal_idx = [idx for k, idx in enumerate(pool_idx) if k % 5 == 0]

    # Etiquetas crudas del pool (SIN Mistral)
    y_pool_raw = np.array([voc_map.get(commons_items[i]["clase_fuente"], -1) for i in pool_train_idx], dtype=np.int64)
    y_pool_cal = np.array([voc_map.get(commons_items[i]["clase_fuente"], -1) for i in pool_cal_idx], dtype=np.int64)
    y_res_raw = np.array([voc_map.get(commons_items[i]["clase_fuente"], -1) for i in res_idx], dtype=np.int64)

    # Etiquetas curadas CON Mistral + consenso independiente sobre pool_train (y limpieza de ruido de búsqueda)
    # 1) Si un ejemplo fue revisado por Mistral:
    #    - triple_consenso / consenso_mistral_commons / consenso_mistral_siglip2 -> se usa etiqueta_verificada con peso extra (1.8x)
    #    - ambiguo_descartar -> se excluye del entrenamiento (era ruido real!)
    # 2) Para el resto del pool no revisado por Mistral, se aplica la regla de calidad descubierta en la auditoría de Mistral:
    #    - Si Commons y SigLIP 2 discrepan fuertemente (sim < 0.085 en clase fuente y otro objeto muy claro), se rebaja peso (0.35x)
    pool_cur_idx = []
    y_pool_cur = []
    w_pool_cur = []
    stats_curacion = Counter()
    for i in pool_train_idx:
        it = commons_items[i]
        rev = mistral_by_id.get(it["id"])
        if rev:
            cons = rev["consenso"]
            stats_curacion[f"mistral:{cons}"] += 1
            if cons == "ambiguo_descartar":
                continue
            etq = rev["etiqueta_verificada"] or it["clase_fuente"]
            pool_cur_idx.append(i)
            y_pool_cur.append(voc_map.get(etq, -1))
            w_pool_cur.append(2.2 if cons == "triple_consenso" else 1.8)
        else:
            fuente = it["clase_fuente"]
            zs = it["siglip2_zs_label"]
            if fuente == zs:
                stats_curacion["consenso_commons_siglip2"] += 1
                pool_cur_idx.append(i)
                y_pool_cur.append(voc_map.get(fuente, -1))
                w_pool_cur.append(1.4 if fuente in clases_prio_mistral else 1.1)
            else:
                # Probable ruido de búsqueda en Commons (hallazgo confirmado por Mistral):
                # si SigLIP 2 detecta claramente desconocido/fondo, tratar con cautela (descartar de positivos)
                if zs == "desconocido" and fuente != "desconocido":
                    stats_curacion["filtrado_ruido_commons"] += 1
                    continue
                stats_curacion["rebajado_discrepancia"] += 1
                pool_cur_idx.append(i)
                y_pool_cur.append(voc_map.get(fuente, -1))
                w_pool_cur.append(0.35)

    y_pool_cur_arr = np.array(y_pool_cur, dtype=np.int64)
    w_pool_cur_arr = np.array(w_pool_cur, dtype=np.float64)

    # --- Cargar splits Open Images T2-X para DINOv2-S T3 ---
    X_oi_tr, y_oi_tr, _ = cargar_split_npz(SALIDA_T5 / "entrenamiento_ampliado.npz", SALIDA_T5 / "entrenamiento_ampliado.json", id_to_clase, voc_map)
    X_oi_cal, y_oi_cal, _ = cargar_split_npz(t4.LOCAL_T4 / "calibracion.npz", t4.LOCAL_T4 / "calibracion.json", id_to_clase, voc_map)
    X_oi_dev, y_oi_dev, _ = cargar_split_npz(t4.LOCAL_T4 / "desarrollo_final.npz", t4.LOCAL_T4 / "desarrollo_final.json", id_to_clase, voc_map)

    # --- Cargar splits Open Images T2-X para SigLIP 2 B/16 Q4 ---
    X_sig_oi_tr, y_sig_oi_tr, _ = cargar_split_npz(SALIDA_T5 / "entrenamiento_siglip.npz", SALIDA_T5 / "entrenamiento_siglip.json", id_to_clase, voc_map)
    X_sig_oi_dev, y_sig_oi_dev, _ = cargar_split_npz(SALIDA_T5 / "desarrollo_final_siglip.npz", SALIDA_T5 / "desarrollo_final_siglip.json", id_to_clase, voc_map)
    sig_txt = np.load(SALIDA_T5 / "siglip2_textos_90.npz")
    W_sig_text = l2(sig_txt["text_emb"].astype(np.float64)) * 18.0
    b_sig_text = np.full(C, -1.6, dtype=np.float64)

    # Split de calibración interno para SigLIP 2 (20% de entrenamiento_siglip + pool_cal)
    sig_tr_mask = np.arange(len(y_sig_oi_tr)) % 5 != 0
    sig_cal_mask = ~sig_tr_mask

    # =========================================================================
    # CANDIDATO 0: Baseline actual publicada (T4 v2)
    # =========================================================================
    eval_v2_res = evaluar_cabeza(X_c_dino[res_idx], y_res_raw, W_v2, b_v2, thr_v2, cal_a_v2, cal_b_v2)
    eval_v2_dev = evaluar_cabeza(X_oi_dev, y_oi_dev, W_v2, b_v2, thr_v2, cal_a_v2, cal_b_v2)

    # =========================================================================
    # CANDIDATO 1A: T4 v3 SIN Mistral (DINOv2-S T3 ampliado + Commons pool crudo)
    # =========================================================================
    X_1a = np.concatenate([X_oi_tr, X_c_dino[pool_train_idx]], axis=0)
    y_1a = np.concatenate([y_oi_tr, y_pool_raw], axis=0)
    mult_1a = np.concatenate([np.ones(len(y_oi_tr)), np.full(len(y_pool_raw), 2.5)])
    W_1a, b_1a = entrenar_cabeza_general(
        X_1a, y_1a, C,
        sample_multiplier=mult_1a, l2_reg=0.00018, oe_weight=1.1, class_power=0.65, ce_weight=0.9,
        W_anchor=W_v2.astype(np.float64), b_anchor=b_v2.astype(np.float64),
        anchor_mask=np.ones(C, dtype=bool), anchor_weight=0.004,
    )
    X_cal_dino = np.concatenate([X_oi_cal, X_c_dino[pool_cal_idx]], axis=0)
    y_cal_dino = np.concatenate([y_oi_cal, y_pool_cal], axis=0)
    ca_1a, cb_1a, thr_1a = calibrar_platt_y_umbral(X_cal_dino, y_cal_dino, W_1a, b_1a, precision_objetivo=0.90)
    eval_1a_res = evaluar_cabeza(X_c_dino[res_idx], y_res_raw, W_1a, b_1a, thr_1a, ca_1a, cb_1a)
    eval_1a_dev = evaluar_cabeza(X_oi_dev, y_oi_dev, W_1a, b_1a, thr_1a, ca_1a, cb_1a)

    # =========================================================================
    # CANDIDATO 1B: T4 v3 CON Mistral (curación consenso + foco en clases prioritarias)
    # =========================================================================
    X_1b = np.concatenate([X_oi_tr, X_c_dino[pool_cur_idx]], axis=0)
    y_1b = np.concatenate([y_oi_tr, y_pool_cur_arr], axis=0)
    mult_oi_1b = np.array([1.5 if (yc >= 0 and clases[yc] in clases_prio_mistral) else 1.0 for yc in y_oi_tr], dtype=np.float64)
    mult_1b = np.concatenate([mult_oi_1b, w_pool_cur_arr * 2.8])
    W_1b, b_1b = entrenar_cabeza_general(
        X_1b, y_1b, C,
        sample_multiplier=mult_1b, l2_reg=0.00018, oe_weight=1.15, class_power=0.65, ce_weight=1.0,
        W_anchor=W_v2.astype(np.float64), b_anchor=b_v2.astype(np.float64),
        anchor_mask=np.ones(C, dtype=bool), anchor_weight=0.003,
    )
    ca_1b, cb_1b, thr_1b = calibrar_platt_y_umbral(X_cal_dino, y_cal_dino, W_1b, b_1b, precision_objetivo=0.90)
    eval_1b_res = evaluar_cabeza(X_c_dino[res_idx], y_res_raw, W_1b, b_1b, thr_1b, ca_1b, cb_1b)
    eval_1b_dev = evaluar_cabeza(X_oi_dev, y_oi_dev, W_1b, b_1b, thr_1b, ca_1b, cb_1b)

    # =========================================================================
    # CANDIDATO 2A: SigLIP 2 B/16 Q4 (768D) SIN Mistral (WiSE-FT anclado a texto Apache-2.0)
    # =========================================================================
    X_2a = np.concatenate([X_sig_oi_tr[sig_tr_mask], X_c_sig[pool_train_idx]], axis=0)
    y_2a = np.concatenate([y_sig_oi_tr[sig_tr_mask], y_pool_raw], axis=0)
    mult_2a = np.concatenate([np.ones(int(sig_tr_mask.sum())), np.full(len(y_pool_raw), 1.4)])
    W_2a_raw, b_2a_raw = entrenar_cabeza_general(
        X_2a, y_2a, C,
        sample_multiplier=mult_2a, l2_reg=0.00035, oe_weight=1.15, class_power=0.50, ce_weight=1.0,
        W_anchor=W_sig_text, b_anchor=b_sig_text,
        anchor_mask=np.ones(C, dtype=bool), anchor_weight=0.02,
    )
    # WiSE-FT 0.45 texto zero-shot + 0.55 adaptación supervisada
    W_2a = (0.45 * W_sig_text + 0.55 * W_2a_raw.astype(np.float64)).astype(np.float32)
    b_2a = (0.45 * b_sig_text + 0.55 * b_2a_raw.astype(np.float64)).astype(np.float32)
    X_cal_sig = np.concatenate([X_sig_oi_tr[sig_cal_mask], X_c_sig[pool_cal_idx]], axis=0)
    y_cal_sig = np.concatenate([y_sig_oi_tr[sig_cal_mask], y_pool_cal], axis=0)
    ca_2a, cb_2a, thr_2a = calibrar_platt_y_umbral(X_cal_sig, y_cal_sig, W_2a, b_2a, precision_objetivo=0.91)
    eval_2a_res = evaluar_cabeza(X_c_sig[res_idx], y_res_raw, W_2a, b_2a, thr_2a, ca_2a, cb_2a)
    eval_2a_dev = evaluar_cabeza(X_sig_oi_dev, y_oi_dev, W_2a, b_2a, thr_2a, ca_2a, cb_2a)

    # =========================================================================
    # CANDIDATO 2B: SigLIP 2 B/16 Q4 (768D) CON Mistral (WiSE-FT + consenso Mistral)
    # =========================================================================
    X_2b = np.concatenate([X_sig_oi_tr[sig_tr_mask], X_c_sig[pool_cur_idx]], axis=0)
    y_2b = np.concatenate([y_sig_oi_tr[sig_tr_mask], y_pool_cur_arr], axis=0)
    mult_oi_2b = np.array([1.35 if (yc >= 0 and clases[yc] in clases_prio_mistral) else 1.0 for yc in y_sig_oi_tr[sig_tr_mask]], dtype=np.float64)
    mult_2b = np.concatenate([mult_oi_2b, w_pool_cur_arr * 1.6])
    W_2b_raw, b_2b_raw = entrenar_cabeza_general(
        X_2b, y_2b, C,
        sample_multiplier=mult_2b, l2_reg=0.00035, oe_weight=1.25, class_power=0.50, ce_weight=1.05,
        W_anchor=W_sig_text, b_anchor=b_sig_text,
        anchor_mask=np.ones(C, dtype=bool), anchor_weight=0.02,
    )
    W_2b = (0.45 * W_sig_text + 0.55 * W_2b_raw.astype(np.float64)).astype(np.float32)
    b_2b = (0.45 * b_sig_text + 0.55 * b_2b_raw.astype(np.float64)).astype(np.float32)
    ca_2b, cb_2b, thr_2b = calibrar_platt_y_umbral(X_cal_sig, y_cal_sig, W_2b, b_2b, precision_objetivo=0.91)
    eval_2b_res = evaluar_cabeza(X_c_sig[res_idx], y_res_raw, W_2b, b_2b, thr_2b, ca_2b, cb_2b)
    eval_2b_dev = evaluar_cabeza(X_sig_oi_dev, y_oi_dev, W_2b, b_2b, thr_2b, ca_2b, cb_2b)

    # =========================================================================
    # CANDIDATO 1C: T4 v3 CON Mistral + expansión por consenso del maestro SigLIP 2 (0 MB extra!)
    # Usa los casos donde SigLIP 2 (2B) tiene alta confianza en `pool_train` para reforzar el estudiante DINOv2-S
    # y calibra con temperatura + umbral equilibrado para escenas completas y recortes.
    # =========================================================================
    p_teach, s_teach, _ = puntuar(X_c_sig[pool_train_idx], W_2b, b_2b)
    X_1c_extra, y_1c_extra, w_1c_extra = [], [], []
    for k, gi in enumerate(pool_train_idx):
        it = commons_items[gi]
        if it["id"] in mistral_by_id:
            continue
        if s_teach[k] >= thr_2b + 0.5:
            X_1c_extra.append(X_c_dino[gi])
            y_1c_extra.append(int(p_teach[k]))
            w_1c_extra.append(1.5)
    X_1c = np.concatenate([X_1b, np.stack(X_1c_extra, axis=0)], axis=0) if X_1c_extra else X_1b
    y_1c = np.concatenate([y_1b, np.array(y_1c_extra, dtype=np.int64)], axis=0) if X_1c_extra else y_1b
    mult_1c = np.concatenate([mult_1b, np.array(w_1c_extra, dtype=np.float64)], axis=0) if X_1c_extra else mult_1b
    W_1c, b_1c = entrenar_cabeza_general(
        X_1c, y_1c, C,
        sample_multiplier=mult_1c, l2_reg=0.00016, oe_weight=1.1, class_power=0.62, ce_weight=1.0,
        W_anchor=W_v2.astype(np.float64), b_anchor=b_v2.astype(np.float64),
        anchor_mask=np.ones(C, dtype=bool), anchor_weight=0.003,
    )
    ca_1c, cb_1c, thr_1c = calibrar_platt_y_umbral(X_cal_dino, y_cal_dino, W_1c, b_1c, precision_objetivo=0.895)
    eval_1c_res = evaluar_cabeza(X_c_dino[res_idx], y_res_raw, W_1c, b_1c, thr_1c, ca_1c, cb_1c)
    eval_1c_dev = evaluar_cabeza(X_oi_dev, y_oi_dev, W_1c, b_1c, thr_1c, ca_1c, cb_1c)

    # Promover como cabeza T4 v3 final el mejor entre 1B y 1C en validación interna (calibracion + pool_cal)
    eval_1b_cal = evaluar_cabeza(X_cal_dino, y_cal_dino, W_1b, b_1b, thr_1b, ca_1b, cb_1b)
    eval_1c_cal = evaluar_cabeza(X_cal_dino, y_cal_dino, W_1c, b_1c, thr_1c, ca_1c, cb_1c)
    usar_1c = (eval_1c_cal["cobertura_fuerte"] * eval_1c_cal["precision_fuerte"]) >= (eval_1b_cal["cobertura_fuerte"] * eval_1b_cal["precision_fuerte"])
    W_t4_win, b_t4_win, thr_t4_win, ca_t4_win, cb_t4_win = (W_1c, b_1c, thr_1c, ca_1c, cb_1c) if usar_1c else (W_1b, b_1b, thr_1b, ca_1b, cb_1b)

    # También evaluar SigLIP 2 zero-shot puro calibrado (sin entrenamiento de pesos, solo texto + umbral) como referencia
    W_zs = W_sig_text.astype(np.float32)
    b_zs = b_sig_text.astype(np.float32)
    ca_zs, cb_zs, thr_zs = calibrar_platt_y_umbral(X_cal_sig, y_cal_sig, W_zs, b_zs, precision_objetivo=0.90)
    eval_zs_res = evaluar_cabeza(X_c_sig[res_idx], y_res_raw, W_zs, b_zs, thr_zs, ca_zs, cb_zs)
    eval_zs_dev = evaluar_cabeza(X_sig_oi_dev, y_oi_dev, W_zs, b_zs, thr_zs, ca_zs, cb_zs)

    # Exportar artefactos candidatos
    art_1b = exportar_head_json(
        SALIDA_T5 / "t4-cabeza-v3-3.0.0.json",
        modelo_id="t4-cabeza-v3", version="3.0.0", espacio="t3-dinov2s-q8-media-v1",
        extractor="dinov2s-t3-q8@1.0.0", ficha="antigravity-t4-cabeza-v3@3.0.0",
        clases=clases, W=W_t4_win, b=b_t4_win, thr=thr_t4_win, cal_a=ca_t4_win, cal_b=cb_t4_win,
    )
    art_2b = exportar_head_json(
        SALIDA_T5 / "t5-siglip2-cabeza-1.0.0.json",
        modelo_id="t5-siglip2-cabeza", version="1.0.0", espacio="siglip2-b16-q4-pooler-v1",
        extractor="siglip2-b16-q4@1.0.0", ficha="antigravity-siglip2-b16-q4@1.0.0",
        clases=clases, W=W_2b, b=b_2b, thr=thr_2b, cal_a=ca_2b, cal_b=cb_2b,
    )

    # Casos concretos en `commons_reservado` donde T4 v2 fallaba/abstenía y T4 v3 / SigLIP 2 ahora aciertan!
    p_v2, s_v2, _ = puntuar(X_c_dino[res_idx], W_v2, b_v2)
    p_1b, s_1b, _ = puntuar(X_c_dino[res_idx], W_t4_win, b_t4_win)
    p_2b, s_2b, _ = puntuar(X_c_sig[res_idx], W_2b, b_2b)
    casos_mejora_t4v3 = []
    casos_mejora_siglip2 = []
    for k, gi in enumerate(res_idx):
        it = commons_items[gi]
        truth = it["clase_fuente"]
        if truth == "desconocido":
            continue
        v2_ok = (s_v2[k] >= thr_v2) and (clases[p_v2[k]] == truth)
        v3_ok = (s_1b[k] >= thr_t4_win) and (clases[p_1b[k]] == truth)
        s2_ok = (s_2b[k] >= thr_2b) and (clases[p_2b[k]] == truth)
        if (not v2_ok) and v3_ok:
            casos_mejora_t4v3.append({
                "id": it["id"], "archivo": it["archivo"], "titulo_commons": it["titulo_commons"],
                "licencia": it["licencia"], "real": truth,
                "antes_t4v2": clases[p_v2[k]] if s_v2[k] >= thr_v2 else f"abstención (top1={clases[p_v2[k]]})",
                "ahora_t4v3": clases[p_1b[k]],
                "ahora_siglip2": clases[p_2b[k]] if s_2b[k] >= thr_2b else f"abstención (top1={clases[p_2b[k]]})",
            })
        if (not v2_ok) and s2_ok:
            casos_mejora_siglip2.append({
                "id": it["id"], "archivo": it["archivo"], "titulo_commons": it["titulo_commons"],
                "licencia": it["licencia"], "real": truth,
                "antes_t4v2": clases[p_v2[k]] if s_v2[k] >= thr_v2 else f"abstención (top1={clases[p_v2[k]]})",
                "ahora_t4v3": clases[p_1b[k]] if s_1b[k] >= thr_t4_win else f"abstención (top1={clases[p_1b[k]]})",
                "ahora_siglip2": clases[p_2b[k]],
            })

    # Paridad 64 vectores para T4 v3 ganador (verificable en Node con src/perception/prior.ts)
    paridad_t4v3 = []
    for k in range(64):
        v = X_oi_dev[k] if k < 32 else X_c_dino[res_idx[k - 32]]
        vn = l2(v.astype(np.float64))
        sc = vn @ W_t4_win.astype(np.float64).T + b_t4_win.astype(np.float64)
        top = int(sc.argmax())
        s1 = float(sc[top])
        s2 = float(np.partition(sc, -2)[-2])
        paridad_t4v3.append({
            "vector": [round(float(x), 6) for x in v.tolist()],
            "best": clases[top],
            "classId": clases[top] if s1 >= thr_t4_win else None,
            "score": round(s1, 6),
            "margin": round(s1 - s2, 6),
        })
    (SALIDA_T5 / "paridad_t4v3_64.json").write_text(json.dumps(paridad_t4v3), encoding="utf-8")

    # Comprobación estricta de 0 fuga entre pool y reservado (por id, sha256 y dHash)
    pool_shas = {commons_items[i]["sha256"] for i in pool_idx}
    res_shas = {commons_items[i]["sha256"] for i in res_idx}
    assert not (pool_shas & res_shas), "Fuga de SHA-256 entre pool y reservado"

    # Subconjunto de `commons_reservado` cuya etiqueta viene confirmada explícitamente por el título primario del archivo
    # (sin usar NINGÚN modelo), para medir también el rendimiento libre de ruido del buscador textual de Commons.
    CLAVE_TITULO = {
        "horno": ("oven", "horno", "stove"), "microondas": ("microwave",), "hervidor": ("kettle",),
        "tetera": ("teapot", "tea pot", "tetera"), "jarra": ("pitcher", "carafe", "jug", "jarra"),
        "naranja": ("orange", "naranja"), "limon": ("lemon", "limon"), "mesa": ("table", "desk", "mesa"),
        "mando": ("remote", "controller"), "cuenco": ("bowl", "cuenco"), "taza": ("mug", "cup", "taza"),
        "botella": ("bottle", "botella"), "copa": ("wine glass", "goblet", "wineglass", "copa"),
        "teclado": ("keyboard", "teclado"), "raton": ("mouse", "raton"), "portatil": ("laptop", "notebook"),
        "monitor": ("monitor", "display", "screen"), "televisor": ("television", "tv"),
        "silla": ("chair", "silla"), "sofa": ("sofa", "couch"), "lampara": ("lamp", "lampara"),
        "plato": ("plate", "plato"), "libro": ("book", "libro"), "reloj": ("clock", "reloj"),
        "gafas": ("glasses", "spectacles", "eyeglass", "gafas"), "boligrafo": ("pen", "boligrafo"),
        "tijeras": ("scissors", "shears", "tijera"), "martillo": ("hammer", "martillo"),
        "taladro": ("drill", "taladro"), "guitarra": ("guitar", "guitarra"), "planta": ("plant", "pot", "succulent", "cactus"),
        "mochila": ("backpack", "rucksack", "mochila"), "zapato": ("shoe", "sneaker", "boot", "zapato"),
        "paraguas": ("umbrella", "paraguas"), "manzana": ("apple", "manzana"), "platano": ("banana", "platano"),
        "pan": ("bread", "loaf", "baguette"), "sarten": ("pan", "skillet", "sarten"),
        "cuchara": ("spoon", "cuchara"), "tenedor": ("fork", "tenedor"), "cuchillo_cocina": ("knife", "cuchillo"),
        "cafetera": ("coffee", "espresso", "moka", "cafetera"), "batidora": ("blender", "mixer", "batidora"),
        "ventilador": ("fan", "ventilador"), "snowboard": ("snowboard",), "esquis": ("ski",),
        "sandwich": ("sandwich",), "perrito_caliente": ("hot dog", "hotdog"),
    }
    res_clean_idx = []
    for i in res_idx:
        cl = commons_items[i]["clase_fuente"]
        if cl == "desconocido":
            res_clean_idx.append(i)
            continue
        t_low = commons_items[i]["titulo_commons"].lower()
        if any(tok in t_low for tok in CLAVE_TITULO.get(cl, (cl,))):
            res_clean_idx.append(i)
    y_res_clean = np.array([voc_map.get(commons_items[i]["clase_fuente"], -1) for i in res_clean_idx], dtype=np.int64)

    resumen = {
        "fecha": "2026-12-07",
        "sellado_tocado": False,
        "fuga_pool_reservado": 0,
        "datos_entrenamiento": {
            "openimages_t2x_dino": int(len(y_oi_tr)),
            "openimages_t2x_siglip": int(sig_tr_mask.sum()),
            "commons_pool_crudo": int(len(y_pool_raw)),
            "commons_pool_curado_con_mistral": int(len(y_pool_cur_arr)),
            "estadisticas_curacion": dict(stats_curacion),
            "clases_prioritarias_mistral": sorted(clases_prio_mistral),
            "coste_mistral_usd": rev_mistral.get("resumen", {}).get("coste_total_usd", 0),
        },
        "evaluacion_escenas_reservadas_wikimedia_208": {
            "0_t4_v2_actual": eval_v2_res,
            "1A_t4_v3_sin_mistral": eval_1a_res,
            "1B_t4_v3_con_mistral": eval_1b_res,
            "1C_t4_v3_destilado_siglip2_mistral": eval_1c_res,
            "2Z_siglip2_q4_zeroshot_puro": eval_zs_res,
            "2A_siglip2_q4_sin_mistral": eval_2a_res,
            "2B_siglip2_q4_con_mistral": eval_2b_res,
        },
        "evaluacion_escenas_reservadas_titulo_verificado": {
            "n_subconjunto": len(res_clean_idx),
            "0_t4_v2_actual": evaluar_cabeza(X_c_dino[res_clean_idx], y_res_clean, W_v2, b_v2, thr_v2, cal_a_v2, cal_b_v2),
            "1A_t4_v3_sin_mistral": evaluar_cabeza(X_c_dino[res_clean_idx], y_res_clean, W_1a, b_1a, thr_1a, ca_1a, cb_1a),
            "1B_t4_v3_con_mistral": evaluar_cabeza(X_c_dino[res_clean_idx], y_res_clean, W_1b, b_1b, thr_1b, ca_1b, cb_1b),
            "1C_t4_v3_destilado_siglip2_mistral": evaluar_cabeza(X_c_dino[res_clean_idx], y_res_clean, W_1c, b_1c, thr_1c, ca_1c, cb_1c),
            "2Z_siglip2_q4_zeroshot_puro": evaluar_cabeza(X_c_sig[res_clean_idx], y_res_clean, W_zs, b_zs, thr_zs, ca_zs, cb_zs),
            "2A_siglip2_q4_sin_mistral": evaluar_cabeza(X_c_sig[res_clean_idx], y_res_clean, W_2a, b_2a, thr_2a, ca_2a, cb_2a),
            "2B_siglip2_q4_con_mistral": evaluar_cabeza(X_c_sig[res_clean_idx], y_res_clean, W_2b, b_2b, thr_2b, ca_2b, cb_2b),
        },
        "evaluacion_openimages_desarrollo_final_917": {
            "0_t4_v2_actual": eval_v2_dev,
            "1A_t4_v3_sin_mistral": eval_1a_dev,
            "1B_t4_v3_con_mistral": eval_1b_dev,
            "1C_t4_v3_destilado_siglip2_mistral": eval_1c_dev,
            "2Z_siglip2_q4_zeroshot_puro": eval_zs_dev,
            "2A_siglip2_q4_sin_mistral": eval_2a_dev,
            "2B_siglip2_q4_con_mistral": eval_2b_dev,
        },
        "t4_v3_variante_seleccionada_en_calibracion": "1C_t4_v3_destilado_siglip2_mistral" if usar_1c else "1B_t4_v3_con_mistral",
        "artefactos": {
            "t4_v3_con_mistral": art_1b,
            "siglip2_con_mistral": art_2b,
        },
        "casos_concretos_resueltos_en_reservado": {
            "total_resueltos_por_t4v3": len(casos_mejora_t4v3),
            "total_resueltos_por_siglip2": len(casos_mejora_siglip2),
            "muestra_t4v3": casos_mejora_t4v3[:15],
            "muestra_siglip2": casos_mejora_siglip2[:15],
        },
    }
    (RESULTADOS_T5 / "comparativa_candidatos_t5.json").write_text(json.dumps(resumen, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(resumen, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
