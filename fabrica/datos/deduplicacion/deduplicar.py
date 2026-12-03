"""Deduplicación en tres capas frente a conjuntos sellados (carril antigravity, A6).

Capas:
1. Exacta: ID, prefijo y SHA-256 contra fabrica/evaluacion/sellado/*.jsonl.
2. Perceptual: dHash de 64 bits (distancia de Hamming <= 6).
3. Vectorial: similitud coseno >= 0,97 en el mismo espacio vectorial, calculada por bloques.
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import sellado  # noqa: E402

UMBRAL_COSENO = 0.97
UMBRAL_HAMMING = 6


def dhash64(imagen: Image.Image | Path | str) -> int:
    """Calcula un hash perceptual dHash de 64 bits (gradiente horizontal sobre 9×8 en grises)."""
    im = imagen if isinstance(imagen, Image.Image) else Image.open(imagen)
    gris = im.convert("L").resize((9, 8), Image.Resampling.BILINEAR)
    arr = np.asarray(gris, dtype=np.int16)
    dif = arr[:, 1:] > arr[:, :-1]
    bits = 0
    for valor in dif.ravel():
        bits = (bits << 1) | int(bool(valor))
    return bits


def dhash64_hex(imagen: Image.Image | Path | str) -> str:
    """Representación hexadecimal fija de 16 caracteres del dHash de 64 bits."""
    return f"{dhash64(imagen):016x}"


def distancia_hamming(a: int, b: int) -> int:
    """Número de bits distintos entre dos hashes perceptuales de 64 bits."""
    return int((a ^ b).bit_count())


def filtrar_exactos(
    candidatos: list[dict],
    entradas_selladas: list[dict] | None = None,
) -> tuple[list[dict], list[dict], Counter]:
    """Capa 1: elimina coincidencias exactas con sellados (id, prefijo, sha256) y duplicados internos."""
    selladas = sellado.entradas() if entradas_selladas is None else entradas_selladas
    ids_sellados = {(s["conjunto"], s["id"]) for s in selladas if "id" in s}
    prefijos = [(s["conjunto"], s["prefijo"]) for s in selladas if "prefijo" in s]
    hashes_sellados = {s["sha256"] for s in selladas if s.get("sha256")}

    aceptados: list[dict] = []
    descartados: list[dict] = []
    conteo: Counter = Counter()
    vistos_id: set[tuple[str, str]] = set()
    vistos_sha: set[str] = set()

    for fila in candidatos:
        conj = fila["conjunto"]
        ident = fila["id"]
        sha = fila.get("sha256")
        motivo: str | None = None
        if (conj, ident) in ids_sellados:
            motivo = "sellado_id"
        elif any(conj == pc and ident.startswith(pref) for pc, pref in prefijos):
            motivo = "sellado_prefijo"
        elif sha and sha in hashes_sellados:
            motivo = "sellado_sha256"
        elif (conj, ident) in vistos_id:
            motivo = "duplicado_interno_id"
        elif sha and sha in vistos_sha:
            motivo = "duplicado_interno_sha256"

        if motivo:
            descartados.append({"id": ident, "conjunto": conj, "motivo": motivo})
            conteo[motivo] += 1
        else:
            aceptados.append(fila)
            vistos_id.add((conj, ident))
            if sha:
                vistos_sha.add(sha)
    return aceptados, descartados, conteo


def filtrar_phash(
    candidatos: list[dict],
    hashes_sellados: list[tuple[str, int]],
    *,
    umbral_hamming: int = UMBRAL_HAMMING,
    deduplicar_internos: bool = True,
) -> tuple[list[dict], list[dict], Counter]:
    """Capa 2: descarta candidatos cuyo dHash64 diste <= umbral_hamming de un sellado (o duplicado interno).

    Cada candidato debe traer ``dhash`` (entero de 64 bits).
    """
    aceptados: list[dict] = []
    descartados: list[dict] = []
    conteo: Counter = Counter()
    vistos: list[tuple[str, int]] = []

    for fila in candidatos:
        h = int(fila["dhash"])
        ident = fila["id"]
        motivo: str | None = None
        detalle: dict = {}

        for id_sel, h_sel in hashes_sellados:
            d = distancia_hamming(h, h_sel)
            if d <= umbral_hamming:
                motivo = "casi_duplicado_phash_sellado"
                detalle = {"referencia": id_sel, "hamming": d}
                break

        if motivo is None and deduplicar_internos:
            for id_prev, h_prev in vistos:
                d = distancia_hamming(h, h_prev)
                if d <= umbral_hamming:
                    motivo = "casi_duplicado_phash_interno"
                    detalle = {"referencia": id_prev, "hamming": d}
                    break

        if motivo:
            descartados.append({"id": ident, "motivo": motivo, **detalle})
            conteo[motivo] += 1
        else:
            aceptados.append(fila)
            vistos.append((ident, h))
    return aceptados, descartados, conteo


def _normalizar_l2(matriz: np.ndarray) -> np.ndarray:
    m = np.asarray(matriz, dtype=np.float32)
    if m.ndim != 2:
        raise ValueError(f"Se esperaba una matriz 2D N×D, recibido {m.shape}")
    normas = np.linalg.norm(m, axis=1, keepdims=True)
    if not np.isfinite(normas).all() or (normas < 1e-8).any():
        raise ValueError("Todos los vectores deben ser finitos y de norma no nula")
    return m / normas


def filtrar_vectores(
    ids_candidatos: list[str],
    vectores_candidatos: np.ndarray,
    ids_sellados: list[str],
    vectores_sellados: np.ndarray,
    *,
    espacio_candidatos: str,
    espacio_sellados: str,
    umbral_coseno: float = UMBRAL_COSENO,
    bloque: int = 4096,
) -> tuple[list[int], list[dict], Counter]:
    """Capa 3: descarta índices candidatos con similitud coseno >= umbral_coseno frente a sellados.

    Exige el mismo espacio vectorial (§3.2 de la especificación).
    Devuelve (indices_aceptados, descartados, conteo).
    """
    if espacio_candidatos != espacio_sellados:
        raise ValueError(
            f"No se pueden comparar espacios vectoriales distintos: {espacio_candidatos!r} vs {espacio_sellados!r}"
        )
    if len(ids_candidatos) != len(vectores_candidatos) or len(ids_sellados) != len(vectores_sellados):
        raise ValueError("Los IDs deben coincidir en longitud con las matrices de vectores")
    if len(ids_candidatos) == 0:
        return [], [], Counter()
    if len(ids_sellados) == 0:
        return list(range(len(ids_candidatos))), [], Counter()

    a = _normalizar_l2(vectores_candidatos)
    b = _normalizar_l2(vectores_sellados)
    if a.shape[1] != b.shape[1]:
        raise ValueError(f"Dimensiones incompatibles: {a.shape[1]} vs {b.shape[1]}")

    indices_aceptados: list[int] = []
    descartados: list[dict] = []
    conteo: Counter = Counter()

    for inicio in range(0, len(a), bloque):
        sim = a[inicio : inicio + bloque] @ b.T
        j_max = sim.argmax(axis=1)
        c_max = sim[np.arange(len(sim)), j_max]
        for offset in range(len(sim)):
            idx = inicio + offset
            coseno = float(c_max[offset])
            if coseno >= umbral_coseno - 1e-12:
                descartados.append(
                    {
                        "id": ids_candidatos[idx],
                        "motivo": "casi_duplicado_vector_sellado",
                        "referencia": ids_sellados[int(j_max[offset])],
                        "coseno": round(coseno, 6),
                    }
                )
                conteo["casi_duplicado_vector_sellado"] += 1
            else:
                indices_aceptados.append(idx)

    return indices_aceptados, descartados, conteo
