"""Pruebas de regresión, seguridad HTTP y casos adversos sin red externa para A3.1 (Open Images V7)."""
from __future__ import annotations

import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import descargar  # noqa: E402
import sellado  # noqa: E402

HOSTS_LOCAL = frozenset({"127.0.0.1"})


def _jpeg_bytes(color: tuple[int, int, int] = (80, 140, 200), tamano: tuple[int, int] = (200, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", tamano, color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


class _ServidorLocal:
    def __init__(self, manejador_cls) -> None:
        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), manejador_cls)
        self.puerto = self.servidor.server_address[1]
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    def __enter__(self) -> str:
        self.hilo.start()
        return f"http://127.0.0.1:{self.puerto}"

    def __exit__(self, *args) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()


class PruebasOpenImagesA31(unittest.TestCase):
    def test_bloqueo_particion_test_limite_y_host_s3_en_f0(self) -> None:
        with self.assertRaises(PermissionError):
            descargar.exigir_condiciones_openimages("test", 10)
        with self.assertRaises(ValueError):
            descargar.exigir_condiciones_openimages("train", 201)
        with self.assertRaises(PermissionError):
            descargar.validar_host_autorizado("https://open-images-dataset.s3.amazonaws.com/train/abc.jpg")
        self.assertEqual(
            descargar.validar_host_autorizado("https://storage.googleapis.com/openimages/v7/file.csv"),
            "storage.googleapis.com",
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            with self.assertRaises(PermissionError):
                descargar.ejecutar(p / "s", p / "m", p / "i", particion="train", limite=5)

    def test_rango_exige_206_y_content_length_acotado(self) -> None:
        class ManejadorMalRango(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/devuelve200":
                    cuerpo = b"Z" * 1024
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(cuerpo)))
                    self.end_headers()
                    self.wfile.write(cuerpo)
                elif self.path == "/exceso":
                    cuerpo = b"Z" * 500
                    self.send_response(206)
                    self.send_header("Content-Length", str(len(cuerpo)))
                    self.end_headers()
                    self.wfile.write(cuerpo)

            def log_message(self, *args):
                pass

        with _ServidorLocal(ManejadorMalRango) as base:
            pres = descargar.PresupuestoBytes(100_000)
            with self.assertRaises(descargar.ErrorHttpOpenImages) as c1:
                descargar.leer_rango_http(f"{base}/devuelve200", 0, 99, presupuesto=pres, hosts_autorizados=HOSTS_LOCAL)
            self.assertIn("200", str(c1.exception))
            self.assertEqual(pres.consumidos, 0, "Debe abortar antes de consumir bytes ante HTTP 200")

            with self.assertRaises(descargar.ErrorHttpOpenImages) as c2:
                descargar.leer_rango_http(f"{base}/exceso", 0, 99, presupuesto=pres, hosts_autorizados=HOSTS_LOCAL)
            self.assertIn("supera", str(c2.exception))

    def test_csv_imagenes_por_rangos_con_parada_temprana_y_tope(self) -> None:
        cab = "ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation\n"
        filas = [cab]
        for i in range(200):
            filas.append(
                f"id_{i:04d},train,u,land,https://creativecommons.org/licenses/by/2.0/,p,Autor{i},T,100,m,th,0.0\n"
            )
        contenido = "".join(filas).encode("utf-8")
        peticiones = {"n": 0}

        class ManejadorRango(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                peticiones["n"] += 1
                rng = self.headers.get("Range", "")
                a, b = [int(x) for x in rng.replace("bytes=", "").split("-")]
                trozo = contenido[a : b + 1]
                self.send_response(206)
                self.send_header("Content-Length", str(len(trozo)))
                self.send_header("Content-Range", f"bytes {a}-{a + len(trozo) - 1}/{len(contenido)}")
                self.end_headers()
                self.wfile.write(trozo)

            def log_message(self, *args):
                pass

        with _ServidorLocal(ManejadorRango) as base:
            # 1. Parada temprana: objetivo está en las primeras filas -> solo lee el primer bloque.
            pres1 = descargar.PresupuestoBytes(500_000)
            meta1, info1 = descargar.leer_metadatos_imagenes_por_rangos(
                f"{base}/imgs.csv",
                {"id_0002"},
                "train",
                presupuesto=pres1,
                max_bytes_csv=len(contenido),
                tam_bloque=1024,
                hosts_autorizados=HOSTS_LOCAL,
            )
            self.assertEqual(set(meta1), {"id_0002"})
            self.assertEqual(info1["parada"], "todos_encontrados")
            self.assertEqual(peticiones["n"], 1)

            # 2. Tope duro max_bytes_csv: objetivo al final del CSV no se alcanza y se respeta el límite exacto.
            pres2 = descargar.PresupuestoBytes(500_000)
            meta2, info2 = descargar.leer_metadatos_imagenes_por_rangos(
                f"{base}/imgs.csv",
                {"id_0199"},
                "train",
                presupuesto=pres2,
                max_bytes_csv=2048,
                tam_bloque=1024,
                hosts_autorizados=HOSTS_LOCAL,
            )
            self.assertEqual(meta2, {})
            self.assertEqual(info2["parada"], "tope_max_bytes_csv")
            self.assertLessEqual(info2["bytes_leidos"], 2048)

    def test_metadatos_incompletos_coordenadas_invalidas_y_privacidad_cero(self) -> None:
        mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
        mid_taza = mapeo["clases_detalle"]["taza"][0]["mid"]
        mid_rostro = mapeo["sensibles"]["mids"]["Human face"]
        mid_persona = mapeo["sensibles"]["mids"]["Person"]
        jerarquia = {
            "LabelName": "/m/root",
            "Subcategory": [{"LabelName": mid_persona}, {"LabelName": mid_rostro}],
        }
        primer_sellado = next(s["id"] for s in sellado.entradas() if s["conjunto"] == descargar.CONJUNTO and "id" in s)

        def caja(img_id, mid, x0, x1, y0, y1):
            return {
                "ImageID": img_id, "LabelName": mid, "Confidence": "1",
                "XMin": str(x0), "XMax": str(x1), "YMin": str(y0), "YMax": str(y1),
                "IsGroupOf": "0", "IsDepiction": "0",
            }

        cajas = {
            "img_sin_lic": [caja("img_sin_lic", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_sin_autor": [caja("img_sin_autor", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_nc": [caja("img_nc", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_rostro_minimo": [
                caja("img_rostro_minimo", mid_taza, 0.1, 0.5, 0.1, 0.5),
                # Rostro diminuto con solape 0.0025 << 0.1 -> A5 exige intersección cero.
                caja("img_rostro_minimo", mid_rostro, 0.48, 0.52, 0.48, 0.52),
            ],
            "img_coords_malas_y_buena": [
                caja("img_coords_malas_y_buena", mid_taza, -0.1, 0.5, 0.1, 0.4),  # fuera de [0, 1]
                caja("img_coords_malas_y_buena", mid_taza, 0.5, 0.3, 0.1, 0.4),  # invertida
                caja("img_coords_malas_y_buena", mid_taza, 0.1, 0.4, 0.1, 0.4),  # válida
            ],
            primer_sellado: [caja(primer_sellado, mid_taza, 0.1, 0.4, 0.1, 0.4)],
        }
        meta = {
            "img_sin_lic": {"License": "", "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
            "img_sin_autor": {"License": descargar.LICENCIA_CC_BY_2, "Author": "  ", "OriginalLandingURL": "u", "Rotation": "0"},
            "img_nc": {"License": "https://creativecommons.org/licenses/by-nc/2.0/", "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
            "img_rostro_minimo": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
            "img_coords_malas_y_buena": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
            primer_sellado: {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
        }

        elegidas, info = descargar.seleccionar_candidatos(
            cajas, meta, mapeo, jerarquia, particion="train", limite=10, semilla=17
        )
        self.assertEqual([e["id"] for e in elegidas], ["img_coords_malas_y_buena"])
        est = info["estadisticas_filtrado"]
        self.assertEqual(est["imagenes_sin_licencia_declarada"], 1)
        self.assertEqual(est["imagenes_sin_autor"], 1)
        self.assertEqual(est["imagenes_sin_cc_by_2"], 1)
        self.assertEqual(est["imagenes_selladas_descartadas"], 1)
        self.assertEqual(est["cajas_coordenadas_invalidas"], 2)
        self.assertEqual(info["privacidad"]["por_motivo"].get("interseccion_rostro"), 1)

    def test_flujo_completo_errores_red_topes_y_minimizacion_sin_imagen_completa(self) -> None:
        mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
        mid_taza = mapeo["clases_detalle"]["taza"][0]["mid"]
        mid_persona = mapeo["sensibles"]["mids"]["Person"]
        jer_bytes = json.dumps({"LabelName": "/m/root", "Subcategory": [{"LabelName": mid_persona}]}).encode("utf-8")
        clases_bytes = f"{mid_taza},Mug\n{mid_persona},Person\n".encode("utf-8")
        jpg_ok = _jpeg_bytes((30, 120, 210), (200, 200))

        # 5 imágenes candidatas: 1 válida con persona aparte (debe guardar SOLO recorte),
        # 1 gigante (> tope por imagen), 1 HTML (Content-Type inválido), 1 truncada (IncompleteRead),
        # 1 con corte de conexión (ConnectionResetError).
        cajas_csv = (
            "ImageID,Source,LabelName,Confidence,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,IsGroupOf,IsDepiction,IsInside\n"
            f"img_ok_sens,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_ok_sens,x,{mid_persona},1,0.70,0.95,0.10,0.90,0,0,0,0,0\n"
            f"img_gigante,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_html,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_incompleta,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_reset,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_ultima_truncada,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
        ).encode("utf-8")
        imgs_csv = (
            "ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation\n"
            "img_ok_sens,train,u,l,https://creativecommons.org/licenses/by/2.0/,p,Autor1,T,10,m,th,0\n"
            "img_gigante,train,u,l,https://creativecommons.org/licenses/by/2.0/,p,Autor2,T,10,m,th,0\n"
            "img_html,train,u,l,https://creativecommons.org/licenses/by/2.0/,p,Autor3,T,10,m,th,0\n"
            "img_incompleta,train,u,l,https://creativecommons.org/licenses/by/2.0/,p,Autor4,T,10,m,th,0\n"
            "img_reset,train,u,l,https://creativecommons.org/licenses/by/2.0/,p,Autor5,T,10,m,th,0\n"
        ).encode("utf-8")

        class ManejadorCompleto(http.server.BaseHTTPRequestHandler):
            def _servir_rango(self, payload: bytes):
                rng = self.headers.get("Range")
                if not rng:
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                a, b = [int(x) for x in rng.replace("bytes=", "").split("-")]
                trozo = payload[a : b + 1]
                self.send_response(206)
                self.send_header("Content-Length", str(len(trozo)))
                self.send_header("Content-Range", f"bytes {a}-{a + len(trozo) - 1}/{len(payload)}")
                self.end_headers()
                self.wfile.write(trozo)

            def do_GET(self):
                if self.path == "/clases.csv":
                    self._servir_rango(clases_bytes)
                elif self.path == "/jerarquia.json":
                    self._servir_rango(jer_bytes)
                elif self.path == "/cajas.csv":
                    self._servir_rango(cajas_csv)
                elif self.path == "/imgs.csv":
                    self._servir_rango(imgs_csv)
                elif self.path == "/train/img_ok_sens.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(jpg_ok)))
                    self.end_headers()
                    self.wfile.write(jpg_ok)
                elif self.path == "/train/img_gigante.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(50_000))
                    self.end_headers()
                    self.wfile.write(b"0" * 50_000)
                elif self.path == "/train/img_html.jpg":
                    html = b"<html>error</html>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html")
                    self.send_header("Content-Length", str(len(html)))
                    self.end_headers()
                    self.wfile.write(html)
                elif self.path == "/train/img_incompleta.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", "5000")
                    self.end_headers()
                    self.wfile.write(b"parcial")
                    self.close_connection = True
                elif self.path == "/train/img_reset.jpg":
                    self.connection.close()
                else:
                    self.send_response(404)
                    self.end_headers()

            def log_message(self, *args):
                pass

        with _ServidorLocal(ManejadorCompleto) as base, tempfile.TemporaryDirectory() as tmp:
            raiz_tmp = Path(tmp)
            res = descargar.ejecutar(
                raiz_tmp / "salida",
                raiz_tmp / "meta",
                raiz_tmp / "imagenes",
                particion="train",
                limite=10,
                bytes_prefijo_cajas=len(cajas_csv),
                max_bytes_imagenes_csv=len(imgs_csv),
                max_bytes_total=500_000,
                max_bytes_imagen=20_000,  # img_gigante (50 KB) debe rechazarse
                base_url_imagenes=base,
                hosts_autorizados=HOSTS_LOCAL,
                urls={
                    "clases": f"{base}/clases.csv",
                    "jerarquia": f"{base}/jerarquia.json",
                    "train_cajas": f"{base}/cajas.csv",
                    "train_imagenes": f"{base}/imgs.csv",
                },
                comprobar_sha_oficiales=False,
                solo_recortes=False,  # incluso con False, img_ok_sens tiene persona -> DEBE guardar solo recortes
            )
            self.assertEqual(res["imagenes_descargadas"], 1)
            self.assertEqual(res["imagenes_no_disponibles"], 4)
            self.assertEqual(res["fugas_sellados"], 0)
            self.assertEqual(res["errores_descarga_por_tipo"].get("tamano_imagen_excedido"), 1)
            self.assertEqual(res["errores_descarga_por_tipo"].get("content_type_invalido"), 1)
            self.assertGreaterEqual(res["imagenes_no_disponibles"], 4)

            # Minimización estricta: la imagen completa NO debe existir en disco; solo el recorte aceptado.
            self.assertFalse((raiz_tmp / "imagenes" / "train" / "img_ok_sens.jpg").exists())
            recorte_ruta = raiz_tmp / "imagenes" / "train" / "recortes" / "img_ok_sens_00.jpg"
            self.assertTrue(recorte_ruta.is_file())
            with Image.open(recorte_ruta) as im_rec:
                self.assertEqual(im_rec.size, (60, 60))

            filas = [
                json.loads(l)
                for l in (raiz_tmp / "salida" / "manifiesto.jsonl").read_text(encoding="utf-8").splitlines()
                if l.strip()
            ]
            self.assertEqual(len(filas), 1)
            self.assertEqual(filas[0]["almacenamiento"], "solo_recortes")


if __name__ == "__main__":
    unittest.main()
