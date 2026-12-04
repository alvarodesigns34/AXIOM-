"""Pruebas del estudio estratificado de consenso entre maestros locales (B6 / F1-D4, sin red ni pesos)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(CARPETA.parent / "pipeline"))
import consenso  # noqa: E402
import motor  # noqa: E402


class PruebasConsensoMaestrosB6(unittest.TestCase):
    def test_puerta_f1_bloquea_ejecucion_real_en_f0(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                consenso.ejecutar_piloto_maestros_f1(Path(tmp) / "piloto")

    def test_wilson_y_habilitacion_clases_por_precision_cobertura_y_n100(self) -> None:
        muestras: list[consenso.EvaluacionMuestraMaestros] = []
        # Clase 1: 'taza' -> 110 muestras, 105 en consenso, 102 aciertos (97.1%, Wilson LB ~ 0.919 >= 0.90) -> APTA.
        for i in range(110):
            escala = "pequeno" if i < 30 else ("medio" if i < 75 else "grande")
            ctx = "interior" if i % 2 == 0 else "exterior"
            if i < 102:
                po, ps = "taza", "taza"
                so, ss = 0.8, 0.85
            elif i < 105:
                po, ps = "vaso", "vaso"  # falso positivo en consenso (confusión semántica)
                so, ss = 0.7, 0.7
            elif i < 108:
                po, ps = "taza", "cuenco"  # desacuerdo entre maestros -> abstención
                so, ss = 0.6, 0.6
            else:
                po, ps = "taza", None  # solo OWLv2 -> abstención
                so, ss = 0.5, 0.1
            muestras.append(
                consenso.EvaluacionMuestraMaestros(
                    image_id=f"img_taza_{i:04d}",
                    particion="piloto_maestros",
                    clase_gt="taza",
                    pred_owlv2=po,
                    score_owlv2=so,
                    pred_siglip2=ps,
                    score_siglip2=ss,
                    escala=escala,
                    contexto=ctx,
                    segundos_owlv2=1.2,
                    segundos_siglip2=0.3,
                )
            )

        # Clase 2: 'libro' -> 100 muestras, 100 en consenso, 90 aciertos (90.0%, Wilson LB ~ 0.826 < 0.90) -> NO APTA.
        for i in range(100):
            pred = "libro" if i < 90 else "cuaderno"
            muestras.append(
                consenso.EvaluacionMuestraMaestros(
                    image_id=f"img_libro_{i:04d}",
                    particion="piloto_maestros",
                    clase_gt="libro",
                    pred_owlv2=pred,
                    score_owlv2=0.8,
                    pred_siglip2=pred,
                    score_siglip2=0.8,
                    escala="medio",
                    contexto="interior",
                    segundos_owlv2=1.2,
                    segundos_siglip2=0.3,
                )
            )

        # Clase 3: 'silla' -> solo 50 muestras (100 % precisas, pero n < 100) -> NO APTA.
        for i in range(50):
            muestras.append(
                consenso.EvaluacionMuestraMaestros(
                    image_id=f"img_silla_{i:04d}",
                    particion="piloto_maestros",
                    clase_gt="silla",
                    pred_owlv2="silla",
                    score_owlv2=0.9,
                    pred_siglip2="silla",
                    score_siglip2=0.9,
                    segundos_owlv2=1.2,
                    segundos_siglip2=0.3,
                )
            )

        res = consenso.evaluar_consenso_estratificado(muestras)
        self.assertEqual(res["clases_aptas_etiquetado_automatico"], ["taza"])
        self.assertEqual(len(res["clases_no_aptas"]), 2)
        self.assertTrue(res["por_clase"]["taza"]["apta_etiquetado_automatico"])
        self.assertGreaterEqual(res["por_clase"]["taza"]["wilson_lb_95"], 0.90)
        self.assertFalse(res["por_clase"]["libro"]["apta_etiquetado_automatico"])
        self.assertFalse(res["por_clase"]["silla"]["apta_etiquetado_automatico"])
        self.assertEqual(res["por_clase"]["taza"]["confusiones_top"].get("taza -> vaso"), 3)
        self.assertEqual(res["global"]["desacuerdo_entre_maestros"].get("desacuerdo_clase"), 3)
        self.assertEqual(res["global"]["desacuerdo_entre_maestros"].get("solo_owlv2"), 2)
        self.assertAlmostEqual(res["global"]["coste_computo"]["segundos_por_imagen"], 1.5, places=3)

    def test_rechazo_contaminacion_particiones_duplicados_y_clases_prohibidas(self) -> None:
        # 1. Muestra de 'desarrollo' o 'calibracion' en piloto -> PermissionError.
        with self.assertRaises(PermissionError):
            consenso.evaluar_consenso_estratificado(
                [
                    consenso.EvaluacionMuestraMaestros(
                        image_id="x1", particion="desarrollo", clase_gt="taza",
                        pred_owlv2="taza", score_owlv2=0.9, pred_siglip2="taza", score_siglip2=0.9,
                    )
                ]
            )
        # 2. Clase excluida ('persona') -> PermissionError.
        with self.assertRaises(PermissionError):
            consenso.evaluar_consenso_estratificado(
                [
                    consenso.EvaluacionMuestraMaestros(
                        image_id="x2", particion="piloto_maestros", clase_gt="persona",
                        pred_owlv2="persona", score_owlv2=0.9, pred_siglip2="persona", score_siglip2=0.9,
                    )
                ]
            )
        # 3. Misma imagen repetida para misma clase -> ValueError (rompe independencia Wilson).
        m = consenso.EvaluacionMuestraMaestros(
            image_id="dup1", particion="piloto_maestros", clase_gt="taza",
            pred_owlv2="taza", score_owlv2=0.9, pred_siglip2="taza", score_siglip2=0.9,
        )
        with self.assertRaises(ValueError):
            consenso.evaluar_consenso_estratificado([m, m])

    def test_parada_temprana_presupuestaria_reduce_clases_nunca_n100(self) -> None:
        disp = {f"c_{i:02d}": 150 for i in range(10)}
        disp["c_poca"] = 40
        # Presupuesto de 450 s con 1.5 s/imagen -> 150 s/clase -> caben exactamente 3 clases a n=100.
        plan = consenso.seleccionar_clases_bajo_presupuesto(
            disp, presupuesto_cpu_segundos=450.0, segundos_por_imagen=1.5, n_min_por_clase=100
        )
        self.assertEqual(plan["n_por_clase_fijo"], 100)
        self.assertEqual(len(plan["clases_seleccionadas"]), 3)
        self.assertEqual(len(plan["clases_recortadas_por_presupuesto"]), 7)
        self.assertEqual(plan["clases_insuficientes_en_piloto"], ["c_poca"])

        # Intentar bajar n < 100 debe fallar.
        with self.assertRaises(ValueError):
            consenso.seleccionar_clases_bajo_presupuesto(
                disp, presupuesto_cpu_segundos=450.0, segundos_por_imagen=1.5, n_min_por_clase=50
            )


if __name__ == "__main__":
    unittest.main()
