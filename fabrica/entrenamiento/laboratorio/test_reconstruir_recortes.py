"""Verifica que la reconstrucción local se pare ante una discrepancia de bytes."""
from io import BytesIO
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from reconstruir_recortes import firma, guardar, huella, reconstruir_imagen, ya_verificado


class Reconstruccion(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
