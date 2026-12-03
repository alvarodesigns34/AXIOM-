"""Pruebas de regresión y casos adversos de A0.1 (sin red externa)."""
from __future__ import annotations

import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import numpy as np

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import paridad_paquete  # noqa: E402
import preparar  # noqa: E402


class _ServidorPrueba:
    """Servidor HTTP local en 127.0.0.1 para probar casos adversos sin red externa."""

    def __init__(self, manejador_cls) -> None:
        self.servidor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), manejador_cls)
        self.puerto = self.servidor.server_address[1]
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    def __enter__(self) -> str:
        self.hilo.start()
        return f"http://127.0.0.1:{self.puerto}/core50.zip"

    def __exit__(self, *args) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()


class PruebasRegresionA01(unittest.TestCase):
    def test_http_200_a_range_falla_inmediatamente_sin_reintentos(self) -> None:
        peticiones = {"n": 0}

        class Manejador200(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                peticiones["n"] += 1
                cuerpo = b"0" * 1024
                self.send_response(200)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def log_message(self, *args):
                pass

        with _ServidorPrueba(Manejador200) as url:
            cliente = preparar._ClienteHttpPersistente(url, timeout=5)
            try:
                with self.assertRaises(preparar.ErrorHttpProtocolo) as ctx:
                    cliente.leer_rango(0, 99)
                self.assertIn("200", str(ctx.exception))
                self.assertEqual(peticiones["n"], 1, "No debe reintentar 6 veces un 200 a Range")
            finally:
                cliente.cerrar()

    def test_http_sin_content_length_falla_con_error_claro(self) -> None:
        class ManejadorSinCL(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        with _ServidorPrueba(ManejadorSinCL) as url:
            cliente = preparar._ClienteHttpPersistente(url, timeout=5)
            try:
                with self.assertRaises(preparar.ErrorHttpProtocolo) as ctx:
                    cliente.tamano()
                self.assertIn("Content-Length", str(ctx.exception))
            finally:
                cliente.cerrar()

    def test_http_respuesta_mayor_que_rango_falla(self) -> None:
        class ManejadorExceso(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                cuerpo = b"X" * 500
                self.send_response(206)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def log_message(self, *args):
                pass

        with _ServidorPrueba(ManejadorExceso) as url:
            cliente = preparar._ClienteHttpPersistente(url, timeout=5)
            try:
                with self.assertRaises(preparar.ErrorHttpProtocolo) as ctx:
                    cliente.leer_rango(0, 99)
                self.assertIn("supera", str(ctx.exception))
            finally:
                cliente.cerrar()

    def test_http_tope_total_descarga_se_aplica(self) -> None:
        class ManejadorOk(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                cuerpo = b"A" * 100
                self.send_response(206)
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def log_message(self, *args):
                pass

        with _ServidorPrueba(ManejadorOk) as url:
            cliente = preparar._ClienteHttpPersistente(url, timeout=5, max_bytes_total=150)
            try:
                self.assertEqual(len(cliente.leer_rango(0, 99)), 100)
                with self.assertRaises(preparar.ErrorHttpProtocolo) as ctx:
                    cliente.leer_rango(100, 199)
                self.assertIn("tope total", str(ctx.exception))
            finally:
                cliente.cerrar()

    def test_evidencia_privacidad_derivada_y_casos_adversos(self) -> None:
        seleccion, _ = preparar.seleccionar_fotogramas()
        ok, ev = preparar.evaluar_evidencia_privacidad(seleccion, preparar.REVISION_PRIVACIDAD_JSON)
        self.assertTrue(ok)
        self.assertGreaterEqual(ev["muestra_revisada"], 50)
        self.assertEqual(ev["rostros_detectados"], 0)
        self.assertEqual(len(ev["archivo_muestra_sha256"]), 64)

        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "rev.json"
            # Caso 1: archivo inexistente
            ok_ausente, _ = preparar.evaluar_evidencia_privacidad(seleccion, ruta)
            self.assertFalse(ok_ausente)

            # Caso 2: muestra insuficiente (< 50)
            base = json.loads(preparar.REVISION_PRIVACIDAD_JSON.read_text(encoding="utf-8"))
            corta = dict(base, total_revisados=10, fotogramas_revisados=base["fotogramas_revisados"][:10])
            ruta.write_text(json.dumps(corta), encoding="utf-8")
            self.assertFalse(preparar.evaluar_evidencia_privacidad(seleccion, ruta)[0])

            # Caso 3: hallazgo de rostro
            con_rostro = dict(base, rostros_detectados=1)
            ruta.write_text(json.dumps(con_rostro), encoding="utf-8")
            self.assertFalse(preparar.evaluar_evidencia_privacidad(seleccion, ruta)[0])

            # Caso 4: ID fuera de la selección autorizada (p. ej. sesión sellada s10)
            fuera = dict(base, fotogramas_revisados=["s10/o1/falso.png", *base["fotogramas_revisados"][1:]])
            ruta.write_text(json.dumps(fuera), encoding="utf-8")
            self.assertFalse(preparar.evaluar_evidencia_privacidad(seleccion, ruta)[0])

    def test_evidencia_deduplicacion_detecta_fuga_y_colision(self) -> None:
        seleccion, hashes_sellados = preparar.seleccionar_fotogramas()
        filas = [
            {"conjunto": "core50", "id": s["id"], "sha256": s["sha256"]}
            for s in seleccion
        ]
        ok, ev = preparar.evaluar_evidencia_deduplicacion(filas, hashes_sellados)
        self.assertTrue(ok)
        self.assertEqual(ev["metodo"], "sha256_e_id_exactos")
        self.assertEqual(ev["fugas_sellados"], 0)

        # Inyecta un ID de sesión sellada s10
        malas_id = list(filas)
        malas_id[0] = {**malas_id[0], "id": "s10/o1/C_10_01_018.png"}
        self.assertFalse(preparar.evaluar_evidencia_deduplicacion(malas_id, hashes_sellados)[0])

        # Inyecta un SHA-256 de una sesión sellada
        un_hash_sellado = next(iter(hashes_sellados))
        malas_sha = list(filas)
        malas_sha[0] = {**malas_sha[0], "sha256": un_hash_sellado}
        self.assertFalse(preparar.evaluar_evidencia_deduplicacion(malas_sha, hashes_sellados)[0])

    def test_paridad_dos_niveles_acepta_envolvente_y_rechaza_datos_distintos(self) -> None:
        ref_filas = paridad_paquete.leer_manifiesto(CARPETA / "manifiesto.jsonl")
        # Construye vectores sintéticos con la norma y primeros 4 componentes de la referencia + desplazamiento controlado.
        with tempfile.TemporaryDirectory() as tmp:
            paq = Path(tmp)
            ids = [f["id"] for f in ref_filas]
            base_vecs = np.zeros((len(ref_filas), 384), dtype=np.float32)
            for idx, fila in enumerate(ref_filas):
                p4 = np.array(fila["resumen_vector"]["primeros_4"], dtype=np.float64)
                norma = float(fila["resumen_vector"]["norma_l2"])
                resto = max(0.0, norma * norma - float(np.sum(p4 * p4)))
                base_vecs[idx, :4] = p4
                base_vecs[idx, 4] = float(np.sqrt(resto))

            def escribir_paquete(vecs: np.ndarray, filas_m: list[dict]) -> None:
                axiom3.escribir_vectores(
                    paq / "vectores",
                    vecs,
                    ids,
                    espacio=preparar.ESPACIO,
                    modelo=preparar.EXTRACTOR,
                    normalizada_l2=False,
                    conjuntos=["core50"],
                    aumento="ninguno",
                )
                man = paq / "manifiesto.jsonl"
                man.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_m), encoding="utf-8")
                ext_sha = axiom3.sha256_archivo(preparar.ARTEFACTO_EXTRACTOR)
                (paq / "entrega.json").write_text(
                    json.dumps(
                        {
                            "conjunto": "core50",
                            "carril": "antigravity",
                            "extractor_sha256": ext_sha,
                            "manifiesto_sha256": axiom3.sha256_archivo(man),
                            "cabecera_sha256": axiom3.sha256_archivo(paq / "vectores.json"),
                            "privacidad_revisada": True,
                            "deduplicado_frente_a_sellados": True,
                        }
                    ),
                    encoding="utf-8",
                )

            # 1. Desplazamiento de 0.35 en los 4 primeros componentes (fuera de 1e-3, pero dentro de envolvente q8).
            vecs_otra_cpu = base_vecs.copy()
            vecs_otra_cpu[:, :4] += 0.35
            escribir_paquete(vecs_otra_cpu, ref_filas)
            res_ok = preparar.comprobar_contra_referencia(paq)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["vectores"]["filas_exactas_1e-3"], 0)

            # 2. Desplazamiento de 2.0 (fuera de envolvente 1.5) -> debe fallar.
            vecs_rotos = base_vecs.copy()
            vecs_rotos[:, 0] += 2.0
            escribir_paquete(vecs_rotos, ref_filas)
            with self.assertRaises(ValueError):
                preparar.comprobar_contra_referencia(paq)

            # 3. Cambio mínimo en un campo de datos (sesión alterada) -> debe fallar siempre.
            filas_malas = [dict(f) for f in ref_filas]
            filas_malas[0]["sesion"] = 2
            escribir_paquete(base_vecs, filas_malas)
            with self.assertRaises(ValueError):
                preparar.comprobar_contra_referencia(paq)


if __name__ == "__main__":
    unittest.main()
