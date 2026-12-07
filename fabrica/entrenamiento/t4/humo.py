"""Prueba de humo rápida (<15 s) de la receta T4 con vectores sintéticos."""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np

from entrenar_t4 import ajustar_sigmoide, entrenar_cabeza_lineal, evaluar_metricas, puntuar_cabeza

SALIDA = Path(__file__).resolve().parents[1] / "salida" / "t4" / "humo" / "humo.json"


def principal() -> None:
    rng = np.random.default_rng(42)
    C, D = 8, 32
    voc = [f"c{i}" for i in range(C)]
    centros = rng.normal(size=(C, D))
    centros /= np.linalg.norm(centros, axis=1, keepdims=True)
    X_pos = np.concatenate([centros[i] + 0.15 * rng.normal(size=(16, D)) for i in range(C)], axis=0)
    y_pos = np.repeat(np.arange(C), 16)
    X_neg = rng.normal(size=(32, D))
    y_neg = np.full(32, -1)
    X = np.concatenate([X_pos, X_neg], axis=0).astype(np.float32)
    y = np.concatenate([y_pos, y_neg])
    W, b = entrenar_cabeza_lineal(
        X, y, voc,
        l2_reg=1e-3, oe_weight=1.0, anchor_t3=0.0, class_power=0.5, ce_weight=0.35,
        t3_init=([], np.zeros((0, D)), np.zeros(0)),
    )
    top1, s1, mar = puntuar_cabeza(X, W, b)
    a, cb = ajustar_sigmoide(s1, (y >= 0) & (top1 == y))
    met = evaluar_metricas(s1, mar, top1, y, 0.5, a, cb)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    res = {
        "clases": C,
        "perdida_finita": 1.0 if np.isfinite(W).all() and np.isfinite(b).all() else 0.0,
        "paridad_exacta": 1.0 if met["exactitud_top1_voc"] >= 0.95 else 0.0,
        "metricas": met,
    }
    SALIDA.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    principal()
