"""Pruebas de vectorización a gran escala, reanudación, fragmentos corruptos y aislamiento de espacio (B5)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
import axiom3  # noqa: E402
import vectorizar_lote  # noqa: E402


def _crear_imagenes(dir_imgs: Path, n: int = 5) -> list[tuple[str, Path]]:
    dir_imgs.mkdir(parents=True, exist_ok=True)
    entradas: list[tuple[str, Path]] = []
    for i in range(n):
        rng = np.random.default_rng(700 + i)
        arr = rng.integers(0, 256, size=(96, 96, 3), dtype=np.uint8)
        ruta = dir_imgs / f"vista_{i:02d}.png"
        Image.fromarray(arr, mode="RGB").save(ruta, format="PNG")
        entradas.append((f"sintetico:entrenamiento:img_{i:02d}:00", ruta))
    return entradas


class PruebasVectorizacionB5(unittest.TestCase):
    def test_vectorizacion_fragmentada_interrupcion_reanudacion_y_paridad(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entradas = _crear_imagenes(base / "imgs", n=5)

            # 1. Interrupción simulada en fragmento 1 (fragmento 0 ya guardado y confirmado).
            out_reanud = base / "out_reanud"
            with self.assertRaises(RuntimeError):
                vectorizar_lote.vectorizar_reanudable(
                    entradas,
                    out_reanud,
                    conjuntos=["sintetico"],
                    tam_fragmento=2,
                    hilos=1,
                    fallar_en_fragmento=1,
                )
            self.assertTrue((out_reanud / "fragmentos" / "frag_00000.npy").is_file())
            self.assertFalse((out_reanud / "fragmentos" / "frag_00001.npy").is_file())

            # 2. Reanudación limpia: reutiliza fragmento 0 y procesa fragmentos 1 y 2.
            tel_r = vectorizar_lote.vectorizar_reanudable(
                entradas,
                out_reanud,
                conjuntos=["sintetico"],
                tam_fragmento=2,
                hilos=1,
            )
            self.assertEqual(tel_r["vistas_totales"], 5)
            self.assertEqual(tel_r["fragmentos_totales"], 3)
            self.assertEqual(tel_r["fragmentos_reutilizados"], 1)
            self.assertEqual(tel_r["fragmentos_corruptos_regenerados"], 0)
            self.assertEqual(tel_r["espacio_vectorial"], vectorizar_lote.ESPACIO_DEFECTO)
            self.assertEqual(tel_r["preprocesado_exacto"]["lote"], 1)
            self.assertGreater(tel_r["memoria_rss_max_mb"], 0)
            self.assertIsNotNone(tel_r["proyeccion_40000_vistas_horas"])

            # 3. Corrupción simulada de frag_00000.npy -> debe detectarse y regenerarse automáticamente.
            (out_reanud / "fragmentos" / "frag_00000.npy").write_bytes(b"corrupto")
            tel_c = vectorizar_lote.vectorizar_reanudable(
                entradas,
                out_reanud,
                conjuntos=["sintetico"],
                tam_fragmento=2,
                hilos=1,
            )
            self.assertEqual(tel_c["fragmentos_corruptos_regenerados"], 1)
            self.assertEqual(tel_c["fragmentos_reutilizados"], 2)

            # 4. Comparación de reproducibilidad con una ejecución limpia desde cero.
            out_cero = base / "out_cero"
            vectorizar_lote.vectorizar_reanudable(
                entradas, out_cero, conjuntos=["sintetico"], tam_fragmento=5, hilos=1
            )
            v1, ids1, _ = axiom3.leer_vectores(out_reanud / "vectores.json", vectorizar_lote.ESPACIO_DEFECTO)
            v2, ids2, _ = axiom3.leer_vectores(out_cero / "vectores.json", vectorizar_lote.ESPACIO_DEFECTO)
            self.assertEqual(ids1, ids2)
            cos = np.sum(v1 * v2, axis=1) / (np.linalg.norm(v1, axis=1) * np.linalg.norm(v2, axis=1))
            self.assertGreaterEqual(float(cos.min()), 0.9999)

    def test_rechazo_espacio_incompatible_lote_distinto_e_ids_duplicados(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entradas = _crear_imagenes(base / "imgs", n=2)
            out = base / "out"
            vectorizar_lote.vectorizar_reanudable(entradas, out, conjuntos=["sintetico"], tam_fragmento=2)

            # 1. Espacio incompatible en verificación -> ValueError.
            with self.assertRaises(ValueError):
                vectorizar_lote.verificar_compatibilidad_espacio(out / "vectores.json", "otro-espacio-v2")

            # 2. Progreso con espacio distinto -> ValueError (impide mezclar fragmentos).
            prog = json.loads((out / "progreso_vectorizacion.json").read_text(encoding="utf-8"))
            prog["espacio"] = "otro-espacio-v2"
            (out / "progreso_vectorizacion.json").write_text(json.dumps(prog), encoding="utf-8")
            with self.assertRaises(ValueError):
                vectorizar_lote.vectorizar_reanudable(entradas, out, conjuntos=["sintetico"], tam_fragmento=2)

            # 3. Lote distinto de 1 -> ValueError.
            with self.assertRaises(ValueError):
                vectorizar_lote.vectorizar_reanudable(entradas, base / "lote16", conjuntos=["sintetico"], lote=16)

            # 4. IDs duplicados -> ValueError.
            with self.assertRaises(ValueError):
                vectorizar_lote.vectorizar_reanudable([entradas[0], entradas[0]], base / "dup", conjuntos=["sintetico"])


if __name__ == "__main__":
    unittest.main()
