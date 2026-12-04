"""Pruebas de planificación estratificada por diversidad y gestión de conjuntos (B1 + B4, sin red)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import conjuntos  # noqa: E402
import planificador  # noqa: E402
import sellado  # noqa: E402


class PruebasPlanificadorYConjuntos(unittest.TestCase):
    def setUp(self) -> None:
        self.mapeo = json.loads((RAIZ / "fabrica/datos/openimages-v7/taxonomia.json").read_text(encoding="utf-8"))
        self.mid_taza = self.mapeo["clases_detalle"]["taza"][0]["mid"]
        self.mid_libro = self.mapeo["clases_detalle"]["libro"][0]["mid"]
        self.mid_rostro = self.mapeo["sensibles"]["mids"]["Human face"]
        self.jerarquia = {"LabelName": "/m/root", "Subcategory": [{"LabelName": self.mid_rostro}]}

    def test_particionamiento_determinista_y_veto_test(self) -> None:
        with self.assertRaises(PermissionError):
            planificador.asignar_particion("test", "abc123")
        self.assertEqual(planificador.asignar_particion("train", "abc123"), "entrenamiento")

        # Distribución aproximada 50/25/25 y 100 % determinista sobre 2000 IDs sintéticos.
        conteos = {"calibracion": 0, "desarrollo": 0, "piloto_maestros": 0}
        for i in range(2000):
            img_id = f"{i:016x}"
            p1 = planificador.asignar_particion_validation(img_id)
            p2 = planificador.asignar_particion_validation(img_id)
            self.assertEqual(p1, p2)
            conteos[p1] += 1
        self.assertGreater(conteos["calibracion"], 900)
        self.assertGreater(conteos["desarrollo"], 420)
        self.assertGreater(conteos["piloto_maestros"], 420)

    def test_diversidad_evita_concentracion_autor_e_instancia(self) -> None:
        # 20 imágenes del mismo autor (autor_monopolio) + 6 de autores distintos en cubetas variadas.
        candidatos = []
        for i in range(20):
            candidatos.append(
                {
                    "conjunto": "openimages-v7",
                    "id": f"mono_{i:03d}",
                    "particion": "entrenamiento",
                    "particion_origen": "train",
                    "clase": "taza",
                    "licencia": "CC-BY-2.0",
                    "licencia_url": "https://creativecommons.org/licenses/by/2.0/",
                    "autor": "autor_monopolio",
                    "objeto": "obj_repetido" if i < 10 else f"obj_{i}",
                    "url_origen": "",
                    "original_md5": "",
                    "bytes_estimados": 100_000,
                    "rotacion": 0.0,
                    "tiene_cajas_sensibles": False,
                    "diversidad_principal": {"escala": "medio", "aspecto": "cuadrado", "oclusion": "libre", "truncado": "completo", "clave": "medio|cuadrado|libre"},
                    "recortes": [{"clase": "taza", "mid_oi": self.mid_taza, "caja": [0.1, 0.1, 0.3, 0.3], "area": 0.09}],
                }
            )
        cubetas = ["pequeno|vertical|libre", "medio|horizontal|ocluido", "grande|cuadrado|libre"]
        for i in range(6):
            clave = cubetas[i % len(cubetas)]
            candidatos.append(
                {
                    "conjunto": "openimages-v7",
                    "id": f"div_{i:03d}",
                    "particion": "entrenamiento",
                    "particion_origen": "train",
                    "clase": "taza",
                    "licencia": "CC-BY-2.0",
                    "licencia_url": "https://creativecommons.org/licenses/by/2.0/",
                    "autor": f"autor_unico_{i}",
                    "objeto": f"obj_div_{i}",
                    "url_origen": "",
                    "original_md5": "",
                    "bytes_estimados": 100_000,
                    "rotacion": 0.0,
                    "tiene_cajas_sensibles": False,
                    "diversidad_principal": {"clave": clave},
                    "recortes": [{"clase": "taza", "mid_oi": self.mid_taza, "caja": [0.1, 0.1, 0.3, 0.3], "area": 0.09}],
                }
            )
        sel, stats = planificador.seleccionar_estratificado_clase(
            candidatos, objetivo_imagenes=10, semilla=17, max_por_autor=2, max_por_instancia=1
        )
        # Con max_por_autor=2, autor_monopolio aporta como máximo 2 imágenes -> total 2 + 6 = 8 (déficit 2).
        self.assertEqual(len(sel), 8)
        self.assertEqual(stats["deficit"], 2)
        self.assertGreaterEqual(stats["cubetas_cubiertas"], 4)
        self.assertGreater(stats["entropia_diversidad"], 0.8)
        n_mono = sum(1 for x in sel if x["autor"] == "autor_monopolio")
        self.assertLessEqual(n_mono, 2)

    def test_disponibilidad_y_plan_descarga_previo_a_transferencia(self) -> None:
        cajas: dict[str, list[dict]] = {}
        meta: dict[str, dict] = {}
        # Genera 80 imágenes válidas en validation (repartidas deterministamente en cal/dev/piloto)
        # más 1 con caja sensible inválida, 1 con rotación 90 y 1 sellada.
        for i in range(80):
            img_id = f"val{i:013x}"
            mid = self.mid_taza if i < 60 else self.mid_libro
            w = 0.15 if i % 3 == 0 else (0.35 if i % 3 == 1 else 0.55)
            h = 0.25 if i % 2 == 0 else 0.45
            cajas[img_id] = [
                {
                    "ImageID": img_id, "LabelName": mid, "Confidence": "1",
                    "XMin": "0.10", "XMax": f"{0.10 + w:.4f}",
                    "YMin": "0.10", "YMax": f"{0.10 + h:.4f}",
                    "IsOccluded": str(i % 2), "IsTruncated": "0", "IsGroupOf": "0", "IsDepiction": "0",
                }
            ]
            meta[img_id] = {
                "License": "https://creativecommons.org/licenses/by/2.0/",
                "Author": f"Fotografo_{i % 25}",
                "OriginalLandingURL": f"https://flickr.com/{i}",
                "OriginalMD5": "abc",
                "OriginalSize": "180000",
                "Rotation": "0.0",
            }
        # Caso adverso: caja sensible inválida debe descartar imagen entera.
        cajas["img_sens_bad"] = [
            {"ImageID": "img_sens_bad", "LabelName": self.mid_taza, "Confidence": "1", "XMin": "0.1", "XMax": "0.4", "YMin": "0.1", "YMax": "0.4", "IsGroupOf": "0", "IsDepiction": "0"},
            {"ImageID": "img_sens_bad", "LabelName": self.mid_rostro, "Confidence": "1", "XMin": "0.8", "XMax": "0.2", "YMin": "0.1", "YMax": "0.4", "IsGroupOf": "0", "IsDepiction": "0"},
        ]
        meta["img_sens_bad"] = {
            "License": "https://creativecommons.org/licenses/by/2.0/", "Author": "A", "Rotation": "0.0", "OriginalSize": "100000",
        }
        cajas["img_rot90"] = [
            {"ImageID": "img_rot90", "LabelName": self.mid_taza, "Confidence": "1", "XMin": "0.1", "XMax": "0.4", "YMin": "0.1", "YMax": "0.4", "IsGroupOf": "0", "IsDepiction": "0"},
        ]
        meta["img_rot90"] = {
            "License": "https://creativecommons.org/licenses/by/2.0/", "Author": "A", "Rotation": "90.0", "OriginalSize": "100000",
        }

        cands, disp = planificador.analizar_disponibilidad(
            cajas, meta, self.mapeo, self.jerarquia, origen_particion="validation"
        )
        self.assertEqual(disp["descartes"]["imagenes_caja_sensible_invalida"], 1)
        self.assertEqual(disp["descartes"]["imagenes_rotacion_no_verificada"], 1)

        plan = planificador.generar_plan_descarga(
            cands,
            {"calibracion": 15, "desarrollo": 10, "piloto_maestros": 10},
            semilla=42,
            fase_objetivo="F0",
        )
        self.assertEqual(plan["resumen"]["solapes_entre_particiones"], 0)
        self.assertEqual(plan["resumen"]["fugas_sellados"], 0)
        self.assertTrue(plan["resumen"]["cabe_en_presupuesto_fase"])
        self.assertGreater(plan["resumen"]["imagenes_unicas_totales"], 0)
        # libro tiene pocas imágenes -> debe figurar en clases_subrepresentadas.
        self.assertTrue(any(x["clase"] == "libro" for lista in plan["clases_subrepresentadas"].values() for x in lista))

    def test_gestion_conjuntos_disjuntos_y_bloqueo_contaminacion_piloto(self) -> None:
        filas_ok = [
            {"conjunto": "openimages-v7", "id": "id_tr_1", "sha256": "a" * 64, "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A1", "objeto": "o1", "recortes": [{"clase": "taza"}]},
            {"conjunto": "openimages-v7", "id": "id_cal_1", "sha256": "b" * 64, "particion": "calibracion", "licencia": "CC-BY-2.0", "autor": "A2", "objeto": "o2", "recortes": [{"clase": "taza"}]},
            {"conjunto": "openimages-v7", "id": "id_dev_1", "sha256": "c" * 64, "particion": "desarrollo", "licencia": "CC-BY-2.0", "autor": "A3", "objeto": "o3", "recortes": [{"clase": "taza"}]},
            {"conjunto": "openimages-v7", "id": "id_pil_1", "sha256": "d" * 64, "particion": "piloto_maestros", "licencia": "CC-BY-2.0", "autor": "A4", "objeto": "o4", "recortes": [{"clase": "taza"}]},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "conj"
            res = conjuntos.generar_conjuntos_y_informes(filas_ok, out)
            self.assertTrue(res["no_solapes_verificado"])
            self.assertEqual(res["total_filas"], 4)
            for p in ("entrenamiento", "calibracion", "desarrollo", "piloto-maestros"):
                self.assertTrue((out / f"manifiesto-{p}.jsonl").is_file())
            self.assertTrue((out / "inventario-licencias.json").is_file())
            self.assertTrue((out / "evidencia-no-solapes.json").is_file())

            # Caso adverso 1: contaminación de piloto_maestros en calibracion -> debe lanzar ValueError.
            contam = [*filas_ok, {**filas_ok[3], "particion": "calibracion"}]
            with self.assertRaises(ValueError):
                conjuntos.generar_conjuntos_y_informes(contam, Path(tmp) / "c1")

            # Caso adverso 2: misma instancia física (objeto) en train y dev -> debe lanzar ValueError.
            misma_inst = [*filas_ok, {"conjunto": "openimages-v7", "id": "id_dev_2", "sha256": "e" * 64, "particion": "desarrollo", "licencia": "CC-BY-2.0", "autor": "A5", "objeto": "o1", "recortes": [{"clase": "taza"}]}]
            with self.assertRaises(ValueError):
                conjuntos.generar_conjuntos_y_informes(misma_inst, Path(tmp) / "c2")

            # Caso adverso 3: licencia NC no permitida -> PermissionError.
            nc = [{**filas_ok[0], "licencia": "CC-BY-NC-2.0"}]
            with self.assertRaises(PermissionError):
                conjuntos.generar_conjuntos_y_informes(nc, Path(tmp) / "c3")

            # Caso adverso 4: fuga sellada -> ValueError.
            id_sellado = next(s["id"] for s in sellado.entradas() if s["conjunto"] == "openimages-v7" and "id" in s)
            fuga = [{**filas_ok[0], "id": id_sellado}]
            with self.assertRaises(ValueError):
                conjuntos.generar_conjuntos_y_informes(fuga, Path(tmp) / "c4")


if __name__ == "__main__":
    unittest.main()
