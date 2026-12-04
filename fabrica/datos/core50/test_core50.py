"""Pruebas de regresión y casos adversos de A0.2 (sin red externa)."""
from __future__ import annotations

import hashlib
import http.server
import io
import json
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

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


def _png_bytes(color: tuple[int, int, int]) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="PNG")
    return buf.getvalue()


class PruebasRegresionA02(unittest.TestCase):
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

    def test_referencia_a0_lote16_integra_redireccion_y_tope_fase(self) -> None:
        # 1. Manifiesto A0 completo conservado e íntegro para paridad de C3.
        self.assertTrue(preparar.MANIFIESTO_A0_JSONL.is_file())
        ref_a0 = json.loads(preparar.REFERENCIA_A0_JSON.read_text(encoding="utf-8"))
        self.assertEqual(ref_a0["manifiesto_archivo"], "manifiesto-a0-lote16.jsonl")
        self.assertEqual(axiom3.sha256_archivo(preparar.MANIFIESTO_A0_JSONL), ref_a0["manifiesto_sha256"])
        filas_a0 = paridad_paquete.leer_manifiesto(preparar.MANIFIESTO_A0_JSONL)
        self.assertEqual(len(filas_a0), 400)
        self.assertIn("resumen_vector", filas_a0[0])

        # 2. Tope de fase acota peticiones mayores (10 GB -> 45 MB en F0).
        with tempfile.TemporaryDirectory() as tmp_p:
            p_f0 = Path(tmp_p) / "pres_f0.json"
            p_f0.write_text(
                json.dumps({"fase_actual": "F0", "fases": {"F0": {"autorizada": True, "max_datos_gb": 2}}}),
                encoding="utf-8",
            )
            self.assertEqual(
                preparar.tope_descarga_fase(10 * 1024**3, ruta_presupuesto=p_f0),
                preparar.MAX_BYTES_DESCARGA_F0,
            )

        # 3. Redirección 302 falla de inmediato sin reintentos.
        peticiones = {"n": 0}

        class Manejador302(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                peticiones["n"] += 1
                self.send_response(302)
                self.send_header("Location", "http://otro-servidor.invalid/core50.zip")
                self.end_headers()

            def log_message(self, *args):
                pass

        with _ServidorPrueba(Manejador302) as url:
            cliente = preparar._ClienteHttpPersistente(url, timeout=5)
            try:
                with self.assertRaises(preparar.ErrorHttpProtocolo) as ctx:
                    cliente.tamano()
                self.assertIn("Redirección", str(ctx.exception))
                self.assertEqual(peticiones["n"], 1)
            finally:
                cliente.cerrar()

    def test_zip_directorio_central_18mb_en_frio_y_contabilidad_acumulada(self) -> None:
        """Simula un directorio central ZIP >= 18 MB en frío y verifica tope 45 MB y bytes acumulados."""
        png1 = _png_bytes((20, 80, 180))
        png2 = _png_bytes((190, 60, 40))
        sha1 = hashlib.sha256(png1).hexdigest()
        sha2 = hashlib.sha256(png2).hexdigest()

        # Construye un ZIP válido con >= 19 MB de directorio central usando comentarios de 64 KB por entrada.
        zip_buf = io.BytesIO()
        comentario_64k = b"C" * 65000
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("core50_128x128/s1/o1/C_01_01_001.png", png1)
            zf.writestr("core50_128x128/s1/o1/C_01_01_002.png", png2)
            for idx in range(310):
                zi = zipfile.ZipInfo(f"core50_128x128/s99/o99/relleno_{idx:04d}.txt")
                zi.comment = comentario_64k
                zf.writestr(zi, b"")
        zip_bytes = zip_buf.getvalue()
        self.assertGreater(len(zip_bytes), 19 * 1024 * 1024)

        class ManejadorZipRangos(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(len(zip_bytes)))
                self.end_headers()

            def do_GET(self):
                rng = self.headers.get("Range", "")
                espec = rng.replace("bytes=", "").strip()
                partes = [p.strip() for p in espec.split(",") if p.strip()]
                if len(partes) == 1:
                    a, b = [int(x) for x in partes[0].split("-")]
                    b = min(b, len(zip_bytes) - 1)
                    trozo = zip_bytes[a : b + 1]
                    self.send_response(206)
                    self.send_header("Content-Length", str(len(trozo)))
                    self.send_header("Content-Range", f"bytes {a}-{b}/{len(zip_bytes)}")
                    self.end_headers()
                    self.wfile.write(trozo)
                    return

                frontera = b"AXIOMBOUNDARY123"
                cuerpo_partes = []
                for p in partes:
                    a, b = [int(x) for x in p.split("-")]
                    b = min(b, len(zip_bytes) - 1)
                    trozo = zip_bytes[a : b + 1]
                    cuerpo_partes.append(
                        b"--" + frontera + b"\r\n"
                        + f"Content-Range: bytes {a}-{b}/{len(zip_bytes)}\r\n\r\n".encode("ascii")
                        + trozo + b"\r\n"
                    )
                cuerpo_partes.append(b"--" + frontera + b"--\r\n")
                payload = b"".join(cuerpo_partes)
                self.send_response(206)
                self.send_header("Content-Type", f"multipart/byteranges; boundary={frontera.decode('ascii')}")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        seleccion = [
            {"id": "s1/o1/C_01_01_001.png", "sha256": sha1},
            {"id": "s1/o1/C_01_01_002.png", "sha256": sha2},
        ]

        with _ServidorPrueba(ManejadorZipRangos) as url, tempfile.TemporaryDirectory() as tmp:
            dir_frio = Path(tmp) / "frio"
            # 1. Con tope insuficiente (18 MB), debe abortar con ErrorHttpProtocolo.
            with self.assertRaises(preparar.ErrorHttpProtocolo):
                preparar.descargar_seleccion(
                    seleccion,
                    dir_frio,
                    url=url,
                    max_bytes_total=18 * 1024 * 1024,
                )

            # 2. En un directorio limpio con el tope de A0.2 (45 MB), descarga en frío correctamente.
            dir_ok = Path(tmp) / "ok"
            n1, b1, info1 = preparar.descargar_seleccion(
                seleccion,
                dir_ok,
                url=url,
                max_bytes_total=preparar.MAX_BYTES_DESCARGA_F0,
            )
            self.assertEqual(n1, 2)
            self.assertGreaterEqual(info1["bytes_directorio_central_ejecucion"], 18 * 1024 * 1024)
            self.assertEqual(info1["bytes_acumulados"], b1)
            self.assertEqual(info1["ejecuciones_con_descarga"], 1)

            # 3. En caché (0 bytes en esta ejecución), mantiene los bytes acumulados de la descarga inicial.
            n2, b2, info2 = preparar.descargar_seleccion(seleccion, dir_ok, url=url)
            self.assertEqual(n2, 0)
            self.assertEqual(b2, 0)
            self.assertEqual(info2["bytes_acumulados"], b1)
            self.assertEqual(info2["ejecuciones_con_descarga"], 1)

            # 4. Si se borra un archivo y se completa en una segunda ejecución, suma ambas transferencias.
            (dir_ok / "s1/o1/C_01_01_002.png").unlink()
            n3, b3, info3 = preparar.descargar_seleccion(seleccion, dir_ok, url=url)
            self.assertEqual(n3, 1)
            self.assertGreater(b3, 18 * 1024 * 1024)
            self.assertEqual(info3["bytes_acumulados"], b1 + b3)
            self.assertEqual(info3["ejecuciones_con_descarga"], 2)

    def test_evidencia_privacidad_derivada_y_casos_adversos(self) -> None:
        seleccion, _ = preparar.seleccionar_fotogramas()
        ok, ev = preparar.evaluar_evidencia_privacidad(seleccion, preparar.REVISION_PRIVACIDAD_JSON)
        self.assertTrue(ok)
        self.assertGreaterEqual(ev["muestra_revisada"], 50)
        self.assertEqual(ev["rostros_detectados"], 0)
        self.assertEqual(len(ev["archivo_muestra_sha256"]), 64)

        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "rev.json"
            ok_ausente, _ = preparar.evaluar_evidencia_privacidad(seleccion, ruta)
            self.assertFalse(ok_ausente)

            base = json.loads(preparar.REVISION_PRIVACIDAD_JSON.read_text(encoding="utf-8"))
            corta = dict(base, total_revisados=10, fotogramas_revisados=base["fotogramas_revisados"][:10])
            ruta.write_text(json.dumps(corta), encoding="utf-8")
            self.assertFalse(preparar.evaluar_evidencia_privacidad(seleccion, ruta)[0])

            con_rostro = dict(base, rostros_detectados=1)
            ruta.write_text(json.dumps(con_rostro), encoding="utf-8")
            self.assertFalse(preparar.evaluar_evidencia_privacidad(seleccion, ruta)[0])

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

        malas_id = list(filas)
        malas_id[0] = {**malas_id[0], "id": "s10/o1/C_10_01_018.png"}
        self.assertFalse(preparar.evaluar_evidencia_deduplicacion(malas_id, hashes_sellados)[0])

        un_hash_sellado = next(iter(hashes_sellados))
        malas_sha = list(filas)
        malas_sha[0] = {**malas_sha[0], "sha256": un_hash_sellado}
        self.assertFalse(preparar.evaluar_evidencia_deduplicacion(malas_sha, hashes_sellados)[0])

    def test_paridad_dos_niveles_acepta_envolvente_y_rechaza_datos_distintos(self) -> None:
        ref_filas = paridad_paquete.leer_manifiesto(CARPETA / "manifiesto.jsonl")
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

            vecs_otra_cpu = base_vecs.copy()
            vecs_otra_cpu[:, :4] += 0.35
            escribir_paquete(vecs_otra_cpu, ref_filas)
            res_ok = preparar.comprobar_contra_referencia(paq)
            self.assertTrue(res_ok["ok"])
            self.assertEqual(res_ok["vectores"]["filas_exactas_1e-3"], 0)

            vecs_rotos = base_vecs.copy()
            vecs_rotos[:, 0] += 2.0
            escribir_paquete(vecs_rotos, ref_filas)
            with self.assertRaises(ValueError):
                preparar.comprobar_contra_referencia(paq)

            filas_malas = [dict(f) for f in ref_filas]
            filas_malas[0]["sesion"] = 2
            escribir_paquete(base_vecs, filas_malas)
            with self.assertRaises(ValueError):
                preparar.comprobar_contra_referencia(paq)


if __name__ == "__main__":
    unittest.main()
