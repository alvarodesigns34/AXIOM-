"""Pruebas unitarias rápidas para los módulos de T3 (sin red ni datos sellados)."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import datos_t3  # noqa: E402
import entrenar  # noqa: E402


class PruebasT3(unittest.TestCase):
    def test_lote_bloquea_desarrollo_final_por_defecto(self):
        filas, voc, excluir = datos_t3.cargar_lote_t2x(permitir_desarrollo_final=False)
        self.assertEqual(len(voc), 41)
        self.assertEqual(len(excluir), 127)
        particiones = {f["particion"] for f in filas}
        self.assertNotIn("desarrollo", particiones)
        self.assertEqual(particiones, {"entrenamiento", "calibracion", "piloto_maestros"})
        ids = {f["id"] for f in filas}
        self.assertEqual(len(ids & excluir), 0)

    def test_perdidas_finitas_y_gradientes(self):
        torch.manual_seed(17)
        for tipo in ("ovr_bce_ce", "ce_oe_energia", "cosface_oe", "focal_hinge_oe", "cosfocal_oe"):
            s_id = torch.randn(8, 41, requires_grad=True)
            y_id = torch.arange(8, dtype=torch.long)
            s_oov = torch.randn(4, 41, requires_grad=True)
            s_unk = torch.randn(4, 41, requires_grad=True)
            s_mix = torch.randn(2, 41, requires_grad=True)
            perdida, det = entrenar.calcular_perdida(
                tipo,
                s_id,
                y_id,
                s_oov,
                s_unk,
                s_mix,
                peso_oov=1.0,
                peso_unk=1.5,
                peso_mix=0.5,
                peso_kl=0.2,
                margen_ood=-0.4,
                margen_cosface=1.2,
                label_smoothing=0.02,
            )
            self.assertTrue(torch.isfinite(perdida).item(), f"{tipo} no es finita")
            perdida.backward()
            self.assertTrue(torch.isfinite(s_id.grad).all().item())
            self.assertTrue(torch.isfinite(s_unk.grad).all().item())
            self.assertIn("ce", det)

    def test_sesgos_calibracion_oof(self):
        rng = np.random.default_rng(17)
        voc = np.array(["a", "b", "c"])
        n = 60
        lc = rng.normal(0.0, 1.0, size=(n, 3)).astype(np.float32)
        clases = np.array(["a"] * 15 + ["b"] * 15 + ["c"] * 15 + ["oov"] * 15)
        grupos = np.array([f"g{i // 2}" for i in range(n)])
        y_voc = np.array([0] * 15 + [1] * 15 + [2] * 15 + [-1] * 15, dtype=np.int64)
        estrato = np.array([0] * 45 + [1] * 15, dtype=np.int64)
        lc[:15, 0] += 2.0
        lc[15:30, 1] += 2.0
        lc[30:45, 2] += 2.0
        meta = {"clase": clases, "grupo": grupos, "y_voc": y_voc, "estrato": estrato}
        pesos = np.ones(n, dtype=np.float64)
        delta_b, lc_oof = entrenar.ajustar_sesgos_calibracion_oof(lc, meta, voc, pesos, n_pliegues=3, semilla=17)
        self.assertEqual(delta_b.shape, (3,))
        self.assertEqual(lc_oof.shape, lc.shape)
        self.assertTrue(np.isfinite(delta_b).all())
        self.assertTrue(np.isfinite(lc_oof).all())

    def test_pesos_muestreo_equilibrado(self):
        claves = np.array(["a", "a", "a", "b"])
        grupos = np.array(["g1", "g1", "g2", "g3"])
        p = entrenar.pesos_muestreo_equilibrado(claves, grupos)
        self.assertAlmostEqual(float(p.sum()), 1.0, places=6)
        # Clase "a" y clase "b" deben tener igual masa total (0.5 cada una)
        self.assertAlmostEqual(float(p[:3].sum()), 0.5, places=6)
        self.assertAlmostEqual(float(p[3:].sum()), 0.5, places=6)
        # Dentro de "a", g1 (2 muestras) y g2 (1 muestra) tienen igual masa (0.25 cada uno)
        self.assertAlmostEqual(float(p[:2].sum()), 0.25, places=6)
        self.assertAlmostEqual(float(p[2]), 0.25, places=6)


if __name__ == "__main__":
    unittest.main()
