"""Casi duplicados frente a lo sellado sin exponer lo sellado (F1-K2 y F1-K5).

Separación (regla del propietario, 2026-12-04): los carriles de entrenamiento no acceden a imágenes, etiquetas
detalladas ni resultados por ejemplo de los conjuntos sellados. Por eso:

1. El evaluador calcula las huellas de S1, S2 y S3 en su entorno y las guarda en `fabrica/evaluacion/local/`, fuera
   de git. Nunca se publican: una huella pública dejaría sondear qué se parece a lo sellado.
2. Lo único que se publica es un **compromiso**: el SHA-256 de las huellas ordenadas y su número. Permite comprobar
   después que el control se hizo contra la misma lista sin revelarla.
3. El carril entrega su manifiesto con `dhash` (64 bits en hex) y, si los tiene, sus vectores de producción.
4. El evaluador devuelve **solo** los ids de entrenamiento que hay que excluir, ordenados, y el número de
   coincidencias por capa. Nunca qué elemento sellado coincidió, ni su clase, ni la distancia.

Capas:

- **dHash:** distancia de Hamming ≤ `HAMMING_MAX` (= 6 de 64 bits) entre el dHash 9×8 en gris.
- **Vectores:** coseno ≥ 0,97 con el extractor de producción (`sellado.casi_duplicados`).
- **SHA-256 exacto:** `sellado.fugas`.

Con bits uniformes, la probabilidad por par de quedar a ≤ 6 es Σ_{k≤6} C(64,k)/2^64 ≈ 4,5·10⁻¹². Con 40 000 × 4 000
pares, eso da ≈ 7·10⁻⁴ falsos positivos esperados. Pero las imágenes naturales no dan bits uniformes: fondos lisos y
composiciones parecidas acercan huellas de objetos distintos. La tasa real se mide en F1-K2 sobre el propio
manifiesto y se publica solo como recuento. Excluir de más es lo conservador.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

HAMMING_MAX = 6


def dhash(imagen) -> int:
    """dHash de 64 bits: gris, 9×8 con LANCZOS y comparación de cada píxel con su vecino derecho."""
    from PIL import Image
    g = imagen.convert('L').resize((9, 8), Image.Resampling.LANCZOS)
    a = np.asarray(g, dtype=np.int16)
    bits = (a[:, 1:] > a[:, :-1]).flatten()
    return int(''.join('1' if b else '0' for b in bits), 2)


def a_hex(h: int) -> str:
    return f'{h:016x}'


def compromiso(huellas: list[int]) -> dict:
    """SHA-256 de las huellas ordenadas (hex, una por línea). Lo único publicable sobre ellas."""
    texto = '\n'.join(sorted(a_hex(h) for h in huellas)).encode()
    return {'sha256': hashlib.sha256(texto).hexdigest(), 'n': len(huellas), 'algoritmo': 'dhash-9x8-lanczos-64'}


def _popcount(x: np.ndarray) -> np.ndarray:
    x = x.astype(np.uint64)
    c = np.zeros(x.shape, dtype=np.uint64)
    for k in range(64):
        c += (x >> np.uint64(k)) & np.uint64(1)
    return c


def cercanos_dhash(candidatos: list[int], sellados: list[int], hamming_max: int = HAMMING_MAX, bloque: int = 2048) -> np.ndarray:
    """Máscara booleana sobre candidatos: True si alguno sellado está a distancia ≤ hamming_max."""
    if not candidatos or not sellados:
        return np.zeros(len(candidatos), bool)
    s = np.array(sellados, dtype=np.uint64)
    out = np.zeros(len(candidatos), bool)
    c = np.array(candidatos, dtype=np.uint64)
    for i in range(0, len(c), bloque):
        d = _popcount(c[i:i + bloque, None] ^ s[None, :])
        out[i:i + bloque] = (d <= hamming_max).any(axis=1)
    return out


def exclusiones(manifiesto: list[dict], huellas_selladas: list[int], vectores_candidatos: np.ndarray | None = None,
                ids_vectores: list[str] | None = None, vectores_sellados: np.ndarray | None = None,
                sellados_exactos: list[dict] | None = None) -> dict:
    """Respuesta publicable para un carril: ids a excluir y recuentos por capa. Nada sobre lo sellado."""
    import sellado
    ids = [m['id'] for m in manifiesto]
    if len(set(ids)) != len(ids):
        raise ValueError('ids repetidos en el manifiesto')
    excluir: set[str] = set()
    capas = {}
    exactos = sellado.fugas(manifiesto, sellados_exactos)
    ex_ids = {m['id'] for m in manifiesto if any(e.startswith(f'{m["conjunto"]}:{m["id"]} ') for e in exactos)}
    capas['exacto'] = len(ex_ids); excluir |= ex_ids
    con_h = [m for m in manifiesto if m.get('dhash')]
    sin_h = len(manifiesto) - len(con_h)
    mascara = cercanos_dhash([int(m['dhash'], 16) for m in con_h], huellas_selladas)
    dh = {m['id'] for m, x in zip(con_h, mascara) if x}
    capas['dhash'] = len(dh); excluir |= dh
    if vectores_candidatos is not None and vectores_sellados is not None and len(vectores_sellados):
        if ids_vectores is None or len(ids_vectores) != len(vectores_candidatos):
            raise ValueError('hacen falta los ids de los vectores candidatos')
        pares = sellado.casi_duplicados(vectores_candidatos, vectores_sellados)
        vec = {ids_vectores[i] for i, _, _ in pares}
        capas['vector'] = len(vec); excluir |= vec
    return {'excluir': sorted(excluir), 'n_manifiesto': len(manifiesto), 'sin_dhash': sin_h, 'coincidencias_por_capa': capas,
            'nota': 'Solo ids del carril. No se revela qué elemento sellado coincidió ni a qué distancia.'}


def guardar_privadas(huellas: dict[str, int], ruta: Path) -> dict:
    """Guarda id sellado → dHash en la caché local del evaluador (debe estar bajo un directorio «local/»)."""
    if 'local' not in ruta.resolve().parts:
        raise ValueError('las huellas selladas solo se guardan bajo un directorio local/ (fuera de git)')
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(json.dumps({k: a_hex(v) for k, v in sorted(huellas.items())}), encoding='utf-8')
    return compromiso(list(huellas.values()))
