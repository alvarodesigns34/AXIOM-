"""Pruebas unitarias con datos sintéticos para las tres capas de deduplicación (A6)."""
from __future__ import annotations

import io
import sys
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))
import deduplicar  # noqa: E402


def _imagen_gradiente(semilla: int, tamano: int = 128) -> Image.Image:
    rng = np.random.default_rng(semilla)
    # Patrón estructurado de baja frecuencia (representativo de objetos reales para dHash).
    base = rng.integers(20, 235, size=(8, 8, 3), dtype=np.uint8)
    return Image.fromarray(base, mode="RGB").resize((tamano, tamano), Image.Resampling.BICUBIC)


class PruebasDeduplicacion(unittest.TestCase):
    def test_capa1_exacta_id_prefijo_sha256_e_internos(self) -> None:
        selladas = [
            {"conjunto": "core50", "prefijo": "s10/"},
            {"conjunto": "openimages-v7", "id": "abc123", "sha256": "a" * 64},
        ]
        candidatos = [
            {"conjunto": "core50", "id": "s10/o1/frame.png", "sha256": "1" * 64},
            {"conjunto": "openimages-v7", "id": "abc123", "sha256": "2" * 64},
            {"conjunto": "openimages-v7", "id": "copia_hash", "sha256": "a" * 64},
            {"conjunto": "openimages-v7", "id": "ok_1", "sha256": "3" * 64},
            {"conjunto": "openimages-v7", "id": "ok_1", "sha256": "4" * 64},
            {"conjunto": "openimages-v7", "id": "ok_dup_sha", "sha256": "3" * 64},
            {"conjunto": "openimages-v7", "id": "ok_2", "sha256": "5" * 64},
        ]
        aceptados, descartados, conteo = deduplicar.filtrar_exactos(candidatos, selladas)
        self.assertEqual([c["id"] for c in aceptados], ["ok_1", "ok_2"])
        self.assertEqual(len(descartados), 5)
        self.assertEqual(
            dict(conteo),
            {
                "sellado_prefijo": 1,
                "sellado_id": 1,
                "sellado_sha256": 1,
                "duplicado_interno_id": 1,
                "duplicado_interno_sha256": 1,
            },
        )

    def test_capa2_phash_detecta_recompresion_y_reescalado(self) -> None:
        im_sellada = _imagen_gradiente(101)
        im_distinta = _imagen_gradiente(202)

        # Simula recompresión JPEG calidad 70 y ligero reescalado sobre la imagen sellada.
        buf = io.BytesIO()
        im_sellada.resize((96, 96), Image.Resampling.BILINEAR).save(buf, format="JPEG", quality=70)
        buf.seek(0)
        im_casi_igual = Image.open(buf)

        h_sel = deduplicar.dhash64(im_sellada)
        h_casi = deduplicar.dhash64(im_casi_igual)
        h_dist = deduplicar.dhash64(im_distinta)

        self.assertLessEqual(deduplicar.distancia_hamming(h_sel, h_casi), deduplicar.UMBRAL_HAMMING)
        self.assertGreater(deduplicar.distancia_hamming(h_sel, h_dist), deduplicar.UMBRAL_HAMMING)

        candidatos = [
            {"id": "casi_sellada", "dhash": h_casi},
            {"id": "distinta_1", "dhash": h_dist},
            {"id": "distinta_1_copia", "dhash": h_dist},
        ]
        aceptados, descartados, conteo = deduplicar.filtrar_phash(candidatos, [("sel_0", h_sel)])
        self.assertEqual([c["id"] for c in aceptados], ["distinta_1"])
        self.assertEqual(
            dict(conteo),
            {"casi_duplicado_phash_sellado": 1, "casi_duplicado_phash_interno": 1},
        )
        self.assertEqual(len(descartados), 2)

    def test_capa3_vectores_frontera_0_97_y_espacio(self) -> None:
        v_sel = np.zeros((1, 384), dtype=np.float32)
        v_sel[0, 0] = 1.0

        def con_coseno(c: float) -> np.ndarray:
            v = np.zeros(384, dtype=np.float32)
            v[0] = c
            v[1] = float(np.sqrt(max(0.0, 1.0 - c * c)))
            return v * 12.5  # escala arbitraria (CLS crudo sin normalizar)

        v_cand = np.stack([con_coseno(0.965), con_coseno(0.970), con_coseno(0.995)], axis=0)
        aceptados, descartados, conteo = deduplicar.filtrar_vectores(
            ["bajo", "frontera", "alto"],
            v_cand,
            ["sel_0"],
            v_sel,
            espacio_candidatos="dinov2s-q8-cls-v1",
            espacio_sellados="dinov2s-q8-cls-v1",
            bloque=2,
        )
        self.assertEqual(aceptados, [0])
        self.assertEqual([d["id"] for d in descartados], ["frontera", "alto"])
        self.assertEqual(dict(conteo), {"casi_duplicado_vector_sellado": 2})

        with self.assertRaises(ValueError):
            deduplicar.filtrar_vectores(
                ["bajo"],
                v_cand[:1],
                ["sel_0"],
                v_sel,
                espacio_candidatos="dinov2s-q8-cls-v1",
                espacio_sellados="otro-espacio-v2",
            )


if __name__ == "__main__":
    unittest.main()
