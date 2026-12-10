"""Compara dos cabezas de vocabulario T6 sobre la MISMA mitad B de validación, con bootstrap pareado por imagen.

Uso: T6_CONJUNTO=conjunto_v2.json T6_VECTORES=vectores_v2 python3 -I comparar_cabezas.py cabeza_a.npz cabeza_b.npz salida.json

- Mitad B: la misma huella SHA-256 del id que usa entrenar_vocab.py (la mitad A eligió épocas y umbrales de ambas
  cabezas; B no la ha visto ninguna). Nunca se toca `test` ni los conjuntos sellados.
- mAP sobre las clases evaluables (≥ 5 positivas y ≥ 5 negativas verificadas) comunes; top-1 y multietiqueta con los
  umbrales guardados en cada cabeza. Intervalo del 95 % de la diferencia (B − A) por bootstrap pareado de imágenes.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from entrenar_vocab import T6, ap_por_clase, cargar_vectores, matriz_objetivo  # noqa: E402


def cargar_cabeza(ruta):
    d = np.load(T6 / ruta, allow_pickle=True)
    return d["W"].astype(np.float32), d["b"].astype(np.float32), d["umbrales"].astype(np.float32), list(d["ids"])


def metricas(s, y, u, clases):
    aps = ap_por_clase(s, y)
    m = float(np.mean([aps[j] for j in clases if j in aps])) if clases else float("nan")
    v = y[np.arange(len(y)), s.argmax(1)]
    top1 = float((v == 1).sum() / max(1, (v != 0).sum()))
    pred = s >= u[None, :]
    pv = y[pred]
    multi_p = float((pv == 1).sum() / max(1, (pv != 0).sum()))
    cobertura = float((pred & (y == 1)).sum() / max(1, (y == 1).sum()))
    return {"mAP": m, "top1": top1, "multi_precision": multi_p, "multi_cobertura": cobertura,
            "etiquetas_por_imagen": float(pred.sum() / len(s))}


def main():
    ra, rb, salida = sys.argv[1:4]
    conjunto = json.load(open(T6 / os.environ.get("T6_CONJUNTO", "conjunto.json")))["particiones"]
    imva = conjunto["validation"]["imagenes"]
    x, ids, et = cargar_vectores("validation-imagen-*.npz")
    keep = np.array([i.split("#")[0] in imva for i in ids], dtype=bool)
    x, ids, et = x[keep], [i for i, k in zip(ids, keep) if k], [e for e, k in zip(et, keep) if k]
    Wa, ba, ua, ida = cargar_cabeza(ra)
    Wb, bb, ub, idb = cargar_cabeza(rb)
    if ida != idb:
        raise SystemExit("las cabezas no tienen el mismo vocabulario")
    col = {k: i for i, k in enumerate(ida)}
    y = matriz_objetivo(ids, et, imva, col)
    B = np.array([int(hashlib.sha256(i.encode()).hexdigest(), 16) % 2 == 1 for i in ids])
    x, y = x[B], y[B]
    sa, sb = x @ Wa.T + ba, x @ Wb.T + bb
    clases = sorted(set(ap_por_clase(sa, y)) & set(ap_por_clase(sb, y)))
    base_a, base_b = metricas(sa, y, ua, clases), metricas(sb, y, ub, clases)
    rng = np.random.default_rng(20261210)
    n, R = len(y), int(os.environ.get("REPETICIONES", "500"))
    difs = {k: [] for k in base_a}
    for _ in range(R):
        idx = rng.integers(0, n, n)
        ma, mb = metricas(sa[idx], y[idx], ua, clases), metricas(sb[idx], y[idx], ub, clases)
        for k in difs:
            difs[k].append(mb[k] - ma[k])
    res = {"imagenes_B": int(n), "clases_evaluables_comunes": len(clases), "repeticiones": R,
           "cabeza_a": {"archivo": ra, **base_a}, "cabeza_b": {"archivo": rb, **base_b},
           "diferencia_b_menos_a": {k: {"valor": base_b[k] - base_a[k],
                                        "ic95": [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]}
                                    for k, v in difs.items()}}
    json.dump(res, open(salida, "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
