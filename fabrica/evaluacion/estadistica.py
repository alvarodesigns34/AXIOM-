"""Estadística del evaluador independiente de AXIOM 3.0 (carril claude).

Todas las comparaciones son EMPAREJADAS: candidato y referencia se evalúan con las mismas semillas, los mismos
ejemplos enseñados y los mismos elementos de prueba. Los fotogramas de un mismo objeto en una misma sesión no son
independientes, así que el bootstrap remuestrea GRUPOS (objeto × sesión), no fotogramas sueltos; si no, los
intervalos saldrían más estrechos de lo que justifica la evidencia.
"""
from __future__ import annotations

import math

import numpy as np


def equilibrada(aciertos_conocidos: np.ndarray, rechazos_desconocidos: np.ndarray) -> float:
    """Media entre la tasa de aciertos en lo conocido y la de rechazos de lo desconocido.

    Ambas matrices son (semillas, elementos) de 0/1; se promedia por semilla y luego entre semillas.
    """
    return float(np.mean((aciertos_conocidos.mean(1) + rechazos_desconocidos.mean(1)) / 2))


def _indices_por_grupo(grupos: np.ndarray) -> list[np.ndarray]:
    return [np.where(grupos == g)[0] for g in np.unique(grupos)]


def bootstrap_emparejado(cand_k: np.ndarray, ref_k: np.ndarray, cand_u: np.ndarray, ref_u: np.ndarray,
                         grupos_k: np.ndarray, grupos_u: np.ndarray, remuestreos: int = 10000,
                         semilla: int = 12345, nivel: float = 0.95) -> dict:
    """Diferencia de exactitud equilibrada (candidato − referencia) con IC por bootstrap de grupos.

    cand_k/ref_k: (semillas, conocidos) aciertos; cand_u/ref_u: (semillas, desconocidos) rechazos.
    Conocidos y desconocidos se remuestrean por separado (estratificado) y con el mismo remuestreo para ambos
    modelos y todas las semillas, de modo que la comparación sigue emparejada.
    """
    for a, b in ((cand_k, ref_k), (cand_u, ref_u)):
        if a.shape != b.shape:
            raise ValueError('Candidato y referencia deben evaluarse sobre los mismos elementos y semillas.')
    dk = (cand_k - ref_k).mean(0)  # diferencia por elemento, promediada entre semillas
    du = (cand_u - ref_u).mean(0)
    gk, gu = _indices_por_grupo(grupos_k), _indices_por_grupo(grupos_u)
    # Sumas y tamaños por grupo: remuestrear grupos equivale a sumar sus totales con pesos multinomiales.
    sk = np.array([dk[i].sum() for i in gk]); nk = np.array([len(i) for i in gk])
    su = np.array([du[i].sum() for i in gu]); nu = np.array([len(i) for i in gu])
    rng = np.random.default_rng(semilla)
    wk = rng.multinomial(len(gk), np.full(len(gk), 1 / len(gk)), size=remuestreos)
    wu = rng.multinomial(len(gu), np.full(len(gu), 1 / len(gu)), size=remuestreos)
    dist = ((wk @ sk) / (wk @ nk) + (wu @ su) / (wu @ nu)) / 2
    estimacion = float((dk.mean() + du.mean()) / 2)
    a = (1 - nivel) / 2
    lo, hi = np.quantile(dist, [a, 1 - a])
    return {'delta': estimacion, 'ic95': [float(lo), float(hi)], 'remuestreos': remuestreos,
            'grupos': [len(gk), len(gu)], 'prob_mejora': float((dist > 0).mean())}


def bootstrap_tasa(cand: np.ndarray, ref: np.ndarray, grupos: np.ndarray, remuestreos: int = 10000,
                   semilla: int = 12345) -> dict:
    """Diferencia de una tasa (p. ej. rechazo de desconocidos) con el mismo bootstrap de grupos."""
    d = (cand - ref).mean(0)
    g = _indices_por_grupo(grupos)
    s = np.array([d[i].sum() for i in g]); n = np.array([len(i) for i in g])
    w = np.random.default_rng(semilla).multinomial(len(g), np.full(len(g), 1 / len(g)), size=remuestreos)
    dist = (w @ s) / (w @ n)
    lo, hi = np.quantile(dist, [0.025, 0.975])
    return {'delta': float(d.mean()), 'ic95': [float(lo), float(hi)]}


def wilson(aciertos: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Intervalo de Wilson para una proporción (precisión de etiquetas automáticas, etc.)."""
    if n == 0:
        return (0.0, 1.0)
    p = aciertos / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    radio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centro - radio), min(1.0, centro + radio))


def ece(confianza: np.ndarray, acierto: np.ndarray, contenedores: int = 15) -> float:
    """Error de calibración esperado. Solo tiene sentido si la confianza es una probabilidad."""
    confianza, acierto = np.asarray(confianza, float), np.asarray(acierto, float)
    if confianza.size == 0:
        return float('nan')
    bordes = np.linspace(0, 1, contenedores + 1)
    total = 0.0
    for i in range(contenedores):
        m = (confianza > bordes[i]) & (confianza <= bordes[i + 1]) if i else (confianza >= 0) & (confianza <= bordes[1])
        if m.any():
            total += m.mean() * abs(acierto[m].mean() - confianza[m].mean())
    return float(total)


def auroc(pos: np.ndarray, neg: np.ndarray) -> float:
    """AUROC por rangos con empates promediados."""
    pos, neg = np.asarray(pos, float), np.asarray(neg, float)
    todos = np.concatenate([pos, neg])
    orden = todos.argsort(kind='mergesort')
    rangos = np.empty(len(todos))
    i = 0
    s = todos[orden]
    while i < len(s):
        j = i
        while j + 1 < len(s) and s[j + 1] == s[i]:
            j += 1
        rangos[orden[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((rangos[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))
