"""T6 · Cabeza de vocabulario abierto sobre SigLIP 2 (pooler 768-D).

Parte de los embeddings de texto de SigLIP 2 para los 1449 conceptos del vocabulario (zero-shot) y los ajusta con las
etiquetas verificadas de Open Images V7 (partición train, imágenes y recortes de cajas):

- Pérdida: BCE multietiqueta solo sobre etiquetas verificadas (positivas y negativas) + negativas débiles (peso bajo)
  para las no verificadas, porque Open Images es disperso.
- Regularización hacia la inicialización de texto: los conceptos con pocos ejemplos conservan el comportamiento zero-shot.
- Validación honesta: la partición validation de Open Images se divide por imagen en dos mitades fijas. La mitad A elige
  la época y calibra los umbrales por clase (precisión objetivo 0,8: es una hipótesis «también veo…»); la mitad B solo se usa para informar. Nunca se toca `test` ni los sellados.

Uso: HILOS=3 python3 -I fabrica/entrenamiento/t6/entrenar_vocab.py
Hiperparámetros por defecto (LR 0,15 · LAMBDA 0,002 · PESO_DEBIL 0,15 · 50 épocas) elegidos con la mitad A en una rejilla de 17 combinaciones.
Salida: local/t6/cabeza_vocab.npz y local/t6/cabeza_vocab_informe.json
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import torch

RAIZ = Path(__file__).resolve().parents[3]
T6 = RAIZ / "local" / "t6"
torch.set_num_threads(int(os.environ.get("HILOS", "3")))
torch.manual_seed(7)


def cargar_textos():
    t = np.load(T6 / "textos.npz", allow_pickle=True)
    emb = t["emb"].astype(np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    return list(t["ids"]), list(t["es"]), emb, float(t["logit_scale"]), float(t["logit_bias"])


def cargar_vectores(patron: str):
    xs, ids, etiquetas = [], [], []
    for f in sorted(glob.glob(str(T6 / os.environ.get("T6_VECTORES", "vectores") / patron))):
        d = np.load(f, allow_pickle=True)
        xs.append(d["siglip"].astype(np.float32))
        ids += list(d["ids"])
        etiquetas += list(d["etiquetas"])
    if not xs:
        return np.zeros((0, 768), np.float32), [], []
    x = np.concatenate(xs)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    return x, ids, etiquetas


def matriz_objetivo(ids, etiquetas, imagenes, col):
    """1 = positiva verificada, -1 = negativa verificada, 0 = desconocida."""
    y = np.zeros((len(ids), len(col)), np.int8)
    for r, (i, caja) in enumerate(zip(ids, etiquetas)):
        img_id = i.split("#")[0]
        info = imagenes.get(img_id)
        if info is None:
            continue
        if caja:  # recorte de caja: la etiqueta de la caja es positiva; las negativas de la imagen siguen valiendo
            if caja in col:
                y[r, col[caja]] = 1
        else:
            for l in info["pos"]:
                if l in col:
                    y[r, col[l]] = 1
        for l in info["neg"]:
            if l in col and y[r, col[l]] == 0:
                y[r, col[l]] = -1
    return y


def ap_por_clase(s: np.ndarray, y: np.ndarray, minimo: int = 5):
    res = {}
    for j in range(s.shape[1]):
        m = y[:, j] != 0
        yy = y[m, j] > 0
        if yy.sum() < minimo or (~yy).sum() < minimo:
            continue
        orden = np.argsort(-s[m, j])
        yy = yy[orden]
        tp = np.cumsum(yy)
        res[j] = float((tp / np.arange(1, len(yy) + 1))[yy].mean())
    return res


def auroc_por_clase(s: np.ndarray, y: np.ndarray, minimo: int = 5):
    """AUROC por clase solo con etiquetas verificadas (Mann-Whitney con rangos medios)."""
    res = {}
    for j in range(s.shape[1]):
        m = y[:, j] != 0
        yy = y[m, j] > 0
        npos, nneg = int(yy.sum()), int((~yy).sum())
        if npos < minimo or nneg < minimo:
            continue
        sc = s[m, j]
        orden = np.argsort(sc, kind="mergesort")
        rangos = np.empty(len(sc))
        rangos[orden] = np.arange(1, len(sc) + 1)
        _, inv, cuenta = np.unique(sc, return_inverse=True, return_counts=True)
        suma = np.bincount(inv, weights=rangos)
        rangos = (suma / cuenta)[inv]
        res[j] = float((rangos[yy].sum() - npos * (npos + 1) / 2) / (npos * nneg))
    return res


def ece(s: np.ndarray, y: np.ndarray, cajas: int = 15):
    """Error de calibración esperado de sigmoid(logit) sobre todas las entradas verificadas."""
    m = y != 0
    p = 1 / (1 + np.exp(-s[m]))
    yy = (y[m] > 0).astype(np.float64)
    idx = np.minimum((p * cajas).astype(int), cajas - 1)
    total = 0.0
    for k in range(cajas):
        sel = idx == k
        if sel.any():
            total += sel.sum() * abs(p[sel].mean() - yy[sel].mean())
    return float(total / max(1, len(p)))


def top1(s: np.ndarray, y: np.ndarray):
    v = y[np.arange(len(y)), s.argmax(1)]
    verif = (v != 0).sum()
    return {"precision": float((v == 1).sum() / max(1, verif)), "verificadas": float(verif / max(1, len(y)))}


def umbrales_por_clase(s: np.ndarray, y: np.ndarray, base: np.ndarray, precision_objetivo: float = 0.9, minimo: int = 8):
    """Umbral mínimo con el que la clase alcanza la precisión objetivo en la mitad A; si no hay datos, el base."""
    u = base.copy()
    for j in range(s.shape[1]):
        m = y[:, j] != 0
        yy = y[m, j] > 0
        if yy.sum() < minimo:
            continue
        sc = s[m, j]
        orden = np.argsort(-sc)
        sc, yy = sc[orden], yy[orden]
        prec = np.cumsum(yy) / np.arange(1, len(yy) + 1)
        ok = np.where(prec >= precision_objetivo)[0]
        if len(ok):
            u[j] = max(base[j], float(sc[ok[-1]]))
        else:
            u[j] = float(sc[0]) + 1e-3  # nunca alcanza la precisión: prácticamente se abstiene
    return u


def main():
    t0 = time.time()
    conjunto = json.load(open(T6 / os.environ.get("T6_CONJUNTO", "conjunto.json")))["particiones"]
    ids_c, es, emb, escala, sesgo = cargar_textos()
    col = {k: i for i, k in enumerate(ids_c)}
    C = len(ids_c)

    def vigentes(x, ids, et, imagenes):
        """Solo filas de imágenes que siguen en el conjunto (las retiradas por privacidad se descartan)."""
        m = np.array([i.split("#")[0] in imagenes for i in ids], dtype=bool)
        return x[m] if len(x) else x, [i for i, k in zip(ids, m) if k], [e for e, k in zip(et, m) if k]

    imtr, imva = conjunto["train"]["imagenes"], conjunto["validation"]["imagenes"]
    xtr_i, itr_i, etr_i = vigentes(*cargar_vectores("train-imagen-*.npz"), imtr)
    # CAJAS=0 entrena solo con imágenes completas (ablación); por defecto se añaden los recortes de caja.
    patron_cajas = "train-caja-*.npz" if os.environ.get("CAJAS", "1") != "0" else "__sin_cajas__*.npz"
    xtr_c, itr_c, etr_c = vigentes(*cargar_vectores(patron_cajas), imtr)
    xtr = np.concatenate([xtr_i, xtr_c]) if len(xtr_c) else xtr_i
    ytr = matriz_objetivo(itr_i + itr_c, etr_i + etr_c, conjunto["train"]["imagenes"], col)
    xva, iva, eva = vigentes(*cargar_vectores("validation-imagen-*.npz"), imva)
    yva = matriz_objetivo(iva, eva, conjunto["validation"]["imagenes"], col)
    # Mitades fijas de validación por huella del id de imagen.
    mitad = np.array([int(hashlib.sha256(i.encode()).hexdigest(), 16) % 2 for i in iva])
    A, B = mitad == 0, mitad == 1
    print(f"train {len(xtr)} (imágenes {len(xtr_i)}, cajas {len(xtr_c)}) · validación A {A.sum()} B {B.sum()}", flush=True)

    W0 = torch.tensor(emb * escala)
    b0 = torch.full((C,), sesgo)
    W = torch.nn.Parameter(W0.clone())
    b = torch.nn.Parameter(b0.clone())
    X = torch.tensor(xtr)
    Y = torch.tensor(ytr)
    peso = torch.where(Y != 0, torch.tensor(1.0), torch.tensor(float(os.environ.get("PESO_DEBIL", "0.15"))))
    # PESO_CAJAS reduce la influencia de los recortes frente a las imágenes completas. 0,5 se eligió en la mitad A
    # (máximo top-1 en recortes sin salir de la banda de ruido del mAP de imágenes); la mitad B solo se usa para informar.
    peso_cajas = float(os.environ.get("PESO_CAJAS", "0.5"))
    if len(xtr_c) and peso_cajas != 1:
        peso[len(xtr_i):] *= peso_cajas
    objetivo = (Y > 0).float()
    lam = float(os.environ.get("LAMBDA", "0.002"))
    opt = torch.optim.AdamW([W, b], lr=float(os.environ.get("LR", "0.15")), weight_decay=0.0)
    xa, ya = torch.tensor(xva[A]), yva[A]

    def puntuar(x):
        with torch.no_grad():
            return (x @ W.T + b).numpy()

    zs = ap_por_clase((torch.tensor(xva[A]) @ W0.T + b0).numpy(), ya)
    print(f"zero-shot A: mAP {np.mean(list(zs.values())):.4f} ({len(zs)} clases)", flush=True)
    mejor = (-1.0, None, None, 0)
    epocas = int(os.environ.get("EPOCAS", "50"))
    lote = 2048
    for ep in range(1, epocas + 1):
        perm = torch.randperm(len(X))
        total = 0.0
        for k in range(0, len(X), lote):
            idx = perm[k:k + lote]
            logits = X[idx] @ W.T + b
            perdida = torch.nn.functional.binary_cross_entropy_with_logits(logits, objetivo[idx], weight=peso[idx], reduction="sum") / len(idx)
            perdida = perdida + lam * ((W - W0) ** 2).sum() / C
            opt.zero_grad()
            perdida.backward()
            opt.step()
            total += float(perdida) * len(idx)
        aps = ap_por_clase(puntuar(xa), ya)
        m = float(np.mean([aps.get(j, zs[j]) for j in zs]))  # mismas clases que el zero-shot
        print(f"época {ep}: pérdida {total / len(X):.4f} · mAP A {m:.4f}", flush=True)
        if m > mejor[0]:
            mejor = (m, W.detach().clone(), b.detach().clone(), ep)

    W.data, b.data = mejor[1], mejor[2]
    sa = puntuar(xa)
    sb = puntuar(torch.tensor(xva[B]))
    sb0 = (torch.tensor(xva[B]) @ W0.T + b0).numpy()
    yb = yva[B]
    ap_b, ap_b0 = ap_por_clase(sb, yb), ap_por_clase(sb0, yb)
    comunes = sorted(set(ap_b) & set(ap_b0))
    # Umbrales por clase calibrados en A (precisión objetivo PRECISION_OBJETIVO) y umbral base para las clases sin datos.
    # El umbral base es el cuantil más bajo de la puntuación máxima con el que la precisión multietiqueta global en A
    # (solo etiquetas verificadas) alcanza PRECISION_GLOBAL. Todo se elige en A; B sigue intacta para el informe.
    def multi(s, y, u):
        pred = s >= u[None, :]
        v = y[pred]
        return {"precision": float((v == 1).sum() / max(1, (v != 0).sum())), "etiquetas_por_imagen": float(pred.sum() / len(s)),
                "cobertura": float((pred & (y == 1)).sum() / max(1, (y == 1).sum())),
                "verificadas": float((v != 0).mean() if len(v) else 0)}

    calibradas = np.array([((ya[:, j] > 0).sum() >= 8) for j in range(C)])
    objetivo_clase = float(os.environ.get("PRECISION_OBJETIVO", "0.8"))
    objetivo_global = float(os.environ.get("PRECISION_GLOBAL", "0.97"))
    base_q, umbrales = 0.95, None
    for q in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
        base = np.full(C, float(np.quantile(sa.max(1), q)))
        u = umbrales_por_clase(sa, ya, base, precision_objetivo=objetivo_clase)
        if multi(sa, ya, u)["precision"] >= objetivo_global:
            base_q, umbrales = q, u
            break
    if umbrales is None:
        umbrales = umbrales_por_clase(sa, ya, np.full(C, float(np.quantile(sa.max(1), base_q))), precision_objetivo=objetivo_clase)
    print(f"umbral base: cuantil {base_q} · clases calibradas {int(calibradas.sum())} de {C} · A {multi(sa, ya, umbrales)}", flush=True)

    informe = {
        "fecha": time.strftime("%Y-%m-%d"),
        "conceptos": C,
        "entrenamiento": {"ejemplos": int(len(xtr)), "imagenes": int(len(xtr_i)), "cajas": int(len(xtr_c)), "peso_cajas": peso_cajas if len(xtr_c) else None, "mejor_epoca": mejor[3],
                          "lr": float(os.environ.get("LR", "0.15")), "umbral_base_cuantil": base_q, "clases_calibradas": int(calibradas.sum()),
                          "precision_objetivo": float(os.environ.get("PRECISION_OBJETIVO", "0.8")),
                          "precision_global_A": objetivo_global,
                          "lambda": lam, "peso_debil": float(os.environ.get("PESO_DEBIL", "0.15"))},
        "validacion_B": {
            "imagenes": int(B.sum()), "clases_evaluables": len(comunes),
            "mAP_zero_shot": float(np.mean([ap_b0[j] for j in comunes])),
            "mAP_entrenada": float(np.mean([ap_b[j] for j in comunes])),
            "top1_zero_shot": top1(sb0, yb), "top1_entrenada": top1(sb, yb),
            "multietiqueta_umbrales_A": multi(sb, yb, umbrales),
            "AUROC_macro_zero_shot": float(np.mean(list(auroc_por_clase(sb0, yb).values()))),
            "AUROC_macro_entrenada": float(np.mean(list(auroc_por_clase(sb, yb).values()))),
            "ECE_zero_shot": ece(sb0, yb), "ECE_entrenada": ece(sb, yb),
            "peores_clases_AP": [{"id": ids_c[j], "es": es[j], "AP": round(ap_b[j], 3), "AP_zero_shot": round(ap_b0[j], 3)}
                                 for j in sorted(comunes, key=lambda j: ap_b[j])[:10]],
            "AP_por_clase": {ids_c[j]: round(ap_b[j], 4) for j in comunes},
        },
        "segundos": round(time.time() - t0, 1),
    }
    print(json.dumps(informe, ensure_ascii=False, indent=1), flush=True)
    np.savez_compressed(T6 / (os.environ.get("T6_PREFIJO", "") + "cabeza_vocab.npz"), W=W.detach().numpy().astype(np.float32), b=b.detach().numpy().astype(np.float32),
                        umbrales=umbrales.astype(np.float32), ids=np.array(ids_c), es=np.array(es))
    json.dump(informe, open(T6 / (os.environ.get("T6_PREFIJO", "") + "cabeza_vocab_informe.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    sys.exit(main())
