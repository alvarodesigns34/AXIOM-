"""Pruebas industriales del pipeline modular (sin originales en disco, reanudación, vectorización real, bloqueos)."""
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
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import core50_f1  # noqa: E402
import huellas  # noqa: E402
import motor  # noqa: E402
import privacidad  # noqa: E402

HOSTS_LOCAL = frozenset({"127.0.0.1"})
ESQUEMAS_LOCAL = ("http", "https")


def _img_patron(seed: int, tamano: tuple[int, int] = (160, 160)) -> bytes:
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
    def test_cero_originales_en_disco_interrupcion_reanudacion_y_vectorizador_real(self) -> None:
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

        with _ServidorLocal(Manejador) as base, tempfile.TemporaryDirectory() as tmp:
            entradas = [
                {
                    "conjunto": "openimages-v7",
                    "id": "img_tr_001",
                    "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor1",
                    "rotacion": "0.0",
                    "original_size": len(img1),
                    "original_md5": _md5_b64(img1),
                    "url_descarga": f"{base}/i1.jpg",
                    "cajas_sensibles": [{"caja": [0.7, 0.1, 0.25, 0.8], "tipo": "persona"}],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                },
                {
                    "conjunto": "openimages-v7",
                    "id": "img_dev_001",
                    "particion": "desarrollo",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor2",
                    "rotacion": "0.0",
                    "original_size": len(img2),
                    "original_md5": _md5_b64(img2),
                    "url_descarga": f"{base}/i2.jpg",
                    "cajas_sensibles": [],
                    "recortes": [{"clase": "libro", "caja": [0.2, 0.2, 0.5, 0.5]}],
                },
            ]
            trabajo = Path(tmp) / "run1"
            # Sin pasar vectorizador -> usa dinov2s-q8 real por defecto.
            pipe1 = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, esquemas_permitidos=ESQUEMAS_LOCAL
            )
            with self.assertRaises(RuntimeError):
                pipe1.ejecutar(entradas, fallar_en_etapa="deduplicacion")
            self.assertEqual(peticiones["n"], 2)
            # Garantía crítica: ni siquiera tras interrupción existe una carpeta cache/ con originales.
            self.assertFalse((trabajo / "cache").exists())

            # Reanudación limpia: reutiliza etapas 1..4 sin volver a descargar y vectoriza con dinov2s-q8 real.
            pipe2 = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, esquemas_permitidos=ESQUEMAS_LOCAL
            )
            res = pipe2.ejecutar(entradas)
            self.assertEqual(peticiones["n"], 2)
            self.assertEqual(
                res["etapas_reutilizadas"],
                ["metadatos", "licencias", "seleccion", "descarga_privacidad_recorte"],
            )
            self.assertEqual(res["etapas"]["vectorizacion"]["vectorizadas"], 2)
            self.assertTrue(res["etapas"]["vectorizacion"]["vectorizado"])
            # Sin segunda opinión ni exclusiones F1-K5, NO debe declararse apto definitivo.
            self.assertFalse(res["privacidad_segunda_opinion_ejecutada"])
            self.assertFalse(res["deduplicado_frente_a_sellados_k5"])
            self.assertFalse(res["apto_entrenamiento_definitivo"])
            self.assertTrue((trabajo / "salida" / "vectores.json").is_file())

    def test_cache_recorte_corrupto_y_manifiesto_truncado(self) -> None:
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
            truncado = Path(tmp) / "truncado.jsonl"
            truncado.write_text('{"id": "x"}', encoding="utf-8")
            with self.assertRaises(motor.ErrorIntegridadPipeline):
                motor.leer_jsonl_verificado(truncado)

            trabajo = Path(tmp) / "cache_test"
            entradas = [
                {
                    "conjunto": "openimages-v7",
                    "id": "img_c1",
                    "particion": "entrenamiento",
                    "licencia": "CC-BY-2.0",
                    "autor": "Autor1",
                    "rotacion": "0.0",
                    "original_size": len(img1),
                    "original_md5": _md5_b64(img1),
                    "url_descarga": f"{base}/c1.jpg",
                    "cajas_sensibles": [],
                    "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                }
            ]
            pipe = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, esquemas_permitidos=ESQUEMAS_LOCAL
            )
            pipe.ejecutar(entradas, etapas=("metadatos", "licencias", "seleccion", "descarga_privacidad_recorte"))
            self.assertEqual(peticiones["n"], 1)

            # Corrompemos el recorte guardado y borramos el checkpoint de etapa 4 para forzar re-verificación.
            (trabajo / "recortes" / "entrenamiento_img_c1_00.jpg").write_bytes(b"CORRUPTO")
            (trabajo / "etapa_04_recortes_aprobados.jsonl").unlink()

            pipe2 = motor.PipelineDatos(
                trabajo, hosts_autorizados=HOSTS_LOCAL, esquemas_permitidos=ESQUEMAS_LOCAL
            )
            res = pipe2.ejecutar(entradas, etapas=("metadatos", "licencias", "seleccion", "descarga_privacidad_recorte"))
            self.assertEqual(peticiones["n"], 2)
            self.assertEqual(res["etapas"]["descarga_privacidad_recorte"]["cache_corruptas_recuperadas"], 1)

    def test_adversos_parcial_segunda_opinion_duplicados_y_espacios(self) -> None:
        img_a = _img_patron(401)
        img_b = _img_patron(402)
        img_c = _img_patron(403)
        im_a = Image.open(io.BytesIO(img_a)).copy()
        r0, g0, b0 = im_a.getpixel((30, 30))
        im_a.putpixel((30, 30), ((r0 + 25) % 256, g0, b0))
        buf_casi = io.BytesIO()
        im_a.save(buf_casi, format="JPEG", quality=85)
        img_a_casi = buf_casi.getvalue()

        im_c = Image.open(io.BytesIO(img_c))
        rec_c = im_c.crop((16, 16, 80, 80)).convert("RGB")
        dhash_sellado = huellas.dhash(rec_c)

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                mapa = {"/a.jpg": img_a, "/a_dup.jpg": img_a, "/a_casi.jpg": img_a_casi, "/b_placa.jpg": img_b, "/c_phash_sel.jpg": img_c}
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

        def detector_owlv2_simulado(im: Image.Image, fila: dict):
            if fila["id"] == "img_b_placa":
                return [privacidad.DeteccionMaestro(caja=(0.15, 0.15, 0.1, 0.1), etiqueta="license plate", puntuacion=0.6)]
            return []

        with _ServidorLocal(Manejador) as base, tempfile.TemporaryDirectory() as tmp:
            entradas = [
                {"malformed": True},
                {"conjunto": "openimages-v7", "id": "img_rot90", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "90.0", "url_descarga": f"{base}/a.jpg", "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_parcial", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "0.0", "url_descarga": f"{base}/parcial.jpg", "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_sens_invalida", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A", "rotacion": "0.0", "url_descarga": f"{base}/a.jpg", "cajas_sensibles": [{"caja": [0.8, 0.8, 0.5, 0.5], "tipo": "rostro"}], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_a_ok", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A1", "rotacion": "0.0", "url_descarga": f"{base}/a.jpg", "cajas_sensibles": [], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_a_dup_exacto", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A2", "rotacion": "0.0", "url_descarga": f"{base}/a_dup.jpg", "cajas_sensibles": [], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_a_casi_dup", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A3", "rotacion": "0.0", "url_descarga": f"{base}/a_casi.jpg", "cajas_sensibles": [], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_b_placa", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A4", "rotacion": "0.0", "url_descarga": f"{base}/b_placa.jpg", "cajas_sensibles": [], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
                {"conjunto": "openimages-v7", "id": "img_c_phash_sel", "particion": "entrenamiento", "licencia": "CC-BY-2.0", "autor": "A5", "rotacion": "0.0", "url_descarga": f"{base}/c_phash_sel.jpg", "cajas_sensibles": [], "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}]},
            ]
            pipe = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                esquemas_permitidos=ESQUEMAS_LOCAL,
                detector_segunda_opinion=detector_owlv2_simulado,
                huellas_phash_selladas=[("sellado_sim", dhash_sellado)],
                exclusiones_evaluador_aplicadas=True,
                permitir_sin_vectorizar=True,
            )
            res = pipe.ejecutar(entradas, etapas=motor.ETAPAS_ORDEN[:-1])
            self.assertEqual(res["etapas"]["deduplicacion"]["aceptadas"], 1)
            self.assertTrue(res["privacidad_segunda_opinion_ejecutada"])
            self.assertTrue(res["apto_entrenamiento_definitivo"])
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa1_exacta"].get("duplicado_interno_sha256"), 1)
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa2_perceptual"].get("casi_duplicado_phash_interno"), 1)
            self.assertEqual(res["etapas"]["deduplicacion"]["descartes_capa2_perceptual"].get("casi_duplicado_phash_sellado"), 1)

            pipe_bad_esp = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                esquemas_permitidos=ESQUEMAS_LOCAL,
                vectorizador=lambda rutas: (np.ones((len(rutas), 384), dtype=np.float32), "espacio-otro-v9", "otro@1.0.0"),
            )
            with self.assertRaises(ValueError):
                pipe_bad_esp.ejecutar(entradas, etapas=("vectorizacion",), espacio_esperado="dinov2s-q8-cls-v1")

            vec_sel = np.ones((1, 384), dtype=np.float32)
            pipe_c3 = motor.PipelineDatos(
                Path(tmp) / "adv",
                hosts_autorizados=HOSTS_LOCAL,
                esquemas_permitidos=ESQUEMAS_LOCAL,
                vectorizador=lambda rutas: (np.ones((len(rutas), 384), dtype=np.float32), "dinov2s-q8-cls-v1", "dinov2s-q8@1.0.0"),
                vectores_sellados=(["sel_0"], vec_sel, "dinov2s-q8-cls-v1"),
            )
            res_v = pipe_c3.ejecutar(entradas, etapas=("vectorizacion",), espacio_esperado="dinov2s-q8-cls-v1")
            self.assertEqual(res_v["etapas"]["vectorizacion"]["vectorizadas"], 0)
            # Manifiesto sincronizado tras descarte capa 3 (coherencia 1-a-1).
            self.assertEqual(motor.leer_jsonl_verificado(Path(tmp) / "adv" / "etapa_07_manifiesto.jsonl"), [])

    def test_bloqueos_presupuesto_fase_host_y_core50_f1_d2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            # 1. Fase no autorizada (F2 en presupuesto actual) -> ErrorFaseNoAutorizada.
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                motor.PipelineDatos(p / "f2", fase="F2")
            # Y con un presupuesto sintético donde F1 no esté autorizada, core50_f1 también se bloquea.
            pres_f0 = p / "pres_f0.json"
            pres_f0.write_text(
                json.dumps({"fase_actual": "F0", "fases": {"F0": {"autorizada": True, "max_datos_gb": 2, "max_cpu_horas_por_trabajo": 0.25}, "F1": {"autorizada": False, "max_datos_gb": 20, "max_cpu_horas_por_trabajo": 4}}}),
                encoding="utf-8",
            )
            with self.assertRaises(motor.ErrorFaseNoAutorizada):
                core50_f1.ejecutar_core50_f1(p / "c50f1", ruta_presupuesto=pres_f0)

            # 2. Presupuesto insuficiente -> ErrorPresupuestoPipeline.
            ctrl = motor.ControladorPresupuesto.desde_presupuesto(max_bytes_override=100)
            with self.assertRaises(motor.ErrorPresupuestoPipeline):
                ctrl.registrar_bytes(101)

            # 3. Host no autorizado (CDN externo no listado en D2) -> PermissionError.
            pipe_no_aut = motor.PipelineDatos(p / "no_aut")
            with self.assertRaises(PermissionError):
                pipe_no_aut.ejecutar(
                    [
                        {
                            "conjunto": "openimages-v7",
                            "id": "x1",
                            "particion": "entrenamiento",
                            "licencia": "CC-BY-2.0",
                            "autor": "A",
                            "rotacion": "0.0",
                            "url_descarga": "https://us.gcp.cdn.hf.co/no_autorizado.jpg",
                            "recortes": [{"clase": "taza", "caja": [0.1, 0.1, 0.4, 0.4]}],
                        }
                    ],
                    etapas=("metadatos", "licencias", "seleccion", "descarga_privacidad_recorte"),
                )

            # 4. Planificador F1-D2 de CORe50 ampliado sobre fotogramas.jsonl real (0 red, 0 sellados).
            plan = core50_f1.planificar_core50_f1()
            self.assertEqual(plan["por_particion"]["calibracion"], 320)
            self.assertEqual(plan["por_particion"]["desarrollo"], 320)
            self.assertEqual(plan["por_particion"]["desarrollo_i5"], 80)
            self.assertEqual(plan["por_particion"]["entrenamiento"], 720)
            self.assertTrue(all(e["sesion"] not in {3, 7, 10, 11} for e in plan["entradas"]))


if __name__ == "__main__":
    unittest.main()
