"""Entrenamiento y evaluación reproducible de la cabeza T4 (90 clases) sobre dinov2s-t3-q8.onnx.

Principios:
- Usa exclusivamente el registro certificado T2-X (Open Images V7 train/validation, K3 excluido).
- Nunca accede a conjuntos sellados (`sellado/`, `local/`, CORe50 3/7/10/11 ni Open Images test).
- `desarrollo` solo se vectoriza y evalúa una única vez tras congelar el candidato final.
- Reutiliza `public/models/dinov2s-t3-q8.onnx` (espacio `t3-dinov2s-q8-media-v1`), 0 MB extra de extractor.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import os
import random
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image
from scipy.optimize import minimize

RAIZ = Path(__file__).resolve().parents[3]
FABRICA = RAIZ / "fabrica"
ENTRENAMIENTO = FABRICA / "entrenamiento"
LOCAL_T4 = ENTRENAMIENTO / "local" / "t4"
SALIDA_T4 = ENTRENAMIENTO / "t4" / "resultados"
CANDIDATO_T4 = ENTRENAMIENTO / "t4" / "candidato"
REGISTRO_T2X = FABRICA / "evaluacion" / "registro-t2x"
MODELO_ONNX = RAIZ / "public" / "models" / "dinov2s-t3-q8.onnx"
CABEZA_T3 = RAIZ / "public" / "models" / "cabezas" / "t3-cabeza-t1-1.0.0.json"
TAXONOMIA = RAIZ / "coordinacion" / "taxonomia" / "objetos.json"

sys.path.insert(0, str(FABRICA / "evaluacion"))
sys.path.insert(0, str(FABRICA / "comun"))
import huellas  # noqa: E402
from red_segura import Cliente, RedNoAutorizada  # noqa: E402
from reproducir_f1 import S3, caja_px, subconjunto  # noqa: E402
from http.client import IncompleteRead  # noqa: E402
from urllib.error import URLError  # noqa: E402


def comprobar(datos: bytes, esperado: str, nombre: str) -> None:
    if hashlib.sha256(datos).hexdigest() != esperado:
        raise ValueError(f"{nombre}: SHA-256 distinto del registro")


def huella(im: Image.Image) -> str:
    return huellas.a_hex(huellas.dhash(im))


def reintentar(cargar):
    for intento in range(5):
        try:
            return cargar()
        except (URLError, TimeoutError, ConnectionError, IncompleteRead, RedNoAutorizada) as e:
            if "403" in str(e) or intento == 4:
                raise
            time.sleep(2**intento)


MEDIA_IMAGENET = np.array([0.485, 0.456, 0.406], dtype=np.float32)
DESV_IMAGENET = np.array([0.229, 0.224, 0.225], dtype=np.float32)
DESCONOCIDO = "desconocido"
SEMILLA = 42


def l2(x: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(x, axis=-1, keepdims=True)
    return np.where(n > 1e-12, x / n, x)


def preprocesar(im: Image.Image) -> np.ndarray:
    im = im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC)
    arr = np.asarray(im, dtype=np.float32) / 255.0
    arr = (arr - MEDIA_IMAGENET) / DESV_IMAGENET
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def cargar_filas_certificadas(particiones: set[str]) -> tuple[list[dict], list[str]]:
    excluir = set(json.loads((REGISTRO_T2X / "exclusiones-k3.json").read_text(encoding="utf-8"))["ids"])
    entrega = json.loads((REGISTRO_T2X / "entrega.json").read_text(encoding="utf-8"))
    # Todas las clases con >= 20 ejemplos de entrenamiento certificados en T2-X (90 clases cotidianas).
    voc = sorted(
        k for k, v in entrega["por_clase"].items()
        if k != DESCONOCIDO and v.get("entrenamiento", 0) >= 20
    )
    filas = []
    for ruta in sorted(REGISTRO_T2X.glob("manifiesto-*.jsonl.gz")):
        with gzip.open(ruta, "rt", encoding="utf-8") as f:
            for linea in f:
                if not linea.strip():
                    continue
                fila = json.loads(linea)
                if fila["id"] in excluir:
                    continue
                if fila["conjunto"] != "openimages-v7":
                    continue
                if fila["particion"] not in particiones:
                    continue
                filas.append(fila)
    return filas, voc


def muestrear_estratificado(
    filas: list[dict],
    voc: list[str],
    *,
    max_por_clase: int,
    max_negativos: int,
    semilla: int = SEMILLA,
) -> list[dict]:
    """Selecciona muestra diversa (priorizando imágenes distintas) por clase + negativos OOV/desconocido."""
    rng = random.Random(semilla)
    voc_set = set(voc)
    por_clase: dict[str, list[dict]] = defaultdict(list)
    negativos: list[dict] = []
    for f in filas:
        if f["clase"] in voc_set:
            por_clase[f["clase"]].append(f)
        else:
            negativos.append(f)

    elegidas: list[dict] = []
    for c in voc:
        grupo = sorted(por_clase[c], key=lambda r: r["id"])
        rng.shuffle(grupo)
        # Prioriza imágenes distintas para maximizar diversidad visual.
        vistas_img: set[str] = set()
        primarias, secundarias = [], []
        for r in grupo:
            if r["imagen"] not in vistas_img:
                vistas_img.add(r["imagen"])
                primarias.append(r)
            else:
                secundarias.append(r)
        elegidas.extend((primarias + secundarias)[:max_por_clase])

    negativos.sort(key=lambda r: r["id"])
    rng.shuffle(negativos)
    elegidas.extend(negativos[:max_negativos])
    elegidas.sort(key=lambda r: (r["imagen"], r["id"]))
    return elegidas


_SESION = None
_INP = None
_OUT = None


def _iniciar_ort(modelo_path: str) -> None:
    global _SESION, _INP, _OUT
    opc = ort.SessionOptions()
    opc.intra_op_num_threads = 1
    opc.inter_op_num_threads = 1
    _SESION = ort.InferenceSession(modelo_path, opc, providers=["CPUExecutionProvider"])
    _INP = _SESION.get_inputs()[0].name
    _OUT = _SESION.get_outputs()[0].name


def _vectorizar_bloque(tareas: list[tuple[str, bytes]]) -> list[tuple[str, np.ndarray]]:
    res = []
    for rid, png in tareas:
        with Image.open(BytesIO(png)) as im:
            x = preprocesar(im)
        h = _SESION.run([_OUT], {_INP: x})[0][0]
        res.append((rid, h[1:].mean(axis=0).astype(np.float32)))
    return res


def vectorizar_particion(
    nombre: str,
    filas: list[dict],
    cache_dir: Path,
    *,
    hilos_red: int = 12,
    procesos_ort: int = 2,
) -> tuple[np.ndarray, list[dict]]:
    """Descarga, verifica SHA-256 y vectoriza con checkpoint reanudable cada 400 filas."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    npz_path = cache_dir / f"{nombre}.npz"
    meta_path = cache_dir / f"{nombre}.json"

    hechos: dict[str, np.ndarray] = {}
    if npz_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        arr = np.load(npz_path)["vectores"]
        for rid, vec in zip(meta["ids"], arr):
            hechos[rid] = vec.astype(np.float32)

    pendientes = [f for f in filas if f["id"] not in hechos]
    print(f"[t4:{nombre}] Total={len(filas)}, cacheados={len(filas)-len(pendientes)}, pendientes={len(pendientes)}", flush=True)
    if not pendientes:
        orden = [f for f in filas if f["id"] in hechos]
        return np.stack([hechos[f["id"]] for f in orden], axis=0), orden

    por_imagen: dict[str, list[dict]] = defaultdict(list)
    for f in pendientes:
        por_imagen[f["imagen"]].append(f)

    cliente = Cliente({"open-images-dataset.s3.amazonaws.com"}, 15 * 10**9, 32 * 1024**2)

    def descargar_recortes(item: tuple[str, list[dict]]) -> list[tuple[str, bytes]]:
        img_id, rows = item
        subset = subconjunto(rows[0])
        if subset not in {"train", "validation"}:
            raise ValueError(f"Subconjunto no permitido: {subset}")
        datos = reintentar(lambda: cliente.obtener(f"{S3}/{subset}/{img_id}.jpg"))
        comprobar(datos, rows[0]["sha256_original"], img_id)
        out = []
        with Image.open(BytesIO(datos)) as im:
            if huella(im) != rows[0]["dhash"] and huella(im.convert("RGB")) != rows[0]["dhash"]:
                raise ValueError(f"{img_id}: dHash distinto del registro")
            for r in rows:
                with BytesIO() as buf:
                    im.crop(caja_px(*im.size, r)).convert("RGB").save(buf, format="PNG", icc_profile=None, optimize=False)
                    png = buf.getvalue()
                comprobar(png, r["sha256"], r["id"])
                out.append((r["id"], png))
        return out

    t0 = time.monotonic()
    items = list(por_imagen.items())
    errores = 0
    nuevos = 0
    lote_imgs = 80
    bloques = [items[i : i + lote_imgs] for i in range(0, len(items), lote_imgs)]

    def descargar_lote(bloque: list[tuple[str, list[dict]]]) -> tuple[list[tuple[str, bytes]], int]:
        recortes_png: list[tuple[str, bytes]] = []
        err_lote = 0
        with ThreadPoolExecutor(max_workers=24) as net_pool:
            for fut in [net_pool.submit(descargar_recortes, it) for it in bloque]:
                try:
                    recortes_png.extend(fut.result())
                except Exception as e:
                    err_lote += 1
                    if err_lote <= 3:
                        print(f"[aviso:{nombre}] {type(e).__name__}: {e}", flush=True)
        return recortes_png, err_lote

    with (
        ProcessPoolExecutor(max_workers=procesos_ort, initializer=_iniciar_ort, initargs=(str(MODELO_ONNX),)) as ort_pool,
        ThreadPoolExecutor(max_workers=1) as prefetch_pool,
    ):
        fut_actual = prefetch_pool.submit(descargar_lote, bloques[0]) if bloques else None
        for idx in range(len(bloques)):
            fut_sig = prefetch_pool.submit(descargar_lote, bloques[idx + 1]) if idx + 1 < len(bloques) else None
            recortes_png, err_lote = fut_actual.result()
            errores += err_lote
            fut_actual = fut_sig
            if not recortes_png:
                continue
            mitad = max(1, (len(recortes_png) + procesos_ort - 1) // procesos_ort)
            partes = [recortes_png[i : i + mitad] for i in range(0, len(recortes_png), mitad)]
            for res_parte in ort_pool.map(_vectorizar_bloque, partes):
                for rid, vec in res_parte:
                    hechos[rid] = vec
                    nuevos += 1

            ids_ok = [f["id"] for f in filas if f["id"] in hechos]
            np.savez(npz_path, vectores=np.stack([hechos[i] for i in ids_ok], axis=0))
            meta_path.write_text(json.dumps({"ids": ids_ok}, ensure_ascii=False), encoding="utf-8")
            dt = time.monotonic() - t0
            print(
                f"[t4:{nombre}] {len(ids_ok)}/{len(filas)} (+{nuevos} en {dt:.0f}s, {nuevos/max(1,dt):.2f} img/s, err={errores})",
                flush=True,
            )

    orden = [f for f in filas if f["id"] in hechos]
    return np.stack([hechos[f["id"]] for f in orden], axis=0), orden


def decodificar_f32(b64: str) -> np.ndarray:
    return np.frombuffer(base64.b64decode(b64), dtype="<f4").copy()


def codificar_f32(arr: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(arr, dtype="<f4").tobytes()).decode("ascii")


def cargar_cabeza_t3() -> tuple[list[str], np.ndarray, np.ndarray, float, dict]:
    h = json.loads(CABEZA_T3.read_text(encoding="utf-8"))
    clases = h["clases"]
    w = decodificar_f32(h["pesos"]["datos"]).reshape(len(clases), h["dimension"]).astype(np.float64)
    b = decodificar_f32(h["sesgo"]).astype(np.float64)
    return clases, w, b, float(h["umbral"]), h["calibracion"]


def entrenar_cabeza_lineal(
    X: np.ndarray,
    y: np.ndarray,
    voc: list[str],
    *,
    l2_reg: float,
    oe_weight: float,
    anchor_t3: float,
    class_power: float,
    ce_weight: float,
    t3_init: tuple[list[str], np.ndarray, np.ndarray],
) -> tuple[np.ndarray, np.ndarray]:
    """Entrena W (C, D) y b (C,) con L-BFGS-B exacto: BCE OvR + CE softmax (positivos) + OE (negativos) + anclaje T3."""
    X64 = l2(X.astype(np.float64))
    N, D = X64.shape
    C = len(voc)
    pos_mask = y >= 0
    neg_mask = ~pos_mask
    n_pos = int(pos_mask.sum())
    n_neg = int(neg_mask.sum())

    # Pesos balanceados por clase para que las 49 clases nuevas (20..149 muestras) no pierdan frente a las grandes.
    counts = np.bincount(y[pos_mask], minlength=C).astype(np.float64)
    class_w = np.power(np.maximum(counts, 1.0), -class_power)
    class_w = class_w / class_w.mean()
    sample_w = np.ones(N, dtype=np.float64)
    sample_w[pos_mask] = class_w[y[pos_mask]]
    sample_w[pos_mask] /= sample_w[pos_mask].sum()
    if n_neg > 0:
        sample_w[neg_mask] = oe_weight / n_neg

    # Matriz objetivo OvR: +1 en la clase correcta, 0 en el resto (y todo 0 para negativos).
    Y_ovr = np.zeros((N, C), dtype=np.float64)
    Y_ovr[np.where(pos_mask)[0], y[pos_mask]] = 1.0

    # Peso extra para positivos en BCE OvR (evita colapso por desbalanceo 1 vs C-1)
    pos_boost = np.ones((N, C), dtype=np.float64)
    pos_boost[np.where(pos_mask)[0], y[pos_mask]] = 8.0
    # Margen negativo suave en los logits de negativos (Outlier Exposure): empuja hacia -3.0
    oe_shift = np.zeros((N, C), dtype=np.float64)
    if n_neg > 0:
        oe_shift[neg_mask] = 1.5

    # Inicialización desde prototipos + warm-start T3 en las 41 clases existentes
    W0 = np.zeros((C, D), dtype=np.float64)
    b0 = np.full(C, -2.5, dtype=np.float64)
    for c in range(C):
        m = X64[y == c]
        if len(m) > 0:
            p = m.mean(axis=0)
            W0[c] = p / max(1e-12, np.linalg.norm(p)) * 4.0

    t3_clases, t3_w, t3_b = t3_init
    t3_map = {c: i for i, c in enumerate(t3_clases)}
    anchor_mask = np.zeros(C, dtype=bool)
    W_anchor = np.zeros((C, D), dtype=np.float64)
    b_anchor = np.zeros(C, dtype=np.float64)
    for idx, c in enumerate(voc):
        if c in t3_map:
            j = t3_map[c]
            W0[idx] = t3_w[j]
            b0[idx] = t3_b[j]
            W_anchor[idx] = t3_w[j]
            b_anchor[idx] = t3_b[j]
            anchor_mask[idx] = True

    theta0 = np.concatenate([W0.ravel(), b0])
    X_pos = X64[pos_mask]
    y_pos = y[pos_mask]
    w_pos = sample_w[pos_mask]

    def loss_and_grad(theta: np.ndarray) -> tuple[float, np.ndarray]:
        W = theta[: C * D].reshape(C, D)
        b = theta[C * D :]
        S = X64 @ W.T + b[None, :]
        # 1. OvR BCE con OE shift
        Z = S + oe_shift
        # log(1 + exp(Z)) estable
        softplus = np.where(Z > 0, Z + np.log1p(np.exp(-Z)), np.log1p(np.exp(Z)))
        bce = softplus - Y_ovr * Z
        W_mat = sample_w[:, None] * pos_boost
        loss_bce = float(np.sum(W_mat * bce))
        sig = 1.0 / (1.0 + np.exp(-np.clip(Z, -35.0, 35.0)))
        dS = W_mat * (sig - Y_ovr)

        # 2. Softmax CE sobre los positivos (afina separación entre clases parecidas)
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

        if anchor_t3 > 0:
            diff_w = W[anchor_mask] - W_anchor[anchor_mask]
            diff_b = b[anchor_mask] - b_anchor[anchor_mask]
            loss += 0.5 * anchor_t3 * float(np.sum(diff_w * diff_w) + 0.1 * np.sum(diff_b * diff_b))
            gW[anchor_mask] += anchor_t3 * diff_w
            gb[anchor_mask] += 0.1 * anchor_t3 * diff_b

        return loss, np.concatenate([gW.ravel(), gb])

    res = minimize(loss_and_grad, theta0, method="L-BFGS-B", jac=True, options={"maxiter": 140, "ftol": 1e-7})
    W = res.x[: C * D].reshape(C, D).astype(np.float32)
    b = res.x[C * D :].astype(np.float32)
    return W, b


def puntuar_cabeza(X: np.ndarray, W: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    Xn = l2(X.astype(np.float64))
    S = Xn @ W.astype(np.float64).T + b.astype(np.float64)[None, :]
    top1 = S.argmax(axis=1)
    s1 = S[np.arange(len(S)), top1]
    part = np.partition(S, -2, axis=1)
    s2 = part[:, -2]
    return top1, s1, s1 - s2


def ajustar_sigmoide(s1: np.ndarray, ok: np.ndarray) -> tuple[float, float]:
    y = ok.astype(np.float64)
    def f(p):
        z = np.clip(p[0] + p[1] * s1, -35.0, 35.0)
        sp = np.where(z > 0, z + np.log1p(np.exp(-z)), np.log1p(np.exp(z)))
        loss = np.mean(sp - y * z) + 1e-4 * (p[0] ** 2 + p[1] ** 2)
        sig = 1.0 / (1.0 + np.exp(-z))
        g0 = np.mean(sig - y) + 2e-4 * p[0]
        g1 = np.mean((sig - y) * s1) + 2e-4 * p[1]
        return float(loss), np.array([g0, g1])
    res = minimize(f, np.array([-1.0, 1.0]), method="L-BFGS-B", jac=True, bounds=[(-20, 20), (0.05, 20)])
    return float(res.x[0]), float(res.x[1])


def auroc_binario(scores: np.ndarray, y: np.ndarray) -> float:
    y = y.astype(bool)
    pos = scores[y]
    neg = scores[~y]
    if len(pos) == 0 or len(neg) == 0:
        return 0.0
    orden = np.argsort(scores)
    ranks = np.empty_like(orden, dtype=np.float64)
    ranks[orden] = np.arange(1, len(scores) + 1)
    return float((ranks[y].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def ece_binario(probs: np.ndarray, y: np.ndarray, bins: int = 10) -> float:
    y = y.astype(np.float64)
    ece = 0.0
    for i in range(bins):
        lo, hi = i / bins, (i + 1) / bins
        m = (probs >= lo) & (probs <= hi if i == bins - 1 else probs < hi)
        if m.any():
            ece += (m.mean()) * abs(probs[m].mean() - y[m].mean())
    return float(ece)


def evaluar_metricas(
    s1: np.ndarray,
    margen: np.ndarray,
    top1: np.ndarray,
    y_true: np.ndarray,
    umbral: float,
    a: float,
    b: float,
    *,
    voc_evaluado: set[int] | None = None,
) -> dict:
    en_voc = np.isin(y_true, list(voc_evaluado)) if voc_evaluado is not None else (y_true >= 0)
    es_neg = y_true < 0
    ok_top1 = (y_true >= 0) & (top1 == y_true)
    emit = s1 >= umbral
    n_emit = int(emit.sum())
    n_ok_emit = int((emit & ok_top1).sum())
    precision = n_ok_emit / n_emit if n_emit else 0.0
    cobertura = int((emit & ok_top1 & en_voc).sum()) / max(1, int(en_voc.sum()))
    top1_acc = int((ok_top1 & en_voc).sum()) / max(1, int(en_voc.sum()))
    rechazo_neg = float((~emit[es_neg]).mean()) if es_neg.any() else 1.0
    probs = 1.0 / (1.0 + np.exp(-np.clip(a + b * s1, -40.0, 40.0)))
    # Nivel suave (sugerencia posible): por debajo del umbral estricto, con confianza calibrada >= 0,68 y margen >= 0,8
    suave = (~emit) & (probs >= 0.68) & (margen >= 0.8)
    n_tot_suave = int((emit | suave).sum())
    prec_combinada = int(((emit | suave) & ok_top1).sum()) / max(1, n_tot_suave)
    cob_combinada = int(((emit | suave) & ok_top1 & en_voc).sum()) / max(1, int(en_voc.sum()))
    rechazo_combinado = float((~(emit | suave)[es_neg]).mean()) if es_neg.any() else 1.0
    return {
        "n": int(len(y_true)),
        "n_en_voc": int(en_voc.sum()),
        "n_neg": int(es_neg.sum()),
        "umbral": round(float(umbral), 4),
        "precision": round(precision, 4),
        "cobertura_correcta": round(cobertura, 4),
        "exactitud_top1_voc": round(top1_acc, 4),
        "rechazo_desconocidos": round(rechazo_neg, 4),
        "emitidas": n_emit,
        "auroc": round(auroc_binario(s1, ok_top1), 4),
        "ece": round(ece_binario(probs, ok_top1), 4),
        "nivel_suave_combinado": {
            "precision": round(prec_combinada, 4),
            "cobertura_correcta": round(cob_combinada, 4),
            "rechazo_desconocidos": round(rechazo_combinado, 4),
            "emitidas_extra": int(suave.sum()),
        },
    }


def elegir_umbral(s1: np.ndarray, top1: np.ndarray, y: np.ndarray, *, min_prec: float = 0.92, min_rechazo: float = 0.90) -> float:
    ok = (y >= 0) & (top1 == y)
    es_neg = y < 0
    mejor_u = float(np.quantile(s1, 0.95))
    mejor_cob = -1.0
    for u in np.linspace(float(np.percentile(s1, 5)), float(np.percentile(s1, 99)), 250):
        emit = s1 >= u
        if emit.sum() < 20:
            continue
        prec = float((emit & ok).sum() / emit.sum())
        rech = float((~emit[es_neg]).mean()) if es_neg.any() else 1.0
        if prec >= min_prec and rech >= min_rechazo:
            cob = float((emit & ok).sum() / max(1, int((y >= 0).sum())))
            if cob > mejor_cob:
                mejor_cob = cob
                mejor_u = float(u)
    return mejor_u


def evaluar_baseline_t3(X: np.ndarray, filas: list[dict], voc90: list[str]) -> dict:
    t3_clases, t3_w, t3_b, t3_u, t3_cal = cargar_cabeza_t3()
    t3_map = {c: i for i, c in enumerate(t3_clases)}
    voc90_set = set(voc90)
    top1, s1, margen = puntuar_cabeza(X, t3_w, t3_b)
    # Etiqueta real en índices T3 (-1 si no está en las 41 clases)
    y_t3 = np.array([t3_map.get(f["clase"], -1) for f in filas], dtype=np.int64)
    # Evaluamos cobertura sobre las 90 clases cotidianas (para comparación justa del usuario real)
    en_90 = np.array([f["clase"] in voc90_set for f in filas])
    es_neg = np.array([f["clase"] not in voc90_set for f in filas])
    ok = (y_t3 >= 0) & (top1 == y_t3)
    emit = s1 >= t3_u
    return {
        "clases": len(t3_clases),
        "umbral": t3_u,
        "precision": round(float((emit & ok).sum() / max(1, int(emit.sum()))), 4),
        "cobertura_en_41": round(float((emit & ok & (y_t3 >= 0)).sum() / max(1, int((y_t3 >= 0).sum()))), 4),
        "cobertura_en_90": round(float((emit & ok & en_90).sum() / max(1, int(en_90.sum()))), 4),
        "rechazo_desconocidos_90": round(float((~emit[es_neg]).mean()), 4) if es_neg.any() else 1.0,
        "emitidas": int(emit.sum()),
    }


def exportar_candidato(W: np.ndarray, b: np.ndarray, voc: list[str], umbral: float, a: float, cal_b: float, commit: str) -> tuple[Path, Path]:
    CANDIDATO_T4.mkdir(parents=True, exist_ok=True)
    w_bytes = np.ascontiguousarray(W, dtype="<f4").tobytes()
    sha = hashlib.sha256(w_bytes).hexdigest()
    tax = json.loads(TAXONOMIA.read_text(encoding="utf-8"))
    es_map = {c["id"]: c["es"] for c in tax["clases"]}
    nombres = {c: es_map[c] for c in voc}

    cabeza = {
        "$schema": "../../../coordinacion/contratos/cabeza.schema.json",
        "formato": "axiom3-cabeza-1",
        "id": "t4-cabeza-v2",
        "version": "2.0.0",
        "espacio": "t3-dinov2s-q8-media-v1",
        "extractor": "dinov2s-t3-q8@1.0.0",
        "taxonomia": tax["version"],
        "tipo": "lineal",
        "dimension": int(W.shape[1]),
        "clases": voc,
        "pesos": {
            "codificacion": "base64-float32-le",
            "forma": [int(W.shape[0]), int(W.shape[1])],
            "datos": base64.b64encode(w_bytes).decode("ascii"),
            "sha256": sha,
        },
        "sesgo": codificar_f32(b),
        "umbral": round(float(umbral), 4),
        "calibracion": {"tipo": "sigmoide_top1", "a": float(a), "b": float(cal_b)},
        "procedencia": {
            "ficha": "antigravity-t4-cabeza-v2@2.0.0",
            "receta": "fabrica/entrenamiento/t4/receta.json",
            "commit": commit,
        },
    }
    ruta_cab = CANDIDATO_T4 / "cabeza.json"
    ruta_nom = CANDIDATO_T4 / "clases-es.json"
    ruta_cab.write_text(json.dumps(cabeza, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    ruta_nom.write_text(json.dumps(nombres, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return ruta_cab, ruta_nom


def verificar_paridad_ts(ruta_cab: Path, X_cal: np.ndarray, W: np.ndarray, b: np.ndarray, voc: list[str], umbral: float, a: float, cal_b: float) -> dict:
    """Comprueba paridad bit a bit Python <-> src/perception/prior.ts en 64 muestras reales."""
    muestras = X_cal[:64].astype(np.float32)
    top1, s1, _ = puntuar_cabeza(muestras, W, b)
    probs = 1.0 / (1.0 + np.exp(-np.clip(a + cal_b * s1, -40.0, 40.0)))
    script = """
import {readFileSync} from 'node:fs';
import {loadHead, suggest} from './src/perception/prior.ts';
const head = await loadHead(JSON.parse(readFileSync(process.argv[1], 'utf8')), {espacio: 't3-dinov2s-q8-media-v1', taxonomia: '1.0.0'});
const vecs = JSON.parse(readFileSync(process.argv[2], 'utf8'));
const out = vecs.map(v => suggest(head, Float32Array.from(v)));
console.log(JSON.stringify(out));
"""
    tmp_vecs = LOCAL_T4 / "paridad_64.json"
    tmp_vecs.write_text(json.dumps(muestras.tolist()), encoding="utf-8")
    proc = subprocess.run(
        ["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script, str(ruta_cab), str(tmp_vecs)],
        cwd=str(RAIZ),
        check=True,
        capture_output=True,
        text=True,
    )
    ts_res = json.loads(proc.stdout)
    max_diff = 0.0
    exactas = 0
    for i, r in enumerate(ts_res):
        exp_cls = None if s1[i] < umbral else voc[int(top1[i])]
        diff = max(abs(r["score"] - float(s1[i])), abs(r["confidence"] - float(probs[i])))
        max_diff = max(max_diff, diff)
        if r["classId"] == exp_cls and r["best"] == voc[int(top1[i])] and diff < 1e-5:
            exactas += 1
    return {"muestras": len(ts_res), "exactas": exactas, "delta_max": float(max_diff)}


def principal() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--modo", choices=["entrenar", "evaluar-final", "todo"], default="todo")
    p.add_argument("--max-train", type=int, default=36)
    p.add_argument("--max-eval", type=int, default=10)
    a = p.parse_args()

    SALIDA_T4.mkdir(parents=True, exist_ok=True)
    LOCAL_T4.mkdir(parents=True, exist_ok=True)

    filas_base, voc = cargar_filas_certificadas({"entrenamiento", "calibracion", "piloto_maestros"})
    voc_map = {c: i for i, c in enumerate(voc)}
    print(f"[t4] Vocabulario ampliado: {len(voc)} clases cotidianas (vs 41 en T3)", flush=True)

    if a.modo in {"entrenar", "todo"}:
        f_tr = muestrear_estratificado([f for f in filas_base if f["particion"] == "entrenamiento"], voc, max_por_clase=a.max_train, max_negativos=max(450, a.max_train * 18), semilla=SEMILLA)
        f_ca = muestrear_estratificado([f for f in filas_base if f["particion"] == "calibracion"], voc, max_por_clase=a.max_eval, max_negativos=max(180, a.max_eval * 22), semilla=SEMILLA + 1)
        f_bu = muestrear_estratificado([f for f in filas_base if f["particion"] == "piloto_maestros"], voc, max_por_clase=a.max_eval, max_negativos=max(180, a.max_eval * 22), semilla=SEMILLA + 2)

        X_tr, f_tr = vectorizar_particion("entrenamiento", f_tr, LOCAL_T4)
        X_ca, f_ca = vectorizar_particion("calibracion", f_ca, LOCAL_T4)
        X_bu, f_bu = vectorizar_particion("busqueda", f_bu, LOCAL_T4)

        y_tr = np.array([voc_map.get(f["clase"], -1) for f in f_tr], dtype=np.int64)
        y_ca = np.array([voc_map.get(f["clase"], -1) for f in f_ca], dtype=np.int64)
        y_bu = np.array([voc_map.get(f["clase"], -1) for f in f_bu], dtype=np.int64)

        t3_init = cargar_cabeza_t3()[:3]
        base_t3_bu = evaluar_baseline_t3(X_bu, f_bu, voc)
        print(f"[t4] Baseline T3 (41 clases) en busqueda (90 clases): {json.dumps(base_t3_bu)}", flush=True)

        rejilla = [
            {"l2_reg": 3e-4, "oe_weight": 0.8, "anchor_t3": 0.0, "class_power": 0.5, "ce_weight": 0.35},
            {"l2_reg": 5e-4, "oe_weight": 1.0, "anchor_t3": 0.005, "class_power": 0.5, "ce_weight": 0.35},
            {"l2_reg": 1e-3, "oe_weight": 1.2, "anchor_t3": 0.01, "class_power": 0.5, "ce_weight": 0.35},
            {"l2_reg": 3e-4, "oe_weight": 1.0, "anchor_t3": 0.005, "class_power": 0.7, "ce_weight": 0.5},
            {"l2_reg": 8e-4, "oe_weight": 1.5, "anchor_t3": 0.002, "class_power": 0.5, "ce_weight": 0.4},
            {"l2_reg": 5e-4, "oe_weight": 1.2, "anchor_t3": 0.0, "class_power": 0.6, "ce_weight": 0.5},
            {"l2_reg": 2e-4, "oe_weight": 1.0, "anchor_t3": 0.005, "class_power": 0.7, "ce_weight": 0.7},
            {"l2_reg": 1.5e-4, "oe_weight": 1.0, "anchor_t3": 0.01, "class_power": 0.7, "ce_weight": 0.8},
            {"l2_reg": 2.5e-4, "oe_weight": 0.9, "anchor_t3": 0.008, "class_power": 0.8, "ce_weight": 0.7},
            {"l2_reg": 3e-4, "oe_weight": 1.0, "anchor_t3": 0.01, "class_power": 0.7, "ce_weight": 1.0},
        ]

        mejor = None
        historial = []
        for idx, cfg in enumerate(rejilla):
            t0 = time.monotonic()
            W, b = entrenar_cabeza_lineal(X_tr, y_tr, voc, t3_init=t3_init, **cfg)
            top1_ca, s1_ca, mar_ca = puntuar_cabeza(X_ca, W, b)
            ok_ca = (y_ca >= 0) & (top1_ca == y_ca)
            cal_a, cal_b = ajustar_sigmoide(s1_ca, ok_ca)
            umbral = elegir_umbral(s1_ca, top1_ca, y_ca, min_prec=0.92, min_rechazo=0.90)
            top1_bu, s1_bu, mar_bu = puntuar_cabeza(X_bu, W, b)
            met_bu = evaluar_metricas(s1_bu, mar_bu, top1_bu, y_bu, umbral, cal_a, cal_b)
            met_ca = evaluar_metricas(s1_ca, mar_ca, top1_ca, y_ca, umbral, cal_a, cal_b)
            entrada = {"id": f"t4-g{idx:02d}", "cfg": cfg, "cal_a": cal_a, "cal_b": cal_b, "umbral": umbral, "calibracion": met_ca, "busqueda": met_bu, "seg": round(time.monotonic() - t0, 1)}
            historial.append(entrada)
            print(
                f"[t4-g{idx:02d}] busq prec={met_bu['precision']:.4f} cob={met_bu['cobertura_correcta']:.4f} "
                f"top1={met_bu['exactitud_top1_voc']:.4f} unk={met_bu['rechazo_desconocidos']:.4f} auroc={met_bu['auroc']:.4f} "
                f"suave_cob={met_bu['nivel_suave_combinado']['cobertura_correcta']:.4f} ({entrada['seg']}s)",
                flush=True,
            )
            # Criterio de selección: precisión >= 0.90 y rechazo >= 0.88 maximizando cobertura + AUROC
            score = met_bu["cobertura_correcta"] + 0.25 * met_bu["auroc"] if (met_bu["precision"] >= 0.90 and met_bu["rechazo_desconocidos"] >= 0.88) else met_bu["precision"] * met_bu["cobertura_correcta"] * 0.5
            if mejor is None or score > mejor[0]:
                mejor = (score, entrada, W, b)

        _, ganador, W_best, b_best = mejor
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(RAIZ), text=True).strip()
        ruta_cab, ruta_nom = exportar_candidato(W_best, b_best, voc, ganador["umbral"], ganador["cal_a"], ganador["cal_b"], commit)
        paridad = verificar_paridad_ts(ruta_cab, X_ca, W_best, b_best, voc, ganador["umbral"], ganador["cal_a"], ganador["cal_b"])
        print(f"[t4] Paridad Python <-> TypeScript: {json.dumps(paridad)}", flush=True)
        resumen = {
            "fecha": time.strftime("%Y-%m-%d"),
            "vocabulario_clases": len(voc),
            "baseline_t3_en_busqueda": base_t3_bu,
            "ganador": ganador,
            "paridad_ts": paridad,
            "busqueda": historial,
        }
        (SALIDA_T4 / "busqueda-t4.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if a.modo in {"evaluar-final", "todo"}:
        # Evaluación FINAL ÚNICA en partición `desarrollo` (nunca vista en búsqueda ni calibración).
        cab = json.loads((CANDIDATO_T4 / "cabeza.json").read_text(encoding="utf-8"))
        W_best = decodificar_f32(cab["pesos"]["datos"]).reshape(len(cab["clases"]), cab["dimension"])
        b_best = decodificar_f32(cab["sesgo"])
        voc_cab = cab["clases"]
        voc_cab_map = {c: i for i, c in enumerate(voc_cab)}
        filas_dev, _ = cargar_filas_certificadas({"desarrollo"})
        f_dev = muestrear_estratificado(filas_dev, voc_cab, max_por_clase=a.max_eval, max_negativos=250, semilla=SEMILLA + 99)
        X_dev, f_dev = vectorizar_particion("desarrollo_final", f_dev, LOCAL_T4)
        y_dev = np.array([voc_cab_map.get(f["clase"], -1) for f in f_dev], dtype=np.int64)
        top1_d, s1_d, mar_d = puntuar_cabeza(X_dev, W_best, b_best)
        met_t4_dev = evaluar_metricas(s1_d, mar_d, top1_d, y_dev, float(cab["umbral"]), float(cab["calibracion"]["a"]), float(cab["calibracion"]["b"]))
        # También medir T4 específicamente sobre las 41 clases originales de T3 para comparación directa
        t3_clases = set(cargar_cabeza_t3()[0])
        ids_41 = {voc_cab_map[c] for c in t3_clases if c in voc_cab_map}
        met_t4_41 = evaluar_metricas(s1_d, mar_d, top1_d, y_dev, float(cab["umbral"]), float(cab["calibracion"]["a"]), float(cab["calibracion"]["b"]), voc_evaluado=ids_41)
        base_t3_dev = evaluar_baseline_t3(X_dev, f_dev, voc_cab)
        final = {
            "sellado": False,
            "particion": "desarrollo (evaluación final única estratificada 90 clases)",
            "extractor_onnx_sha256": hashlib.sha256(MODELO_ONNX.read_bytes()).hexdigest(),
            "cabeza_json_sha256": hashlib.sha256((CANDIDATO_T4 / "cabeza.json").read_bytes()).hexdigest(),
            "baseline_t3_41_clases": base_t3_dev,
            "t4_90_clases": met_t4_dev,
            "t4_sobre_41_clases_t3": met_t4_41,
        }
        (SALIDA_T4 / "desarrollo-final.json").write_text(json.dumps(final, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[t4] DESARROLLO FINAL ÚNICO:\n{json.dumps(final, ensure_ascii=False, indent=2)}", flush=True)


if __name__ == "__main__":
    principal()
