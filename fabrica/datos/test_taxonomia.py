"""Pruebas de regresión semántica y consistencia de recuentos para A4.1."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[1]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
import axiom3  # noqa: E402


class PruebasTaxonomiaA41(unittest.TestCase):
    def setUp(self) -> None:
        self.activas = {c["id"] for c in axiom3.clases_activas()}
        self.oi = json.loads((CARPETA / "openimages-v7" / "taxonomia.json").read_text(encoding="utf-8"))
        self.lvis = json.loads((CARPETA / "lvis-v1" / "taxonomia.json").read_text(encoding="utf-8"))

    def _comprobar_invariantes(self, doc: dict, nombre: str) -> None:
        clases = doc["clases"]
        detalle = doc["clases_detalle"]
        sin_eq = doc["sin_equivalente"]
        resumen = doc["resumen"]

        self.assertEqual(set(clases), set(detalle), f"{nombre}: clases y clases_detalle difieren")
        self.assertEqual(set(clases) & set(sin_eq), set(), f"{nombre}: solape entre clases y sin_equivalente")
        self.assertEqual(set(clases) | set(sin_eq), self.activas, f"{nombre}: partición incompleta de la taxonomía")
        self.assertEqual(len(sin_eq), len(set(sin_eq)), f"{nombre}: duplicados en sin_equivalente")

        asignadas = [x for lista in clases.values() for x in lista]
        self.assertEqual(len(asignadas), len(set(asignadas)), f"{nombre}: categoría de origen asignada dos veces")
        for cid, lista in clases.items():
            self.assertGreaterEqual(len(lista), 1, f"{nombre}: {cid} sin categorías")
            self.assertEqual(lista, [d["nombre"] for d in detalle[cid]], f"{nombre}: detalle desalineado en {cid}")

        self.assertEqual(resumen["clases_taxonomia_activas"], len(self.activas))
        self.assertEqual(resumen["clases_mapeadas"], len(clases))
        self.assertEqual(resumen["clases_sin_equivalente"], len(sin_eq))
        self.assertEqual(resumen["clases_origen_asignadas"], len(asignadas))

    def test_invariantes_y_recuentos_exactos(self) -> None:
        self._comprobar_invariantes(self.oi, "openimages-v7")
        self._comprobar_invariantes(self.lvis, "lvis-v1")
        self.assertEqual(self.oi["resumen"]["clases_mapeadas"], 97)
        self.assertEqual(self.oi["resumen"]["clases_origen_asignadas"], 125)
        self.assertEqual(self.lvis["resumen"]["clases_mapeadas"], 112)
        self.assertEqual(self.lvis["resumen"]["clases_origen_asignadas"], 158)

    def test_regresion_errores_semanticos_lvis(self) -> None:
        self.assertNotIn("peine", self.lvis["clases"])
        self.assertIn("peine", self.lvis["sin_equivalente"])
        self.assertNotIn("cuchillo_cocina", self.lvis["clases"])
        self.assertIn("cuchillo_cocina", self.lvis["sin_equivalente"])
        asignadas_lvis = {x for lista in self.lvis["clases"].values() for x in lista}
        for retirada in ("hairbrush", "crock_pot", "pillow", "knife", "steak_knife"):
            self.assertNotIn(retirada, asignadas_lvis, f"Categoría dudosa/errónea sigue asignada: {retirada}")
        self.assertEqual(self.lvis["clases"]["olla"], ["pot", "saucepan"])
        self.assertEqual(self.lvis["clases"]["cojin"], ["cushion"])

    def test_regresion_descripcion_subarboles_openimages(self) -> None:
        self.assertNotIn("excluidos_subarboles", self.oi)
        self.assertIn("subarboles_vetados_salvo_mapeo_explicito", self.oi)
        self.assertEqual(
            self.oi["sensibles"]["interseccion_cero"],
            ["Human face", "Human head", "Vehicle registration plate"],
        )


if __name__ == "__main__":
    unittest.main()
