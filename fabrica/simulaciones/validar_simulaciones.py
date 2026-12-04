"""Validador y pruebas de determinismo/física para los 300 casos de P-S1 (fabrica/simulaciones/)."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
ESQUEMA_RUTA = RAIZ / "coordinacion" / "contratos" / "simulacion-fisica.schema.json"
DIR_CASOS = CARPETA / "casos"

sys.path.insert(0, str(CARPETA))
import generar  # noqa: E402


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


class PruebasSimulacionesFisicasPS1(unittest.TestCase):
    def test_todos_los_casos_validan_contrato_y_limites(self) -> None:
        esquema = json.loads(ESQUEMA_RUTA.read_text(encoding="utf-8"))
        validador = Draft202012Validator(esquema)

        archivos = sorted(DIR_CASOS.glob("*.json"))
        self.assertEqual(len(archivos), 300, f"Se esperaban 300 casos, hay {len(archivos)}")

        bytes_totales = sum(p.stat().st_size for p in archivos)
        self.assertLessEqual(bytes_totales, 5 * 1024 * 1024, f"Excede 5 MB: {bytes_totales} B")

        por_modelo: Counter[str] = Counter()
        sin_escala = 0
        ids_vistos: set[str] = set()

        for p in archivos:
            doc = json.loads(p.read_text(encoding="utf-8"))
            errores = list(validador.iter_errors(doc))
            self.assertEqual(errores, [], f"Error de contrato en {p.name}: {errores[:2]}")
            self.assertNotIn(doc["id"], ids_vistos)
            ids_vistos.add(doc["id"])
            por_modelo[doc["modelo"]] += 1

            if doc["camara"]["plano_conocido"] is None:
                sin_escala += 1

            obs = doc["observaciones"]
            verdad = doc["verdad"]["trayectoria_m"]
            self.assertEqual(len(obs), len(verdad), f"Desajuste obs/verdad en {p.name}")

            # Tiempos estrictamente crecientes y coherencia proyectiva H * [x_m, y_m, 1] ~ [x_px, y_px]
            ts = [o["t_s"] for o in obs]
            self.assertTrue(all(ts[i] < ts[i + 1] for i in range(len(ts) - 1)), f"Tiempos no crecientes en {p.name}")

            h = np.asarray(doc["camara"]["homografia_plano_a_imagen"], dtype=np.float64).reshape(3, 3)
            self.assertGreater(abs(float(np.linalg.det(h))), 1e-6, f"Homografía degenerada en {p.name}")

            sigma_px = float(doc["ruido"]["sigma_px"])
            xm = np.array([v["x_m"] for v in verdad], dtype=np.float64)
            ym = np.array([v["y_m"] for v in verdad], dtype=np.float64)
            u_pred, v_pred = generar._proyectar(h, xm, ym)
            u_obs = np.array([o["x_px"] for o in obs], dtype=np.float64)
            v_obs = np.array([o["y_px"] for o in obs], dtype=np.float64)
            residuo_rms = float(np.sqrt(np.mean((u_obs - u_pred) ** 2 + (v_obs - v_pred) ** 2)))
            # El error RMS en píxeles debe ser compatible con sqrt(2)*sigma_px (margen holgado para muestras finitas)
            self.assertLessEqual(residuo_rms, max(1.0, 3.0 * sigma_px + 0.5), f"Residuo proyectivo incoherente en {p.name}")

        for modelo in generar.MODELOS:
            self.assertEqual(por_modelo[modelo], 50, f"Modelo {modelo} tiene {por_modelo[modelo]} casos")
        self.assertGreaterEqual(sin_escala, 30, f"Faltan casos sin escala: {sin_escala}")

    def test_regeneracion_bit_a_bit_identica(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dir_tmp = Path(tmp) / "casos"
            generar.generar_todos(dir_tmp)
            origs = sorted(DIR_CASOS.glob("*.json"))
            repro = sorted(dir_tmp.glob("*.json"))
            self.assertEqual([p.name for p in origs], [p.name for p in repro])
            for p_orig, p_rep in zip(origs, repro, strict=True):
                self.assertEqual(
                    _sha256_bytes(p_orig.read_bytes()),
                    _sha256_bytes(p_rep.read_bytes()),
                    f"Diferencia bit a bit al regenerar {p_orig.name}",
                )


if __name__ == "__main__":
    unittest.main()
