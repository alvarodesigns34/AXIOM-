"""Pruebas unitarias, de regresión y casos adversos para el filtro de privacidad endurecido (A5)."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
sys.path.insert(0, str(CARPETA))
import privacidad  # noqa: E402


class PruebasPrivacidad(unittest.TestCase):
    def setUp(self) -> None:
        self.esquema_etiqueta = json.loads(
            (RAIZ / "coordinacion" / "contratos" / "etiqueta.schema.json").read_text(encoding="utf-8")
        )
        self.validador = Draft202012Validator(self.esquema_etiqueta)

    def test_frontera_solape_exacto_0_1_para_persona_y_cuerpo(self) -> None:
        # Objeto [0.0, 0.0, 0.5, 0.4] -> área 0.20.
        obj = (0.0, 0.0, 0.5, 0.4)
        for tipo in ("persona", "cuerpo_humano"):
            # Fracción exacta 0.10 -> descarta.
            sens_exacta = privacidad.CajaSensible((0.45, 0.0, 0.2, 0.4), tipo=tipo)
            res = privacidad.evaluar_recorte(obj, [sens_exacta], clase="taza")
            self.assertTrue(res["descartada"])
            self.assertEqual(res["motivo"], f"solape_{tipo}")
            self.assertAlmostEqual(res["solape_persona"], 0.1, places=6)

            # Justo por debajo: fracción 0.098 < 0.10 -> acepta.
            sens_baja = privacidad.CajaSensible((0.451, 0.0, 0.2, 0.4), tipo=tipo)
            res_ok = privacidad.evaluar_recorte(obj, [sens_baja], clase="taza")
            self.assertFalse(res_ok["descartada"])
            self.assertAlmostEqual(res_ok["solape_persona"], 0.098, places=6)

    def test_interseccion_cero_rostro_cabeza_matricula(self) -> None:
        # Regresión A5: una cara, cabeza o matrícula pequeña (solape 0.0025 << 0.1) DEBE descartar.
        obj = (0.1, 0.1, 0.4, 0.4)  # área 0.16
        # Intersección 0.02 × 0.02 = 0.0004 -> fracción 0.0025 (< 0.1, pero > 0).
        caja_pequena = (0.48, 0.48, 0.05, 0.05)
        for tipo in ("rostro", "cabeza", "matricula"):
            sens = privacidad.CajaSensible(caja_pequena, tipo=tipo)
            res = privacidad.evaluar_recorte(obj, [sens], clase="taza")
            self.assertTrue(res["descartada"], f"{tipo} debe descartar con cualquier intersección > 0")
            self.assertEqual(res["motivo"], f"interseccion_{tipo}")

            # Caso borde: cajas tangentes solo en el borde (x=0.50), área intersección == 0 -> NO descarta.
            tangente = privacidad.CajaSensible((0.50, 0.10, 0.10, 0.10), tipo=tipo)
            res_tan = privacidad.evaluar_recorte(obj, [tangente], clase="taza")
            self.assertFalse(res_tan["descartada"], f"{tipo} tangente sin intersección no debe descartar")

    def test_sin_solape_y_conversion_openimages(self) -> None:
        obj = privacidad.desde_openimages(0.1, 0.3, 0.2, 0.5)
        persona = privacidad.CajaSensible(privacidad.desde_xyxy(0.6, 0.6, 0.9, 0.9), tipo="persona")
        res = privacidad.evaluar_recorte(obj, [persona], clase="botella")
        self.assertFalse(res["descartada"])
        self.assertEqual(res["solape_persona"], 0.0)

    def test_otros_tipos_sensibles(self) -> None:
        obj = (0.2, 0.2, 0.3, 0.3)
        for tipo in ("documento", "tarjeta", "arma", "pantalla_texto"):
            sens = privacidad.CajaSensible((0.2, 0.2, 0.3, 0.1), tipo=tipo)
            res = privacidad.evaluar_recorte(obj, [sens], clase="movil")
            self.assertTrue(res["descartada"], f"Debe descartar {tipo}")
            self.assertEqual(res["motivo"], f"solape_{tipo}")

    def test_clases_excluidas_y_no_activas(self) -> None:
        for excluida in ("persona", "rostro", "matricula", "arma", "coche", "perro"):
            res = privacidad.evaluar_recorte((0.1, 0.1, 0.2, 0.2), [], clase=excluida)
            self.assertTrue(res["descartada"])
            self.assertTrue(res["motivo"].startswith("clase_excluida:"))

        res_des = privacidad.evaluar_recorte((0.1, 0.1, 0.2, 0.2), [], clase="clase_inventada")
        self.assertTrue(res_des["descartada"])
        self.assertEqual(res_des["motivo"], "clase_no_activa:clase_inventada")

    def test_caja_invalida(self) -> None:
        for mala in ((0.0, 0.0, 0.0, 0.2), (-0.1, 0.1, 0.2, 0.2), (0.8, 0.1, 0.3, 0.2), (float("nan"), 0.1, 0.2, 0.2)):
            res = privacidad.evaluar_recorte(mala, [], clase="taza")
            self.assertTrue(res["descartada"])
            self.assertEqual(res["motivo"], "caja_invalida")

    def test_contabilidad_lote_y_contrato_etiqueta(self) -> None:
        recortes = [
            {"id": "ok1", "clase": "taza", "caja": [0.05, 0.05, 0.2, 0.2]},
            {"id": "ok2", "clase": "libro", "caja": [0.05, 0.70, 0.2, 0.2]},
            {"id": "ko_persona", "clase": "taza", "caja": [0.50, 0.50, 0.3, 0.3]},
            {"id": "ko_mat", "clase": "caja", "caja": [0.70, 0.05, 0.2, 0.2]},
            {"id": "ko_rostro_minimo", "clase": "boligrafo", "caja": [0.30, 0.05, 0.2, 0.2]},
            {"id": "ko_clase", "clase": "persona", "caja": [0.05, 0.40, 0.1, 0.1]},
            {"id": "ko_caja", "clase": "lata", "caja": [0.9, 0.9, 0.5, 0.5]},
        ]
        sensibles = [
            privacidad.CajaSensible((0.55, 0.55, 0.3, 0.3), tipo="persona"),
            privacidad.CajaSensible((0.72, 0.05, 0.01, 0.01), tipo="matricula"),
            privacidad.CajaSensible((0.49, 0.05, 0.02, 0.02), tipo="rostro"),
        ]
        aceptados, reg = privacidad.filtrar_recortes(recortes, sensibles)
        self.assertEqual([r["id"] for r in aceptados], ["ok1", "ok2"])
        resumen = reg.resumen()
        self.assertEqual(resumen["evaluados"], 7)
        self.assertEqual(resumen["aceptados"], 2)
        self.assertEqual(resumen["descartados"], 5)
        self.assertEqual(
            resumen["por_motivo"],
            {
                "caja_invalida": 1,
                "clase_excluida": 1,
                "interseccion_matricula": 1,
                "interseccion_rostro": 1,
                "solape_persona": 1,
            },
        )
        for rec in aceptados:
            linea = {
                "imagen": {"conjunto": "core50", "id": rec["id"]},
                "caja": rec["caja"],
                "clase": rec["clase"],
                "fuente": "humana_conjunto",
                "procedencia": {"receta": "fabrica/datos/privacidad.py"},
                "verificacion": "auditada_humana_conjunto",
                "privacidad": rec["privacidad"],
            }
            self.validador.validate(linea)

    def test_segunda_opinion_owlv2_sintetica_y_veto_biometria(self) -> None:
        # Valida prompts autorizados y prohíbe prompts biométricos o fuera de alcance.
        self.assertEqual(
            privacidad.validar_prompts_segunda_opinion(privacidad.PROMPTS_SEGUNDA_OPINION_F1),
            ("person", "human hand", "license plate"),
        )
        with self.assertRaises(PermissionError):
            privacidad.validar_prompts_segunda_opinion(("face recognition",))
        with self.assertRaises(ValueError):
            privacidad.validar_prompts_segunda_opinion(("car",))

        obj = (0.1, 0.1, 0.4, 0.4)
        # Detección de matrícula de baja fracción pero >= umbral_puntuacion -> descarta por intersección cero.
        reg = privacidad.RegistroDescartes()
        dets = [
            privacidad.DeteccionMaestro((0.49, 0.49, 0.03, 0.03), "license plate", 0.35),
            privacidad.DeteccionMaestro((0.1, 0.1, 0.4, 0.4), "person", 0.05),  # debajo del umbral 0.15
        ]
        res = privacidad.evaluar_segunda_opinion(obj, dets, umbral_puntuacion=0.15, registro=reg)
        self.assertTrue(res["descartada"])
        self.assertEqual(res["motivo"], "segunda_opinion_interseccion_matricula")
        self.assertEqual(reg.resumen()["por_motivo"], {"segunda_opinion_interseccion_matricula": 1})

        # Detección de mano/persona bajo umbral -> acepta.
        res_ok = privacidad.evaluar_segunda_opinion(
            obj,
            [privacidad.DeteccionMaestro((0.1, 0.1, 0.4, 0.4), "human hand", 0.10)],
            umbral_puntuacion=0.15,
        )
        self.assertFalse(res_ok["descartada"])

    def test_recuperacion_personas_y_wilson_plan_f1(self) -> None:
        gt = {
            "img1": [(0.1, 0.1, 0.3, 0.6), (0.6, 0.2, 0.3, 0.6)],
            "img2": [(0.2, 0.2, 0.4, 0.5)],
        }
        preds = {
            "img1": [privacidad.DeteccionMaestro((0.11, 0.10, 0.29, 0.60), "person", 0.85)],
            "img2": [privacidad.DeteccionMaestro((0.20, 0.20, 0.39, 0.50), "person", 0.72)],
        }
        rec = privacidad.medir_recuperacion_personas(preds, gt, umbral_puntuacion=0.15, iou_min=0.5)
        self.assertEqual(rec["cajas_persona_gt"], 3)
        self.assertEqual(rec["recuperadas"], 2)
        self.assertAlmostEqual(rec["recuperacion"], 2 / 3, places=5)

        # Comprueba los tamaños exactos documentados en docs/axiom3/plan-f1-f2.md §2.3.
        self.assertLessEqual(privacidad.limite_superior_wilson(0, 381), 0.01)
        self.assertGreater(privacidad.limite_superior_wilson(0, 380), 0.01)
        self.assertLessEqual(privacidad.limite_superior_wilson(0, 189), 0.02)
        self.assertLessEqual(privacidad.limite_superior_wilson(1, 563), 0.01)


if __name__ == "__main__":
    unittest.main()
