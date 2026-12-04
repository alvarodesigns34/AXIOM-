"""Pruebas industriales de calidad, reanudación y casos adversos del pipeline (B2 + B3 + F1-D2 + Hito D)."""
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

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
import core50_f1  # noqa: E402
import deduplicar  # noqa: E402
import motor  # noqa: E402
import privacidad  # noqa: E402

HOSTS_LOCAL = frozenset({"127.0.0.1"})


def _img_patron(seed: int, tamano: tuple[int, int] = (160, 160)) -> bytes:
    """Genera una imagen JPEG determinista con gradiente distinto según seed (dHash distintos)."""
    rng = np.random.default_rng(seed)
    base = rng.integers(0, 256, size=(tamano[1], tamano[0], 3), dtype=np.uint8)
    buf = io.BytesIO()
    Image.fromarray(base, mode="RGB").save(buf, format="JPEG", quality=92)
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


class PruebasPipelineIndustrial(unittest.TestCase):
    def test_ejecucion_desde_cero_interrupcion_y_reanudacion(self) -> None:
        img1 = _img_patron(101)
        img2 = _img_patron(202)
        peticiones = {"n": 0}

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                peticiones["n"] += 1
                data = img1 if self.path == "/i1.jpg" else img2
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        def vectorizador_sintetico(rutas: list[Path]):
            vecs = np.zeros((len(rutas), 384), dtype=np.float32)
            for idx in range(len(rutas)):
                vecs[idx, idx % 384] = 1.0
                vecs[idx, (idx + 7) % 384] = 0.5
            return vecs, "dinov2s-q8-cls-v1", "dinov2s-q8@1.0.0"

        with _ServidorLocal(Manejador) as base, tempfile.TemporaryDirectory() as tmp:
            entradas = [
                {
                    "conjunto": "openimages-v7",
                    "id": "img_tr_001",
                    "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor1",
                    "rotacion": "0.0",
                    "original_md5": _md5_b64(img1),
                    "url_descarga": f"{base}/i1.jpg",
                    "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7",
                    "id": "img_dev_001",
                    "particion": "desarrollo",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor2",
                    "rotacion": "0.0",
                    "original_md5": _md5_b64(img2),
                    "url_descarga": f"{base}/i2.jpg",
                    "cajas_sensibles": [],
                    "recortes": [{"clase": "libro", "caja": [0.2, 0.2, 0.5, 0.5]}],
                },
            ]
            trabajo = Path(tmp) / "run1"
            pipe1 = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, vectorizador=vectorizador_sintetico
            )
            # 1. Interrupción simulada en la etapa 'privacidad' (etapas 1-5 ya guardadas).
            with self.assertRaises(RuntimeError):
                pipe1.ejecutar(entradas, fallar_en_etapa="privacidad")
            peticiones_antes = peticiones["n"]
            self.assertEqual(peticiones_antes, 2)

            # 2. Reanudación limpia con nueva instancia de PipelineDatos: NO repite etapas 1-5 ni descarga.
            pipe2 = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, vectorizador=vectorizador_sintetico
            )
            res = pipe2.ejecutar(entradas)
            self.assertEqual(peticiones["n"], peticiones_antes, "Al reanudar no debe repetir descargas ya confirmadas")
            self.assertEqual(
                res["etapas_reutilizadas"],
                ["metadatos", "licencias", "seleccion", "descarga", "verificacion"],
            )
            self.assertEqual(
                res["etapas_ejecutadas"],
                ["privacidad", "recorte", "deduplicacion", "normalizacion", "manifiesto", "vectorizacion"],
            )
            self.assertEqual(res["etapas"]["vectorizacion"]["vectorizadas"], 2)
            self.assertTrue((trabajo / "salida" / "vectores.json").is_file())
            self.assertTrue((trabajo / "salida" / "manifiesto-entrenamiento.jsonl").is_file())
            self.assertTrue((trabajo / "salida" / "manifiesto-desarrollo.jsonl").is_file())

    def test_cache_corrupta_y_manifiesto_truncado(self) -> None:
        img1 = _img_patron(303)
        peticiones = {"n": 0}

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                peticiones["n"] += 1
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(img1)))
                self.end_headers()
                self.wfile.write(img1)

            def log_message(self, *args):
                pass

        with _ServidorLocal(Manejador) as base, tempfile.TemporaryDirectory() as tmp:
            # 1. Detección de manifiesto JSONL truncado / corrupto.
            truncado = Path(tmp) / "truncado.jsonl"
            truncado.write_text('{"id": "x"}', encoding="utf-8")  # sin \n final
            with self.assertRaises(motor.ErrorIntegridadPipeline):
                motor.leer_jsonl_verificado(truncado)

            corrupto = Path(tmp) / "corrupto.jsonl"
            corrupto.write_text('{"id": "x"\n', encoding="utf-8")
            with self.assertRaises(motor.ErrorIntegridadPipeline):
                motor.leer_jsonl_verificado(corrupto)

            # 2. Caché corrupta detectada por SHA-256 y reemplazada automáticamente al re-ejecutar descarga.
            trabajo = Path(tmp) / "cache_test"
            entradas = [
                {
                    "conjunto": "openimages-v7",
                    "id": "img_c1",
                    "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor1",
                    "rotacion": "0.0",
                    "original_md5": _md5_b64(img1),
                    "url_descarga": f"{base}/c1.jpg",
                    "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                }
            ]
            pipe = motor.PipelineDatos(trabajo, hosts_autorizados=HOSTS_LOCAL)
            pipe.ejecutar(entradas, etapas=("metadatos", "licencias", "seleccion", "descarga"))
            self.assertEqual(peticiones["n"], 1)

            # Corrompemos el archivo en caché y borramos el checkpoint de etapa_04 para forzar re-ejecución.
            archivo_cache = trabajo / "cache" / "entrenamiento_img_c1.bin"
            archivo_cache.write_bytes(b"CORRUPTO_12345")
            (trabajo / "etapa_04_descarga.jsonl").unlink()

            pipe2 = motor.PipelineDatos(trabajo, hosts_autorizados=HOSTS_LOCAL)
            res = pipe2.ejecutar(entradas, etapas=("metadatos", "licencias", "seleccion", "descarga", "verificacion"))
            self.assertEqual(peticiones["n"], 2, "Debe re-descargar el archivo corrupto de la caché")
            self.assertEqual(res["etapas"]["descarga"]["cache_corruptas_recuperadas"], 1)
            self.assertEqual(res["etapas"]["verificacion"]["verificadas"], 1)

    def test_adversos_parcial_anotacion_segunda_opinion_duplicados_y_espacios(self) -> None:
        img_a = _img_patron(401)
        img_b = _img_patron(402)
        img_c = _img_patron(403)
        # img_a_casi: casi idéntica a img_a dentro del recorte (SHA-256 de recorte distinto, dHash64 <= 6)
        im_a = Image.open(io.BytesIO(img_a)).copy()
        r0, g0, b0 = im_a.getpixel((30, 30))
        im_a.putpixel((30, 30), ((r0 + 25) % 256, g0, b0))
        buf_casi = io.BytesIO()
        im_a.save(buf_casi, format="JPEG", quality=85)
        img_a_casi = buf_casi.getvalue()

        # Huella perceptual sellada simulada (igual al recorte de img_c, LANCZOS 9x8 como F1-K5)
        sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
        import huellas
        im_c = Image.open(io.BytesIO(img_c))
        rec_c = im_c.crop((16, 16, 80, 80)).convert("RGB")
        dhash_sellado = huellas.dhash(rec_c)

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                mapa = {
                    "/a.jpg": img_a,
                    "/a_dup.jpg": img_a,
                    "/a_casi.jpg": img_a_casi,
                    "/b_placa.jpg": img_b,
                    "/c_phash_sel.jpg": img_c,
                }
                if self.path == "/parcial.jpg":
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", "5000")
                    self.end_headers()
                    self.wfile.write(b"corto")
                    self.close_connection = True
                    return
                data = mapa[self.path]
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        # Segunda opinión local simulada (OWLv2 F1): detecta matrícula sobre img_b aunque no haya caja humana.
        def detector_owlv2_simulado(im: Image.Image, fila: dict):
            if fila["id"] == "img_b_placa":
                return [privacidad.DeteccionMaestro(caja=(0.15, 0.15, 0.1, 0.1), etiqueta="license plate", puntuacion=0.6)]
            return []

        with _ServidorLocal(Manejador) as base, tempfile.TemporaryDirectory() as tmp:
            entradas = [
                {"malformed": True},  # entrada inválida
                {
                    "conjunto": "openimages-v7", "id": "img_rot90", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "90.0",
                    "url_descarga": f"{base}/a.jpg", "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_parcial", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "0.0",
                    "url_descarga": f"{base}/parcial.jpg", "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_sens_invalida", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "0.0",
                    "url_descarga": f"{base}/a.jpg",
                    "cajas_sensibles": [{"caja": [0.8, 0.8, 0.5, 0.5], "tipo": "rostro"}],  # fuera de [0,1]
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_a_ok", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A1", "rotacion": "0.0",
                    "url_descarga": f"{base}/a.jpg", "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_a_dup_exacto", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A2", "rotacion": "0.0",
                    "url_descarga": f"{base}/a_dup.jpg", "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_a_casi_dup", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A3", "rotacion": "0.0",
                    "url_descarga": f"{base}/a_casi.jpg", "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_b_placa", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A4", "rotacion": "0.0",
                    "url_descarga": f"{base}/b_placa.jpg", "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7", "id": "img_c_phash_sel", "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0", "autor": "A5", "rotacion": "0.0",
                    "url_descarga": f"{base}/c_phash_sel.jpg", "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
            ]

            # 1. Ejecución hasta manifiesto: solo img_a_ok debe sobrevivir a todos los filtros.
            pipe = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                detector_segunda_opinion=detector_owlv2_simulado,
                huellas_phash_selladas=[("sellado_sim", dhash_sellado)],
            )
            res = pipe.ejecutar(entradas, etapas=motor.ETAPAS_ORDEN[:-1])
            self.assertEqual(res["etapas"]["deduplicacion"]["aceptadas"], 1)
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa1_exacta"].get("duplicado_interno_sha256"), 1)
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa2_perceptual"].get("casi_duplicado_phash_interno"), 1)
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa2_perceptual"].get("casi_duplicado_phash_sellado"), 1)

            # 2. Espacio vectorial incompatible debe fallar en vectorización.
            pipe_bad_esp = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                vectorizador=lambda rutas: (np.ones((len(rutas), 384), dtype=np.float32), "espacio-otro-v9", "otro@1.0.0"),
            )
            with self.assertRaises(ValueError):
                pipe_bad_esp.ejecutar(entradas, etapas=("vectorizacion",), espacio_esperado="dinov2s-q8-cls-v1")

            # 3. Capa 3 vectorial frente a sellados del mismo espacio descarta similitud >= 0.97.
            vec_sel = np.ones((1, 384), dtype=np.float32)
            pipe_c3 = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                vectorizador=lambda rutas: (np.ones((len(rutas), 384), dtype=np.float32), "dinov2s-q8-cls-v1", "dinov2s-q8@1.0.0"),
                vectores_sellados=(["sel_0"], vec_sel, "dinov2s-q8-cls-v1"),
            )
            res_v = pipe_c3.ejecutar(entradas, etapas=("vectorizacion",), espacio_esperado="dinov2s-q8-cls-v1")
            self.assertEqual(res_v["etapas"]["vectorizacion"]["vectorizadas"], 0)

    def test_bloqueos_presupuesto_fase_host_y_core50_f1_d2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Fase no autorizada (F1 en presupuesto.json actual) -> ErrorFaseNoAutorizada.
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                motor.PipelineDatos(Path(tmp) / "f1", fase="F1")
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                core50_f1.ejecutar_core50_f1(Path(tmp) / "c50f1")

            # 2. Presupuesto insuficiente de bytes -> ErrorPresupuestoPipeline.
            ctrl = motor.ControladorPresupuesto.desde_presupuesto(max_bytes_override=100)
            with self.assertRaises(motor.ErrorPresupuestoPipeline):
                ctrl.registrar_bytes(101)

            # 3. Host no autorizado (S3 en F0) -> PermissionError.
            pipe_s3 = motor.PipelineDatos(Path(tmp) / "s3")
            with self.assertRaises(PermissionError):
                pipe_s3.ejecutar(
                    [
                        {
                            "conjunto": "openimages-v7",
                            "id": "x1",
                            "particion": "entrenamiento",
                            "licencia": "CC-BY-2.0",
                            "autor": "A",
                            "rotacion": "0.0",
                            "url_descarga": "https://open-images-dataset.s3.amazonaws.com/train/x1.jpg",
                            "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                        }
                    ],
                    etapas=("metadatos", "licencias", "seleccion", "descarga"),
                )

            # 4. Planificador F1-D2 de CORe50 ampliado sobre fotogramas.jsonl real (0 red, 0 sellados).
            plan = core50_f1.planificar_core50_f1()
            self.assertEqual(plan["por_particion"]["calibracion"], 320)
            self.assertEqual(plan["por_particion"]["desarrollo"], 320)
            self.assertGreater(plan["por_particion"]["entrenamiento"], 240)
            self.assertTrue(all(e["sesion"] not in {3, 7, 10, 11} for e in plan["entradas"]))
            self.assertTrue(
                all(e["clase"] not in {"pelota", "rotulador"} for e in plan["entradas"] if e["particion"] == "entrenamiento")
            )


if __name__ == "__main__":
    unittest.main()
