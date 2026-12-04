"""Pruebas de regresión, seguridad HTTP y casos adversos sin red externa para A3.2 (Open Images V7)."""
from __future__ import annotations

import base64
import hashlib
import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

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


def _md5_b64(datos: bytes) -> str:
    return base64.b64encode(hashlib.md5(datos).digest()).decode("ascii")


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


class PruebasOpenImagesA32(unittest.TestCase):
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

    def test_topes_acotados_por_presupuesto_de_fase(self) -> None:
        diez_gb = 10 * 1024 * 1024 * 1024
        topes = descargar.resolver_topes_efectivos(
            bytes_prefijo_cajas=diez_gb,
            max_bytes_imagenes_csv=diez_gb,
            max_bytes_total=diez_gb,
            max_bytes_imagen=diez_gb,
        )
        self.assertEqual(topes["fase"], "F0")
        self.assertEqual(topes["max_bytes_total"], descargar.MAX_BYTES_TOTAL_F0)
        self.assertEqual(topes["bytes_prefijo_cajas"], descargar.MAX_BYTES_PREFIJO_CAJAS_F0)
        self.assertEqual(topes["max_bytes_imagenes_csv"], descargar.MAX_BYTES_IMAGENES_CSV_F0)
        self.assertEqual(topes["max_bytes_imagen"], descargar.MAX_BYTES_POR_IMAGEN)
        self.assertTrue(topes["topes_acotados_por_fase"])

        # Si presupuesto.json reduce max_datos_gb o marca la fase como no autorizada, debe respetarse.
        with tempfile.TemporaryDirectory() as tmp:
            p_peq = Path(tmp) / "pres_peq.json"
            p_peq.write_text(
                json.dumps(
                    {
                        "fase_actual": "F0",
                        "fases": {"F0": {"autorizada": True, "max_datos_gb": 0.05}},
                    }
                ),
                encoding="utf-8",
            )
            esperado_50mb = int(0.05 * 1024 * 1024 * 1024)
            topes_peq = descargar.resolver_topes_efectivos(
                bytes_prefijo_cajas=diez_gb,
                max_bytes_imagenes_csv=diez_gb,
                max_bytes_total=diez_gb,
                ruta_presupuesto=p_peq,
            )
            self.assertEqual(topes_peq["max_bytes_total"], esperado_50mb)
            self.assertLessEqual(topes_peq["max_bytes_imagenes_csv"], esperado_50mb)

            p_no_aut = Path(tmp) / "pres_no_aut.json"
            p_no_aut.write_text(
                json.dumps(
                    {
                        "fase_actual": "F1",
                        "fases": {"F1": {"autorizada": False, "max_datos_gb": 20}},
                    }
                ),
                encoding="utf-8",
            )
            with self.assertRaises(PermissionError):
                descargar.resolver_topes_efectivos(
                    bytes_prefijo_cajas=1024,
                    max_bytes_imagenes_csv=1024,
                    max_bytes_total=1024,
                    ruta_presupuesto=p_no_aut,
                )

    def test_redireccion_302_a_otro_host_rechazada_en_todas_las_peticiones(self) -> None:
        jpg_ok = _jpeg_bytes((120, 80, 40), (100, 100))

        class ManejadorRedirecciones(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == "/redir_externa":
                    self.send_response(302)
                    self.send_header("Location", "https://open-images-dataset.s3.amazonaws.com/train/secreto.jpg")
                    self.end_headers()
                elif self.path == "/train/img_redir.jpg":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.2:9/train/img_redir.jpg")
                    self.end_headers()
                elif self.path == "/bucle":
                    self.send_response(302)
                    self.send_header("Location", "/bucle")
                    self.end_headers()
                elif self.path == "/redir_interna":
                    self.send_response(302)
                    self.send_header("Location", "/final_ok")
                    self.end_headers()
                elif self.path == "/final_ok":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(jpg_ok)))
                    self.end_headers()
                    self.wfile.write(jpg_ok)

            def log_message(self, *args):
                pass

        with _ServidorLocal(ManejadorRedirecciones) as base, tempfile.TemporaryDirectory() as tmp:
            pres = descargar.PresupuestoBytes(500_000)
            # 1. En leer_rango_http -> PermissionError
            with self.assertRaises(PermissionError):
                descargar.leer_rango_http(
                    f"{base}/redir_externa", 0, 99, presupuesto=pres, hosts_autorizados=HOSTS_LOCAL
                )
            # 2. En descargar_archivo_acotado -> PermissionError
            with self.assertRaises(PermissionError):
                descargar.descargar_archivo_acotado(
                    f"{base}/redir_externa",
                    Path(tmp) / "out.bin",
                    presupuesto=pres,
                    max_bytes=10_000,
                    hosts_autorizados=HOSTS_LOCAL,
                )
            # 3. En descargar_una_imagen -> PermissionError (NO se traga como OSError ni se reintenta)
            entrada = {
                "conjunto": descargar.CONJUNTO,
                "id": "img_redir",
                "particion": "train",
                "tiene_cajas_sensibles": False,
                "recortes": [{"clase": "taza", "mid_oi": "/m/02jvh9", "caja": [0.1, 0.1, 0.4, 0.4]}],
            }
            with self.assertRaises(PermissionError):
                descargar.descargar_una_imagen(
                    entrada,
                    Path(tmp) / "imgs",
                    base_url_imagenes=base,
                    presupuesto=pres,
                    hosts_autorizados=HOSTS_LOCAL,
                )
            # 4. Bucle de redirecciones -> ErrorHttpOpenImages
            with self.assertRaises(descargar.ErrorHttpOpenImages):
                descargar.descargar_archivo_acotado(
                    f"{base}/bucle",
                    Path(tmp) / "bucle.bin",
                    presupuesto=pres,
                    max_bytes=10_000,
                    hosts_autorizados=HOSTS_LOCAL,
                )
            # 5. Redirección dentro del mismo host autorizado sí se permite
            destino_ok = descargar.descargar_archivo_acotado(
                f"{base}/redir_interna",
                Path(tmp) / "ok.jpg",
                presupuesto=pres,
                max_bytes=50_000,
                hosts_autorizados=HOSTS_LOCAL,
            )
            self.assertEqual(destino_ok.read_bytes(), jpg_ok)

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
                f"id_{i:04d},train,u,land,https://creativecommons.org/licenses/by/2.0/,p,Autor{i},T,100,md5_{i},th,0.0\n"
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
            self.assertEqual(meta1["id_0002"]["OriginalMD5"], "md5_2")
            self.assertEqual(info1["parada"], "todos_encontrados")
            self.assertEqual(peticiones["n"], 1)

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

    def test_caja_sensible_invalida_descarta_imagen_entera_y_rotacion_estricta(self) -> None:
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
            "img_rot_90": [caja("img_rot_90", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_rot_vacia": [caja("img_rot_vacia", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_rot_nan": [caja("img_rot_nan", mid_taza, 0.1, 0.4, 0.1, 0.4)],
            "img_sensible_invalida": [
                # Objeto válido pero caja de rostro con coordenadas invertidas -> DEBE descartar la imagen entera.
                caja("img_sensible_invalida", mid_taza, 0.1, 0.4, 0.1, 0.4),
                caja("img_sensible_invalida", mid_rostro, 0.8, 0.2, 0.1, 0.4),
            ],
            "img_rostro_minimo": [
                caja("img_rostro_minimo", mid_taza, 0.1, 0.5, 0.1, 0.5),
                caja("img_rostro_minimo", mid_rostro, 0.48, 0.52, 0.48, 0.52),
            ],
            "img_coords_malas_y_buena": [
                caja("img_coords_malas_y_buena", mid_taza, -0.1, 0.5, 0.1, 0.4),
                caja("img_coords_malas_y_buena", mid_taza, 0.5, 0.3, 0.1, 0.4),
                caja("img_coords_malas_y_buena", mid_taza, 0.1, 0.4, 0.1, 0.4),
            ],
            primer_sellado: [caja(primer_sellado, mid_taza, 0.1, 0.4, 0.1, 0.4)],
        }
        meta = {
            "img_sin_lic": {"License": "", "Author": "A", "OriginalLandingURL": "u", "Rotation": "0.0"},
            "img_sin_autor": {"License": descargar.LICENCIA_CC_BY_2, "Author": "  ", "OriginalLandingURL": "u", "Rotation": "0.0"},
            "img_nc": {"License": "https://creativecommons.org/licenses/by-nc/2.0/", "Author": "A", "OriginalLandingURL": "u", "Rotation": "0.0"},
            "img_rot_90": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "90.0"},
            "img_rot_vacia": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": ""},
            "img_rot_nan": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "nan"},
            "img_sensible_invalida": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0"},
            "img_rostro_minimo": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0.0"},
            "img_coords_malas_y_buena": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0.0"},
            primer_sellado: {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0.0"},
        }

        elegidas, info = descargar.seleccionar_candidatos(
            cajas, meta, mapeo, jerarquia, particion="train", limite=10, semilla=17
        )
        self.assertEqual([e["id"] for e in elegidas], ["img_coords_malas_y_buena"])
        self.assertEqual(elegidas[0]["rotacion"], 0.0)
        self.assertTrue(elegidas[0]["rotacion_verificada"])
        est = info["estadisticas_filtrado"]
        self.assertEqual(est["imagenes_sin_licencia_declarada"], 1)
        self.assertEqual(est["imagenes_sin_autor"], 1)
        self.assertEqual(est["imagenes_sin_cc_by_2"], 1)
        self.assertEqual(est["imagenes_rotacion_no_verificada"], 3)
        self.assertEqual(est["imagenes_caja_sensible_invalida"], 1)
        self.assertEqual(est["imagenes_selladas_descartadas"], 1)
        self.assertEqual(est["cajas_coordenadas_invalidas"], 3)
        self.assertEqual(info["privacidad"]["por_motivo"].get("interseccion_rostro"), 1)

    def test_escritura_transaccional_sin_recortes_huerfanos_ante_fallo(self) -> None:
        jpg_ok = _jpeg_bytes((20, 160, 90), (200, 200))
        md5_ok = _md5_b64(jpg_ok)

        class ManejadorImagen(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(jpg_ok)))
                self.end_headers()
                self.wfile.write(jpg_ok)

            def log_message(self, *args):
                pass

        entrada = {
            "conjunto": descargar.CONJUNTO,
            "id": "img_fallo_k1",
            "particion": "train",
            "original_md5": md5_ok,
            "tiene_cajas_sensibles": True,
            "recortes": [
                {"clase": "taza", "mid_oi": "/m/02jvh9", "caja": [0.1, 0.1, 0.3, 0.3]},
                {"clase": "libro", "mid_oi": "/m/0bt_c3", "caja": [0.5, 0.1, 0.3, 0.3]},
            ],
        }
        guardar_real = descargar._guardar_recorte_jpeg
        llamadas = {"n": 0}

        def guardar_con_fallo_en_segundo(im, ruta):
            llamadas["n"] += 1
            if llamadas["n"] == 2:
                raise OSError("disco lleno simulado en recorte k=1")
            return guardar_real(im, ruta)

        with _ServidorLocal(ManejadorImagen) as base, tempfile.TemporaryDirectory() as tmp:
            dir_img = Path(tmp) / "imagenes"
            pres = descargar.PresupuestoBytes(500_000)
            with mock.patch.object(descargar, "_guardar_recorte_jpeg", side_effect=guardar_con_fallo_en_segundo):
                fila, err = descargar.descargar_una_imagen(
                    entrada,
                    dir_img,
                    base_url_imagenes=base,
                    presupuesto=pres,
                    hosts_autorizados=HOSTS_LOCAL,
                    solo_recortes=True,
                )
            self.assertIsNone(fila)
            self.assertEqual(err, "imagen_corrupta")
            dir_rec = dir_img / "train" / "recortes"
            restantes = list(dir_rec.rglob("*")) if dir_rec.exists() else []
            self.assertEqual(restantes, [], f"No deben quedar recortes ni temporales huérfanos: {restantes}")

    def test_flujo_completo_sha_original_md5_errores_red_y_minimizacion(self) -> None:
        mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
        mid_taza = mapeo["clases_detalle"]["taza"][0]["mid"]
        mid_persona = mapeo["sensibles"]["mids"]["Person"]
        jer_bytes = json.dumps({"LabelName": "/m/root", "Subcategory": [{"LabelName": mid_persona}]}).encode("utf-8")
        clases_bytes = f"{mid_taza},Mug\n{mid_persona},Person\n".encode("utf-8")
        jpg_ok = _jpeg_bytes((30, 120, 210), (200, 200))
        sha_jpg_ok = hashlib.sha256(jpg_ok).hexdigest()
        md5_jpg_ok = _md5_b64(jpg_ok)
        md5_malo = _md5_b64(b"contenido diferente")

        cajas_csv = (
            "ImageID,Source,LabelName,Confidence,XMin,XMax,YMin,YMax,IsOccluded,IsTruncated,IsGroupOf,IsDepiction,IsInside\n"
            f"img_ok_sens,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_ok_sens,x,{mid_persona},1,0.70,0.95,0.10,0.90,0,0,0,0,0\n"
            f"img_reescalada,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_md5_malo,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_gigante,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_html,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_incompleta,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_reset,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
            f"img_ultima_truncada,x,{mid_taza},1,0.10,0.40,0.10,0.40,0,0,0,0,0\n"
        ).encode("utf-8")
        imgs_csv = (
            "ImageID,Subset,OriginalURL,OriginalLandingURL,License,AuthorProfileURL,Author,Title,OriginalSize,OriginalMD5,Thumbnail300KURL,Rotation\n"
            f"img_ok_sens,train,u,l,https://creativecommons.org/licenses/by/2.0/,p1,Autor1,T,{len(jpg_ok)},{md5_jpg_ok},th,0.0\n"
            f"img_reescalada,train,u,l,https://creativecommons.org/licenses/by/2.0/,p1r,Autor1r,T,{len(jpg_ok) + 9999},{md5_malo},th,0.0\n"
            f"img_md5_malo,train,u,l,https://creativecommons.org/licenses/by/2.0/,p1b,Autor1b,T,{len(jpg_ok)},{md5_malo},th,0.0\n"
            "img_gigante,train,u,l,https://creativecommons.org/licenses/by/2.0/,p2,Autor2,T,10,,th,0.0\n"
            "img_html,train,u,l,https://creativecommons.org/licenses/by/2.0/,p3,Autor3,T,10,,th,0.0\n"
            "img_incompleta,train,u,l,https://creativecommons.org/licenses/by/2.0/,p4,Autor4,T,10,,th,0.0\n"
            "img_reset,train,u,l,https://creativecommons.org/licenses/by/2.0/,p5,Autor5,T,10,,th,0.0\n"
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
                elif self.path in ("/train/img_ok_sens.jpg", "/train/img_reescalada.jpg", "/train/img_md5_malo.jpg"):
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
                max_bytes_imagen=20_000,
                base_url_imagenes=base,
                hosts_autorizados=HOSTS_LOCAL,
                urls={
                    "clases": f"{base}/clases.csv",
                    "jerarquia": f"{base}/jerarquia.json",
                    "train_cajas": f"{base}/cajas.csv",
                    "train_imagenes": f"{base}/imgs.csv",
                },
                comprobar_sha_oficiales=False,
                solo_recortes=False,
            )
            self.assertEqual(res["imagenes_descargadas"], 2)
            self.assertEqual(res["imagenes_no_disponibles"], 5)
            self.assertEqual(res["fugas_sellados"], 0)
            self.assertEqual(res["errores_descarga_por_tipo"].get("md5_original_invalido"), 1)
            self.assertEqual(res["errores_descarga_por_tipo"].get("tamano_imagen_excedido"), 1)
            self.assertEqual(res["errores_descarga_por_tipo"].get("content_type_invalido"), 1)

            # Minimización estricta y limpieza de MD5 inválido:
            self.assertFalse((raiz_tmp / "imagenes" / "train" / "img_ok_sens.jpg").exists())
            self.assertFalse((raiz_tmp / "imagenes" / "train" / "recortes" / "img_md5_malo_00.jpg").exists())
            recorte_ruta = raiz_tmp / "imagenes" / "train" / "recortes" / "img_ok_sens_00.jpg"
            self.assertTrue(recorte_ruta.is_file())
            with Image.open(recorte_ruta) as im_rec:
                self.assertEqual(im_rec.size, (60, 60))

            filas = {
                f["id"]: f
                for f in (
                    json.loads(l)
                    for l in (raiz_tmp / "salida" / "manifiesto.jsonl").read_text(encoding="utf-8").splitlines()
                    if l.strip()
                )
            }
            self.assertEqual(set(filas), {"img_ok_sens", "img_reescalada"})
            fila = filas["img_ok_sens"]
            self.assertEqual(fila["almacenamiento"], "solo_recortes")
            self.assertEqual(fila["sha256_original"], sha_jpg_ok)
            self.assertEqual(fila["sha256"], sha_jpg_ok)
            self.assertTrue(fila["md5_aplicable"])
            self.assertTrue(fila["md5_original_verificado"])
            self.assertEqual(fila["bytes_original"], len(jpg_ok))
            self.assertEqual(len(fila["dhash"]), 16)
            self.assertNotEqual(fila["recortes"][0]["sha256"], sha_jpg_ok)

            # Copia reescalada (len != OriginalSize): aceptada con md5_aplicable=False y sha256_original intacto.
            fila_r = filas["img_reescalada"]
            self.assertFalse(fila_r["md5_aplicable"])
            self.assertFalse(fila_r["md5_original_verificado"])
            self.assertEqual(fila_r["sha256_original"], sha_jpg_ok)
            self.assertEqual(len(fila_r["dhash"]), 16)


if __name__ == "__main__":
    unittest.main()
