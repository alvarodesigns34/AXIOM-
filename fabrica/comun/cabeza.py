"""Implementación de referencia de la cabeza T1 (contrato coordinacion/contratos/cabeza.schema.json).

La app aplica la misma semántica en src/perception/prior.ts; test/fixtures/cabeza-paridad.json comprueba que
ambas coinciden. Los carriles usan construir() para empaquetar sus cabezas y aplicar() para medirlas.
"""
from __future__ import annotations

import base64
import hashlib
import math

import numpy as np

FORMATO = 'axiom3-cabeza-1'


def codificar(m) -> str:
    return base64.b64encode(np.ascontiguousarray(m, dtype='<f4').tobytes()).decode('ascii')


def decodificar(texto: str) -> np.ndarray:
    datos = base64.b64decode(texto)
    if len(datos) % 4:
        raise ValueError('Vector dañado')
    return np.frombuffer(datos, dtype='<f4').astype(np.float32)


def construir(*, id: str, version: str, clases: list[str], pesos, umbral, a: float, b: float, procedencia: dict,
              espacio='dinov2s-q8-cls-v1', extractor='dinov2s-q8@1.0.0', taxonomia='1.0.0', tipo='prototipos',
              sesgo=None, centrado=None) -> dict:
    """Empaqueta una cabeza con el contrato. pesos: (clases, dimension)."""
    w = np.ascontiguousarray(pesos, dtype='<f4')
    if w.ndim != 2 or w.shape[0] != len(clases):
        raise ValueError('pesos debe tener una fila por clase')
    if len(set(clases)) != len(clases):
        raise ValueError('clases repetidas')
    if not np.isfinite(w).all():
        raise ValueError('pesos no finitos')
    cabeza = {
        'formato': FORMATO, 'id': id, 'version': version, 'espacio': espacio, 'extractor': extractor,
        'taxonomia': taxonomia, 'tipo': tipo, 'dimension': int(w.shape[1]), 'clases': list(clases),
        'pesos': {'codificacion': 'base64-float32-le', 'forma': [int(w.shape[0]), int(w.shape[1])],
                  'datos': codificar(w), 'sha256': hashlib.sha256(w.tobytes()).hexdigest()},
        'umbral': None if umbral is None else float(umbral),
        'calibracion': {'tipo': 'sigmoide_top1', 'a': float(a), 'b': float(b)},
        'procedencia': procedencia,
    }
    if tipo == 'lineal':
        if sesgo is None:
            raise ValueError('una cabeza lineal necesita sesgo')
        cabeza['sesgo'] = codificar(sesgo)
    if centrado is not None:
        cabeza['centrado'] = codificar(centrado)
    return cabeza


def cargar(cabeza: dict) -> dict:
    """Decodifica y comprueba la integridad. Devuelve matrices listas para aplicar()."""
    if cabeza.get('formato') != FORMATO:
        raise ValueError('formato de cabeza desconocido')
    w = decodificar(cabeza['pesos']['datos'])
    if hashlib.sha256(w.astype('<f4').tobytes()).hexdigest() != cabeza['pesos']['sha256']:
        raise ValueError('sha256 de los pesos no coincide')
    c, d = cabeza['pesos']['forma']
    if w.size != c * d or c != len(cabeza['clases']) or d != cabeza['dimension']:
        raise ValueError('forma de los pesos incoherente')
    sesgo = decodificar(cabeza['sesgo']) if cabeza['tipo'] == 'lineal' else np.zeros(c, np.float32)
    if sesgo.size != c:
        raise ValueError('sesgo incoherente')
    centrado = decodificar(cabeza['centrado']) if 'centrado' in cabeza else None
    if centrado is not None and centrado.size != d:
        raise ValueError('centrado incoherente')
    return {'w': w.reshape(c, d), 'sesgo': sesgo, 'centrado': centrado, 'clases': cabeza['clases'],
            'umbral': cabeza['umbral'], 'a': cabeza['calibracion']['a'], 'b': cabeza['calibracion']['b']}


def _l2(v: np.ndarray) -> np.ndarray:
    n = float(np.sqrt(np.dot(v, v)))
    return v / n if n > 0 else v


def aplicar(cargada: dict, cls) -> dict:
    """Sugerencia para un CLS: {'clase'|None, 'puntuacion', 'confianza', 'puntuaciones'}."""
    x = _l2(np.asarray(cls, dtype=np.float64))
    if cargada['centrado'] is not None:
        x = _l2(x - cargada['centrado'].astype(np.float64))
    s = cargada['w'].astype(np.float64) @ x + cargada['sesgo'].astype(np.float64)
    i = int(np.argmax(s))  # primera clase con la puntuación máxima
    mejor = float(s[i])
    confianza = 1 / (1 + math.exp(-max(-40.0, min(40.0, cargada['a'] + cargada['b'] * mejor))))
    abstiene = cargada['umbral'] is None or mejor < cargada['umbral']
    return {'clase': None if abstiene else cargada['clases'][i], 'mejor': cargada['clases'][i],
            'puntuacion': mejor, 'confianza': confianza, 'puntuaciones': s.tolist()}
