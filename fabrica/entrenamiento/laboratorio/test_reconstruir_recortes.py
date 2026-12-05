"""Verifica que la reconstrucción local se pare ante una discrepancia de bytes."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from reconstruir_recortes import firma, guardar, huella, reconstruir_imagen, reintentar, ya_verificado
from red_segura import RedNoAutorizada
from regenerar import PARCIAL, cargar_parcial, preparar_disponibles, regenerar, ruta_recorte
from receta import leer_json


class Reconstruccion(unittest.TestCase):
    def test_reintenta_fallo_transitorio_y_respeta_denegaciones(self):
        con_fallo = Mock(side_effect=[RedNoAutorizada("HTTP 503 en https://ejemplo.test/"), b"valido"])
        con_denegacion = Mock(side_effect=RedNoAutorizada("HTTP 403 en https://ejemplo.test/"))
        with patch("reconstruir_recortes.time.sleep") as pausa:
            self.assertEqual(reintentar(con_fallo), b"valido")
            self.assertEqual(con_fallo.call_count, 2)
            pausa.assert_called_once_with(5)
            with self.assertRaises(RedNoAutorizada):
                reintentar(con_denegacion)
            self.assertEqual(con_denegacion.call_count, 1)
            pausa.assert_called_once()

    def test_checkpoint_exactamente_reutilizable_y_vinculado_al_entorno(self):
        filas = [{"id": f"s1/o1/{i}.png", "conjunto": "core50", "sha256": firma(bytes([i]))} for i in (1, 2, 3, 4)]
        registro = {"manifiesto.jsonl": "a" * 64}

        def extraer(entradas, lote):
            self.assertEqual(lote, 1)
            return np.full((1, 384), entradas[0].read()[0], dtype=np.float32)

        with tempfile.TemporaryDirectory() as temporal:
            carpeta = Path(temporal)
            recortes = carpeta / "recortes"
            for f, i in zip(filas[:2], (1, 2), strict=True):
                guardar(ruta_recorte(recortes, f), bytes([i]), f)
            extractor = Mock(side_effect=extraer)
            with patch("reproducir_f1.Extractor", return_value=extractor):
                self.assertEqual(preparar_disponibles(carpeta, recortes, filas, registro, 100_000), 2)
                self.assertEqual(extractor.call_count, 2)
                meta = leer_json(carpeta / PARCIAL / "checkpoint.json")
                self.assertEqual(cargar_parcial(carpeta, filas, {**meta["identidad"], "lote": 8}), ({}, None))
                guardar(ruta_recorte(recortes, filas[2]), b"\x03", filas[2])
                self.assertEqual(preparar_disponibles(carpeta, recortes, filas, registro, 100_000), 3)
                self.assertEqual(extractor.call_count, 3)
                self.assertEqual(len(cargar_parcial(carpeta, filas, meta["identidad"])[0]), 3)
                self.assertTrue((carpeta / PARCIAL / "checkpoint.json").is_file())
                guardar(ruta_recorte(recortes, filas[3]), b"\x04", filas[3])
                ruta_recorte(recortes, filas[0]).write_bytes(b"alterado")
                with self.assertRaises(ValueError):
                    regenerar(carpeta, recortes, filas, registro, 100_000)
                guardar(ruta_recorte(recortes, filas[0]), b"\x01", filas[0])
                regenerar(carpeta, recortes, filas, registro, 100_000)
            self.assertEqual(extractor.call_count, 4)
            x = np.load(carpeta / "regenerado/vectores.npy", allow_pickle=False)
            np.testing.assert_array_equal(x, np.repeat(np.arange(1, 5)[:, None], 384, axis=1))
            self.assertEqual(leer_json(carpeta / "regenerado/regeneracion.json")["cls_reutilizados"], 3)

    def test_hash_original_dhash_y_png_son_obligatorios(self):
        im = Image.new("RGB", (20, 16), (13, 42, 18))
        im.paste((50, 60, 200), (0, 0, 9, 10))
        with BytesIO() as salida:
            im.save(salida, format="JPEG")
            datos = salida.getvalue()
        with Image.open(BytesIO(datos)) as decodificada, BytesIO() as salida:
            dhash = huella(decodificada)
            decodificada.crop((2, 4, 18, 12)).save(salida, format="PNG")
            png = salida.getvalue()
        fila = {"id": "fixture#0", "sha256_original": firma(datos), "dhash": dhash, "sha256": firma(png),
                "fuente": "openimages-v7-train", "particiones_version": "2.0", "caja": [.1, .9, .25, .75]}

        with tempfile.TemporaryDirectory() as temporal:
            destino = Path(temporal) / "recorte.png"
            self.assertFalse(ya_verificado(destino, fila))
            for campo in ("sha256_original", "sha256", "dhash"):
                with self.subTest(campo=campo), self.assertRaises(ValueError):
                    reconstruir_imagen(datos, "fixture", [({**fila, campo: "0" * len(fila[campo])}, destino)])
            self.assertFalse(destino.exists())
            for recorte in reconstruir_imagen(datos, "fixture", [(fila, destino)]):
                guardar(*recorte)
            self.assertTrue(ya_verificado(destino, fila))
            self.assertEqual(destino.read_bytes(), png)
            destino.write_bytes(b"alterado")
            with self.assertRaises(ValueError):
                ya_verificado(destino, fila)

    def test_t1b_reproduce_el_dhash_calculado_despues_de_convertir_a_rgb(self):
        im = Image.new("CMYK", (16, 16), (12, 35, 40, 65))
        with BytesIO() as salida:
            im.save(salida, format="JPEG")
            datos = salida.getvalue()
        with Image.open(BytesIO(datos)) as decodificada, BytesIO() as salida:
            decodificada.convert("RGB").save(salida, format="PNG")
            png = salida.getvalue()
        fila = {"id": "fixture#0", "sha256_original": firma(datos), "dhash": "1" * 16,
                "sha256": firma(png), "fuente": "openimages-v7-train",
                "particiones_version": "2.0", "caja": [0, 1, 0, 1]}
        with tempfile.TemporaryDirectory() as temporal:
            destino = Path(temporal) / "recorte.png"
            with patch("reconstruir_recortes.huella", side_effect=lambda imagen: "1" * 16 if imagen.mode == "RGB" else "2" * 16):
                [(ruta, regenerado, _)] = reconstruir_imagen(datos, "fixture", [(fila, destino)])
            self.assertEqual((ruta, regenerado), (destino, png))


if __name__ == "__main__":
    unittest.main()
