"""Pruebas unitarias sobre cajas sintéticas para el filtro de privacidad (A5)."""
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

    def test_frontera_solape_exacto_0_1(self) -> None:
        # Objeto [0.0, 0.0, 0.5, 0.4] -> área 0.20.
        obj = (0.0, 0.0, 0.5, 0.4)
        # Persona cubre x en [0.45, 0.50] (ancho 0.05) × alto 0.4 -> intersección 0.02 -> fracción exacta 0.10.
        persona_exacta = privacidad.CajaSensible((0.45, 0.0, 0.2, 0.4), tipo="persona")
        res = privacidad.evaluar_recorte(obj, [persona_exacta], clase="taza")
        self.assertTrue(res["descartada"])
        self.assertEqual(res["motivo"], "solape_persona")
        self.assertAlmostEqual(res["solape_persona"], 0.1, places=6)

        # Justo por debajo: x en [0.451, 0.50] -> ancho 0.049 -> fracción 0.098 < 0.10.
        persona_baja = privacidad.CajaSensible((0.451, 0.0, 0.2, 0.4), tipo="persona")
        res_ok = privacidad.evaluar_recorte(obj, [persona_baja], clase="taza")
        self.assertFalse(res_ok["descartada"])
        self.assertAlmostEqual(res_ok["solape_persona"], 0.098, places=6)

    def test_sin_solape_y_conversion_openimages(self) -> None:
        obj = privacidad.desde_openimages(0.1, 0.3, 0.2, 0.5)
        persona = privacidad.CajaSensible(privacidad.desde_xyxy(0.6, 0.6, 0.9, 0.9), tipo="persona")
        res = privacidad.evaluar_recorte(obj, [persona], clase="botella")
        self.assertFalse(res["descartada"])
        self.assertEqual(res["solape_persona"], 0.0)

    def test_otros_tipos_sensibles(self) -> None:
        obj = (0.2, 0.2, 0.3, 0.3)
        for tipo in ("rostro", "matricula", "documento", "tarjeta", "arma", "pantalla_texto"):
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
        for mala in ((0.0, 0.0, 0.0, 0.2), (-0.1, 0.1, 0.2, 0.2), (0.8, 0.1, 0.3, 0.2)):
            res = privacidad.evaluar_recorte(mala, [], clase="taza")
            self.assertTrue(res["descartada"])
            self.assertEqual(res["motivo"], "caja_invalida")

    def test_contabilidad_lote_y_contrato_etiqueta(self) -> None:
        recortes = [
            {"id": "ok1", "clase": "taza", "caja": [0.05, 0.05, 0.2, 0.2]},
            {"id": "ok2", "clase": "libro", "caja": [0.05, 0.70, 0.2, 0.2]},
            {"id": "ko_persona", "clase": "taza", "caja": [0.50, 0.50, 0.3, 0.3]},
            {"id": "ko_mat", "clase": "caja", "caja": [0.70, 0.05, 0.2, 0.2]},
            {"id": "ko_clase", "clase": "persona", "caja": [0.05, 0.40, 0.1, 0.1]},
            {"id": "ko_caja", "clase": "lata", "caja": [0.9, 0.9, 0.5, 0.5]},
        ]
        sensibles = [
            privacidad.CajaSensible((0.55, 0.55, 0.3, 0.3), tipo="persona"),
            privacidad.CajaSensible((0.72, 0.05, 0.1, 0.2), tipo="matricula"),
        ]
        aceptados, reg = privacidad.filtrar_recortes(recortes, sensibles)
        self.assertEqual([r["id"] for r in aceptados], ["ok1", "ok2"])
        resumen = reg.resumen()
        self.assertEqual(resumen["evaluados"], 6)
        self.assertEqual(resumen["aceptados"], 2)
        self.assertEqual(resumen["descartados"], 4)
        self.assertEqual(
            resumen["por_motivo"],
            {"caja_invalida": 1, "clase_excluida": 1, "solape_matricula": 1, "solape_persona": 1},
        )
        # Comprueba conformidad con etiqueta.schema.json para cada recorte aceptado.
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


if __name__ == "__main__":
    unittest.main()
