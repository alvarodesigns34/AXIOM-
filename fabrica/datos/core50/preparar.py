"""Receta reproducible del paquete CORe50 para T1 (carril antigravity, A0.2).

Descarga por rangos HTTP/1.1 persistentes únicamente los 400 fotogramas autorizados del zip oficial
de CORe50 (128×128, tope justificado de 45 MB en F0: ~18 MB de directorio central ZIP + ~14,8 MB de
los 400 PNG y cabeceras MIME + ~12,2 MB de margen), comprueba su SHA-256 contra
fabrica/comun/core50/fotogramas.jsonl, registra los bytes acumulados entre ejecuciones en
entrega.json, rechaza toda sesión o huella sellada y calcula los vectores CLS crudos en lote 1 (una
inferencia por imagen, como el reconocimiento en vivo de la app) con dinov2s-q8@1.0.0.

Se conserva íntegro el manifiesto original A0 (lote 16, usado por C3) en manifiesto-a0-lote16.jsonl
junto con referencia-a0-lote16.json, de forma independiente a la referencia A0.2 (lote 1).

Uso desde la raíz del repositorio:
    python3 fabrica/datos/core50/preparar.py --salida fabrica/entrenamiento/local/core50-f0
"""
from __future__ import annotations

import argparse
import http.client
import io
import json
import os
import platform
import struct
import subprocess
import sys
import time
import zipfile
import zlib
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import numpy as np
from jsonschema import Draft202012Validator

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import paridad_paquete  # noqa: E402
import sellado  # noqa: E402
import vectorizar  # noqa: E402

VERSION_PAQUETE = "A0.2"
URL_CORE50 = "http://bias.csr.unibo.it/maltoni/download/core50/core50_128x128.zip"
RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"
EXTRACTOR = "dinov2s-q8@1.0.0"
ESPACIO = "dinov2s-q8-cls-v1"
ARTEFACTO_EXTRACTOR = RAIZ / "public" / "models" / "dinov2s-q8.onnx"
FOTOGRAMAS_JSONL = RAIZ / "fabrica" / "comun" / "core50" / "fotogramas.jsonl"
REVISION_PRIVACIDAD_JSON = CARPETA / "revision-privacidad.json"
REFERENCIA_A0_JSON = CARPETA / "referencia-a0-lote16.json"
MANIFIESTO_A0_JSONL = CARPETA / "manifiesto-a0-lote16.jsonl"
ARCHIVO_REGISTRO_TRANSFERENCIAS = ".registro_transferencias.json"

SESIONES_AJUSTE = frozenset({1, 2, 4, 5, 6})
SESIONES_SELLADAS = frozenset({3, 7, 10, 11})
DESCONOCIDAS = frozenset({"pelota", "rotulador"})
INDICES_AJUSTE = (2, 5)  # 2 fotogramas interiores equiespaciados por captura (8 clases × 3 inst × 5 ses × 2 = 240)
MAX_FILAS = 512
MIN_MUESTRA_PRIVACIDAD = 50
LOTE_DEFECTO = 1  # Una inferencia por imagen, igual que el reconocimiento en vivo (src/perception/live.ts).
# Tope justificado por medida real en frío: ~18 MB directorio central ZIP + ~14,8 MB de 400 PNG y cabeceras + ~12,2 MB margen.
MAX_BYTES_DESCARGA_F0 = 45 * 1024 * 1024  # 45 MB (47 185 920 bytes << 2 GB de F0)
DESGLOSE_TOPE_F0 = {
    "tope_bytes": MAX_BYTES_DESCARGA_F0,
    "directorio_central_estimado_bytes": 18 * 1024 * 1024,
    "imagenes_400_png_y_cabeceras_estimado_bytes": 15 * 1024 * 1024,
    "margen_operativo_bytes": 12 * 1024 * 1024,
}
MARGEN_MULTIPART_POR_RANGO = 2048  # Cabeceras MIME por parte en multipart/byteranges


class ErrorHttpProtocolo(ValueError):
    """Error fatal de protocolo o límite HTTP (no debe reintentarse)."""


def tope_descarga_fase(
    solicitado: int = MAX_BYTES_DESCARGA_F0,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> int:
    """Acota el tope de descarga HTTP al mínimo entre solicitado, MAX_BYTES_DESCARGA_F0 y presupuesto.json."""
    if solicitado <= 0:
        raise ValueError(f"El tope de descarga debe ser > 0, recibido {solicitado}")
    datos = json.loads(ruta_presupuesto.read_text(encoding="utf-8"))
    fase = datos["fase_actual"]
    info = datos["fases"][fase]
    if not info.get("autorizada"):
        raise PermissionError(f"Fase «{fase}» no autorizada en {ruta_presupuesto}")
    tope_fase = int(float(info["max_datos_gb"]) * 1024 * 1024 * 1024)
    techo = MAX_BYTES_DESCARGA_F0 if fase == "F0" else tope_fase
    return min(int(solicitado), techo, tope_fase)


def mapa_clases_core50() -> dict[str, str]:
    """Devuelve {id_taxonomia: nombre_core50} leído de coordinacion/taxonomia/objetos.json."""
    mapa = {}
    for clase in axiom3.clases_activas():
        origen = clase["fuentes"].get("core50")
        if origen:
            mapa[clase["id"]] = origen
    if len(mapa) != 10:
        raise ValueError(f"Se esperaban 10 clases CORe50 en la taxonomía y hay {len(mapa)}")
    return mapa


def seleccionar_fotogramas() -> tuple[list[dict], set[str]]:
    """Selecciona de forma determinista las 400 filas autorizadas desde fotogramas.jsonl.

    Devuelve (seleccion_ordenada_por_id, hashes_sellados_core50).
    """
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("core50", "evaluacion")

    ficha_datos = axiom3.conjunto("core50")
    sha_esperado = ficha_datos["manifiesto"]["sha256"]
    sha_actual = axiom3.sha256_archivo(FOTOGRAMAS_JSONL)
    if sha_actual != sha_esperado:
        raise ValueError(
            f"El SHA-256 de fotogramas.jsonl ({sha_actual}) no coincide con base-core50.json ({sha_esperado})"
        )

    mapa_core50 = mapa_clases_core50()
    filas = [
        json.loads(linea)
        for linea in FOTOGRAMAS_JSONL.read_text(encoding="utf-8").splitlines()
        if linea.strip()
    ]
    if len(filas) != ficha_datos["manifiesto"]["elementos"]:
        raise ValueError(f"Número inesperado de filas en fotogramas.jsonl: {len(filas)}")

    sellados_ids = axiom3.sellados()
    sellados_prefijos = [p for c, p in axiom3.prefijos_sellados() if c == "core50"]
    hashes_sellados: set[str] = set()
    grupos_ajuste: dict[tuple[str, int, int], list[dict]] = defaultdict(list)
    calibracion: list[dict] = []
    desarrollo: list[dict] = []

    for fila in filas:
        id_ = fila["id"]
        sha = fila["sha256"]
        sesion = fila["sesion"]
        instancia = fila["instancia"]
        clase = fila["clase"]
        es_sellado = (
            fila.get("sellado", False)
            or sesion in SESIONES_SELLADAS
            or ("core50", id_) in sellados_ids
            or any(id_.startswith(p) for p in sellados_prefijos)
        )
        if es_sellado:
            hashes_sellados.add(sha)
            continue

        if sesion in SESIONES_AJUSTE and instancia in (1, 2, 3):
            if clase not in DESCONOCIDAS:
                grupos_ajuste[(clase, instancia, sesion)].append(fila)
        elif (sesion, instancia) == (8, 4):
            calibracion.append(fila)
        elif (sesion, instancia) == (9, 5):
            desarrollo.append(fila)

    seleccion: list[dict] = []

    for clave, grupo in sorted(grupos_ajuste.items()):
        grupo.sort(key=lambda r: r["id"])
        if len(grupo) < max(INDICES_AJUSTE) + 1:
            raise ValueError(f"Captura incompleta en ajuste {clave}: {len(grupo)} fotogramas")
        for idx in INDICES_AJUSTE:
            item = dict(grupo[idx])
            item["particion"] = "entrenamiento"
            seleccion.append(item)

    for parte, lista in (("calibracion", calibracion), ("desarrollo", desarrollo)):
        for fila in sorted(lista, key=lambda r: r["id"]):
            item = dict(fila)
            item["particion"] = parte
            seleccion.append(item)

    seleccion.sort(key=lambda r: r["id"])

    if len(seleccion) > MAX_FILAS:
        raise ValueError(f"La selección ({len(seleccion)}) supera el límite F0 de {MAX_FILAS} filas")

    ids_vistos: set[str] = set()
    hashes_vistos: set[str] = set()
    for item in seleccion:
        id_ = item["id"]
        sha = item["sha256"]
        if id_ in ids_vistos or sha in hashes_vistos:
            raise ValueError(f"Duplicado exacto en la selección: {id_}")
        if sha in hashes_sellados or axiom3.esta_sellado("core50", id_, sha):
            raise ValueError(f"Fuga detectada hacia partición sellada: {id_}")
        if item["clase"] not in mapa_core50:
            raise ValueError(f"Clase fuera de taxonomía: {item['clase']}")
        item["clase_core50"] = mapa_core50[item["clase"]]
        ids_vistos.add(id_)
        hashes_vistos.add(sha)

    return seleccion, hashes_sellados


def evaluar_evidencia_privacidad(
    seleccion: list[dict],
    ruta_revision: Path = REVISION_PRIVACIDAD_JSON,
    *,
    min_muestra: int = MIN_MUESTRA_PRIVACIDAD,
) -> tuple[bool, dict]:
    """Deriva ``privacidad_revisada`` y su bloque de evidencia desde revision-privacidad.json."""
    if not ruta_revision.is_file():
        return False, {"error": f"No existe el archivo de evidencia de privacidad: {ruta_revision.name}"}

    doc = json.loads(ruta_revision.read_text(encoding="utf-8"))
    ids_seleccion = {item["id"] for item in seleccion}
    revisados = doc.get("fotogramas_revisados")
    if not isinstance(revisados, list):
        return False, {"error": "fotogramas_revisados ausente o no es una lista"}
    revisados_unicos = set(revisados)
    fuera_seleccion = sorted(revisados_unicos - ids_seleccion)
    total_declarado = doc.get("total_revisados")

    hallazgos = {
        "rostros_detectados": int(doc.get("rostros_detectados", -1)),
        "matriculas_detectadas": int(doc.get("matriculas_detectadas", -1)),
        "documentos_o_tarjetas_detectados": int(doc.get("documentos_o_tarjetas_detectados", -1)),
        "pantallas_con_texto_personal": int(doc.get("pantallas_con_texto_personal", -1)),
    }
    sin_hallazgos = all(v == 0 for v in hallazgos.values())
    muestra_suficiente = (
        isinstance(total_declarado, int)
        and total_declarado == len(revisados)
        and len(revisados_unicos) == len(revisados)
        and len(revisados_unicos) >= min_muestra
    )
    ok = muestra_suficiente and not fuera_seleccion and sin_hallazgos

    evidencia = {
        "muestra_revisada": len(revisados_unicos),
        "total_declarado": total_declarado,
        "todos_en_seleccion": not fuera_seleccion,
        "fuera_de_seleccion": len(fuera_seleccion),
        **hallazgos,
        "metodo": doc.get("metodo", ""),
        "fecha": doc.get("fecha", ""),
        "archivo_muestra": ruta_revision.name,
        "archivo_muestra_sha256": axiom3.sha256_archivo(ruta_revision),
        "nota": doc.get("observaciones", ""),
    }
    return ok, evidencia


def evaluar_evidencia_deduplicacion(
    filas_manifiesto: list[dict],
    hashes_sellados: set[str],
) -> tuple[bool, dict]:
    """Deriva ``deduplicado_frente_a_sellados`` exclusivamente de comprobaciones exactas ejecutadas."""
    fugas = sellado.fugas(filas_manifiesto)
    cruces_sha = [f["id"] for f in filas_manifiesto if f["sha256"] in hashes_sellados]
    ids_unicos = len({f["id"] for f in filas_manifiesto})
    shas_unicos = len({f["sha256"] for f in filas_manifiesto})
    sin_duplicados_internos = ids_unicos == len(filas_manifiesto) and shas_unicos == len(filas_manifiesto)
    ok = (len(fugas) == 0) and (len(cruces_sha) == 0) and sin_duplicados_internos and (len(hashes_sellados) > 0)

    evidencia = {
        "metodo": "sha256_e_id_exactos",
        "ids_contrastados": len(filas_manifiesto),
        "hashes_sellados_contrastados": len(hashes_sellados),
        "fugas_sellados": len(fugas),
        "cruces_sha256_sellados": len(cruces_sha),
        "duplicados_internos": len(filas_manifiesto) - min(ids_unicos, shas_unicos),
        "nota_casi_duplicados": (
            "El carril antigravity no descarga sesiones selladas (3, 7, 10, 11); la comprobación de casi "
            "duplicados corresponde al evaluador (auditoría A0: CLS coseno máx. 0,914; dHash dist. mín. 9)."
        ),
    }
    return ok, evidencia


class _ClienteHttpPersistente:
    """Cliente HTTP/1.1 persistente (keep-alive) con comprobaciones estrictas de rangos, redirecciones y tope."""

    def __init__(
        self,
        url: str = URL_CORE50,
        timeout: int = 60,
        max_bytes_total: int = MAX_BYTES_DESCARGA_F0,
    ) -> None:
        partes = urlparse(url)
        if partes.scheme not in ("http", "https") or not partes.hostname:
            raise ErrorHttpProtocolo(f"URL inválida: {url!r}")
        self.host = partes.hostname
        self.puerto = partes.port or (443 if partes.scheme == "https" else 80)
        self.ruta = partes.path + (f"?{partes.query}" if partes.query else "")
        self.esquema = partes.scheme
        self.timeout = timeout
        self.max_bytes_total = int(max_bytes_total)
        self.bytes_descargados = 0
        self.conn = None

    def _conectar(self):
        if self.conn is None:
            cls = http.client.HTTPSConnection if self.esquema == "https" else http.client.HTTPConnection
            self.conn = cls(self.host, self.puerto, timeout=self.timeout)
        return self.conn

    def cerrar(self) -> None:
        if self.conn is not None:
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None

    def _leer_acotado(self, resp: http.client.HTTPResponse, max_bytes: int) -> bytes:
        restante_total = self.max_bytes_total - self.bytes_descargados
        if restante_total <= 0:
            raise ErrorHttpProtocolo(
                f"Se alcanzó el tope total de descarga ({self.max_bytes_total} bytes) antes de leer la respuesta"
            )
        tope = min(max_bytes, restante_total)
        trozos: list[bytes] = []
        leidos = 0
        while True:
            pedir = min(65536, tope - leidos + 1)
            bloque = resp.read(pedir)
            if not bloque:
                break
            leidos += len(bloque)
            if leidos > max_bytes:
                raise ErrorHttpProtocolo(
                    f"La respuesta HTTP superó el tamaño máximo permitido para el rango pedido ({max_bytes} bytes)"
                )
            if self.bytes_descargados + leidos > self.max_bytes_total:
                raise ErrorHttpProtocolo(
                    f"La descarga acumulada supera el tope de {self.max_bytes_total} bytes"
                )
            trozos.append(bloque)
        self.bytes_descargados += leidos
        return b"".join(trozos)

    def _peticion(
        self,
        metodo: str,
        cabeceras: dict[str, str],
        *,
        espera_rango: bool = False,
        max_bytes_respuesta: int = 0,
    ) -> tuple[int, dict[str, str], bytes]:
        for intento in range(6):
            try:
                conn = self._conectar()
                conn.request(metodo, self.ruta, headers={"Connection": "keep-alive", **cabeceras})
                resp = conn.getresponse()
                hdrs = {k.lower(): v for k, v in resp.getheaders()}
                status = resp.status

                if 300 <= status < 400:
                    self.cerrar()
                    raise ErrorHttpProtocolo(
                        f"Redirección HTTP {status} no autorizada hacia {hdrs.get('location', '<desconocida>')}"
                    )

                if espera_rango:
                    if status == 200:
                        self.cerrar()
                        raise ErrorHttpProtocolo(
                            "El servidor respondió HTTP 200 a una petición con Range (ignora rangos y devolvería el zip entero)"
                        )
                    if status != 206:
                        if 400 <= status < 500:
                            self.cerrar()
                            raise ErrorHttpProtocolo(f"Error HTTP {status} en petición por rangos")
                        raise RuntimeError(f"Estado HTTP temporal {status} en petición por rangos")
                else:
                    if status != 200:
                        if 400 <= status < 500:
                            self.cerrar()
                            raise ErrorHttpProtocolo(f"Error HTTP {status} en petición {metodo}")
                        raise RuntimeError(f"Estado HTTP temporal {status} en petición {metodo}")

                cl_raw = hdrs.get("content-length")
                if cl_raw is None:
                    self.cerrar()
                    raise ErrorHttpProtocolo(f"Falta la cabecera Content-Length en la respuesta HTTP {status}")
                try:
                    content_length = int(cl_raw)
                except ValueError as exc:
                    self.cerrar()
                    raise ErrorHttpProtocolo(f"Content-Length inválido: {cl_raw!r}") from exc
                if content_length < 0:
                    self.cerrar()
                    raise ErrorHttpProtocolo(f"Content-Length negativo: {content_length}")

                if metodo == "HEAD":
                    resp.read()
                    return status, hdrs, b""

                if content_length > max_bytes_respuesta:
                    self.cerrar()
                    raise ErrorHttpProtocolo(
                        f"Content-Length ({content_length} bytes) supera el máximo esperado para el rango ({max_bytes_respuesta} bytes)"
                    )
                if self.bytes_descargados + content_length > self.max_bytes_total:
                    self.cerrar()
                    raise ErrorHttpProtocolo(
                        f"La respuesta ({content_length} bytes) superaría el tope total de descarga ({self.max_bytes_total} bytes)"
                    )

                cuerpo = self._leer_acotado(resp, max_bytes_respuesta)
                return status, hdrs, cuerpo
            except ErrorHttpProtocolo:
                self.cerrar()
                raise
            except (OSError, http.client.HTTPException, TimeoutError, RuntimeError):
                self.cerrar()
                if intento == 5:
                    raise
                time.sleep(1.5 * (intento + 1))
        raise RuntimeError("No se pudo completar la petición HTTP")

    def tamano(self) -> int:
        _, cabeceras, _ = self._peticion("HEAD", {})
        return int(cabeceras["content-length"])

    def leer_rango(self, inicio: int, fin: int) -> bytes:
        if inicio < 0 or fin < inicio:
            raise ErrorHttpProtocolo(f"Rango HTTP inválido: {inicio}-{fin}")
        esperado = fin - inicio + 1
        _, _, cuerpo = self._peticion(
            "GET",
            {"Range": f"bytes={inicio}-{fin}"},
            espera_rango=True,
            max_bytes_respuesta=esperado,
        )
        if len(cuerpo) > esperado:
            raise ErrorHttpProtocolo(f"Respuesta ({len(cuerpo)} bytes) mayor que el rango pedido ({esperado} bytes)")
        return cuerpo

    def leer_rangos(self, rangos: list[tuple[int, int]]) -> list[bytes]:
        if len(rangos) == 1:
            return [self.leer_rango(*rangos[0])]
        for inicio, fin in rangos:
            if inicio < 0 or fin < inicio:
                raise ErrorHttpProtocolo(f"Rango HTTP inválido en lote: {inicio}-{fin}")
        espec = ",".join(f"{a}-{b}" for a, b in rangos)
        total_rangos = sum(b - a + 1 for a, b in rangos)
        max_respuesta = total_rangos + len(rangos) * MARGEN_MULTIPART_POR_RANGO + 512
        status, cabeceras, cuerpo = self._peticion(
            "GET",
            {"Range": f"bytes={espec}"},
            espera_rango=True,
            max_bytes_respuesta=max_respuesta,
        )
        ct = cabeceras.get("content-type", "")
        if status == 206 and "multipart/byteranges" in ct.lower() and "boundary=" in ct:
            frontera = ct.split("boundary=", 1)[1].split(";", 1)[0].strip().strip('"').encode("ascii")
            trozos = cuerpo.split(b"--" + frontera)
            bloques: list[bytes] = []
            for trozo in trozos[1:]:
                if trozo.startswith(b"--"):
                    break
                sep = trozo.find(b"\r\n\r\n")
                if sep < 0:
                    continue
                datos = trozo[sep + 4 :]
                if datos.endswith(b"\r\n"):
                    datos = datos[:-2]
                bloques.append(datos)
            if len(bloques) == len(rangos):
                for (a, b), datos in zip(rangos, bloques, strict=True):
                    if len(datos) > (b - a + 1):
                        raise ErrorHttpProtocolo(
                            f"Una parte multipart ({len(datos)} bytes) superó su rango pedido ({b - a + 1} bytes)"
                        )
                return bloques
        return [self.leer_rango(a, b) for a, b in rangos]


class _ArchivoHttp(io.RawIOBase):
    def __init__(self, cliente: _ClienteHttpPersistente) -> None:
        self.cliente = cliente
        self.pos = 0
        self.tamano = cliente.tamano()

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.pos

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        else:
            self.pos = self.tamano + offset
        return self.pos

    def readinto(self, b) -> int:
        n = min(len(b), self.tamano - self.pos)
        if n <= 0:
            return 0
        datos = self.cliente.leer_rango(self.pos, self.pos + n - 1)
        b[: len(datos)] = datos
        self.pos += len(datos)
        return len(datos)


def _extraer_entrada_zip(info: zipfile.ZipInfo, bloque: bytes) -> bytes:
    n_nombre, n_extra = struct.unpack("<HH", bloque[26:30])
    inicio = 30 + n_nombre + n_extra
    datos = bloque[inicio : inicio + info.compress_size]
    if info.compress_type == zipfile.ZIP_DEFLATED:
        datos = zlib.decompress(datos, -15)
    if (zlib.crc32(datos) & 0xFFFFFFFF) != info.CRC:
        raise ValueError(f"CRC32 inválido al descargar {info.filename}")
    return datos


def _cargar_registro_transferencias(dir_imagenes: Path) -> dict:
    ruta = dir_imagenes / ARCHIVO_REGISTRO_TRANSFERENCIAS
    if ruta.is_file():
        try:
            datos = json.loads(ruta.read_text(encoding="utf-8"))
            if isinstance(datos, dict) and isinstance(datos.get("ejecuciones"), list):
                return datos
        except Exception:
            pass
    return {
        "bytes_http_acumulados": 0,
        "bytes_directorio_central_acumulados": 0,
        "bytes_imagenes_zip_acumulados": 0,
        "archivos_descargados_acumulados": 0,
        "ejecuciones_con_descarga": 0,
        "ejecuciones": [],
    }


def _actualizar_registro_transferencias(
    dir_imagenes: Path,
    *,
    archivos_descargados: int,
    bytes_http: int,
    bytes_directorio_central: int,
    bytes_imagenes_zip: int,
    url: str,
    tope_bytes: int,
) -> dict:
    """Persiste de forma atómica el histórico acumulado de transferencias HTTP para dir_imagenes."""
    reg = _cargar_registro_transferencias(dir_imagenes)
    if bytes_http > 0 or archivos_descargados > 0:
        reg["bytes_http_acumulados"] += bytes_http
        reg["bytes_directorio_central_acumulados"] += bytes_directorio_central
        reg["bytes_imagenes_zip_acumulados"] += bytes_imagenes_zip
        reg["archivos_descargados_acumulados"] += archivos_descargados
        reg["ejecuciones_con_descarga"] += 1
        reg["ejecuciones"].append(
            {
                "fecha_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "archivos_descargados": archivos_descargados,
                "bytes_http_descargados": bytes_http,
                "bytes_directorio_central": bytes_directorio_central,
                "bytes_imagenes_zip": bytes_imagenes_zip,
                "url": url,
            }
        )
        ruta = dir_imagenes / ARCHIVO_REGISTRO_TRANSFERENCIAS
        tmp = dir_imagenes / f"{ARCHIVO_REGISTRO_TRANSFERENCIAS}.part"
        tmp.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, ruta)

    return {
        "bytes_ejecucion_actual": bytes_http,
        "bytes_directorio_central_ejecucion": bytes_directorio_central,
        "bytes_imagenes_zip_ejecucion": bytes_imagenes_zip,
        "archivos_descargados_ejecucion": archivos_descargados,
        "bytes_acumulados": reg["bytes_http_acumulados"],
        "bytes_directorio_central_acumulados": reg["bytes_directorio_central_acumulados"],
        "bytes_imagenes_zip_acumulados": reg["bytes_imagenes_zip_acumulados"],
        "archivos_descargados_acumulados": reg["archivos_descargados_acumulados"],
        "ejecuciones_con_descarga": reg["ejecuciones_con_descarga"],
        "tope_bytes_por_ejecucion": tope_bytes,
        "desglose_tope": DESGLOSE_TOPE_F0,
    }


def descargar_seleccion(
    seleccion: list[dict],
    dir_imagenes: Path,
    *,
    usar_core50_fetch: bool = False,
    url: str = URL_CORE50,
    max_bytes_total: int = MAX_BYTES_DESCARGA_F0,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> tuple[int, int, dict]:
    """Garantiza que los fotogramas existen en dir_imagenes, pasan SHA-256 y contabiliza bytes acumulados.

    Devuelve (archivos_descargados, bytes_http_descargados, resumen_transferencia).
    """
    tope_efectivo = tope_descarga_fase(max_bytes_total, ruta_presupuesto=ruta_presupuesto)
    dir_imagenes.mkdir(parents=True, exist_ok=True)
    faltan = {item["id"]: item for item in seleccion if not (dir_imagenes / item["id"]).is_file()}
    descargados = 0
    bytes_http = 0
    bytes_dir_central = 0
    bytes_imgs_zip = 0

    if faltan and usar_core50_fetch:
        subprocess.run(
            [sys.executable, "-I", str(RAIZ / "experiments" / "core50_fetch.py"), str(dir_imagenes), "8"],
            check=True,
        )
        descargados = len(faltan)
        faltan = {item["id"]: item for item in seleccion if not (dir_imagenes / item["id"]).is_file()}

    if faltan:
        cliente = _ClienteHttpPersistente(url, max_bytes_total=tope_efectivo)
        try:
            z = zipfile.ZipFile(io.BufferedReader(_ArchivoHttp(cliente), buffer_size=1 << 22))
            por_rel: dict[str, zipfile.ZipInfo] = {}
            for info in z.infolist():
                if not info.filename.endswith(".png"):
                    continue
                partes = info.filename.split("/")
                if len(partes) >= 3:
                    rel = "/".join(partes[-3:])
                    if rel in faltan:
                        por_rel[rel] = info
            bytes_dir_central = cliente.bytes_descargados
            ausentes = sorted(set(faltan) - set(por_rel))
            if ausentes:
                raise FileNotFoundError(f"Faltan {len(ausentes)} fotogramas en el zip oficial: {ausentes[:5]}")

            ordenados = sorted(faltan, key=lambda r: por_rel[r].header_offset)
            lote_tam = 5
            for i in range(0, len(ordenados), lote_tam):
                lote_rels = ordenados[i : i + lote_tam]
                rangos = []
                for rel in lote_rels:
                    info = por_rel[rel]
                    cab = 30 + len(info.filename.encode("utf-8")) + 1024 + info.compress_size
                    rangos.append((info.header_offset, info.header_offset + cab))
                bloques = cliente.leer_rangos(rangos)
                for rel, bloque in zip(lote_rels, bloques, strict=True):
                    info = por_rel[rel]
                    esperado = faltan[rel]["sha256"]
                    datos = _extraer_entrada_zip(info, bloque)
                    destino = dir_imagenes / rel
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    parcial = destino.with_suffix(".png.part")
                    parcial.write_bytes(datos)
                    if axiom3.sha256_archivo(parcial) != esperado:
                        parcial.unlink(missing_ok=True)
                        raise ValueError(f"SHA-256 inválido al descargar {rel} desde HTTP")
                    os.replace(parcial, destino)
                    descargados += 1
            bytes_http = cliente.bytes_descargados
            bytes_imgs_zip = bytes_http - bytes_dir_central
        finally:
            # Incluso si la descarga se interrumpe a mitad, contabiliza lo ya transferido.
            if cliente.bytes_descargados > 0 and bytes_http == 0:
                bytes_http = cliente.bytes_descargados
                bytes_imgs_zip = max(0, bytes_http - bytes_dir_central)
                _actualizar_registro_transferencias(
                    dir_imagenes,
                    archivos_descargados=descargados,
                    bytes_http=bytes_http,
                    bytes_directorio_central=bytes_dir_central,
                    bytes_imagenes_zip=bytes_imgs_zip,
                    url=url,
                    tope_bytes=tope_efectivo,
                )
            cliente.cerrar()

    for item in seleccion:
        ruta = dir_imagenes / item["id"]
        if not ruta.is_file():
            raise FileNotFoundError(f"No existe el fotograma esperado: {ruta}")
        sha_real = axiom3.sha256_archivo(ruta)
        if sha_real != item["sha256"]:
            raise ValueError(
                f"Integridad rota en {item['id']}: esperado {item['sha256']}, obtenido {sha_real}"
            )

    resumen_trans = _actualizar_registro_transferencias(
        dir_imagenes,
        archivos_descargados=descargados,
        bytes_http=bytes_http,
        bytes_directorio_central=bytes_dir_central,
        bytes_imagenes_zip=bytes_imgs_zip,
        url=url,
        tope_bytes=tope_efectivo,
    )
    return descargados, bytes_http, resumen_trans


def vectorizar_originales(rutas: list[Path], *, lote: int = LOTE_DEFECTO, hilos: int = 1) -> tuple[np.ndarray, dict]:
    """Calcula CLS crudos (vista original, sin espejo ni normalización L2) en lote 1 por defecto."""
    import onnxruntime as ort

    if lote < 1:
        raise ValueError(f"El tamaño de lote debe ser >= 1, recibido {lote}")
    ficha_modelo = vectorizar.ficha(EXTRACTOR)
    vectorizar.comprobar_artefacto(ficha_modelo, ARTEFACTO_EXTRACTOR)
    cargar = vectorizar.preprocesador(ficha_modelo, "bicubica")
    entrada = ficha_modelo["interfaz"]["entrada"]["nombre"]

    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = hilos
    opciones.inter_op_num_threads = 1
    sesion = ort.InferenceSession(str(ARTEFACTO_EXTRACTOR), opciones, providers=["CPUExecutionProvider"])

    bloques: list[np.ndarray] = []
    t0 = time.monotonic()
    for i in range(0, len(rutas), lote):
        lote_x = np.stack([cargar(r)[0] for r in rutas[i : i + lote]]).astype(np.float32)
        salida = vectorizar.extraer(ficha_modelo, sesion.run(None, {entrada: lote_x}))
        bloques.append(np.ascontiguousarray(salida, dtype="<f4"))
    segundos = time.monotonic() - t0
    vectores = np.ascontiguousarray(np.concatenate(bloques, axis=0), dtype="<f4")
    if vectores.shape != (len(rutas), 384) or not np.isfinite(vectores).all():
        raise ValueError(f"Forma o valores inválidos en los vectores extraídos: {vectores.shape}")
    return vectores, {
        "lote_inferencia": lote,
        "segundos_vectorizacion": round(segundos, 2),
        "ms_por_imagen": round(segundos / max(1, len(rutas)) * 1000, 1),
    }


def resumen_vector(vector: np.ndarray) -> dict:
    return {
        "norma_l2": round(float(np.linalg.norm(vector)), 4),
        "primeros_4": [round(float(x), 4) for x in vector[:4]],
    }


def info_entorno() -> dict:
    """Registra CPU, SIMD relevante, Python y versiones de paquetes del entorno de ejecución."""
    import onnxruntime as ort
    import PIL

    modelo_cpu = platform.processor() or platform.machine()
    flags: list[str] = []
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.is_file():
        for linea in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
            if linea.startswith("model name") and ":" in linea:
                modelo_cpu = linea.split(":", 1)[1].strip()
            elif linea.startswith("flags") and ":" in linea:
                todas = set(linea.split(":", 1)[1].split())
                flags = sorted(f for f in ("avx", "avx2", "avx512f", "avx512_vnni", "avx_vnni") if f in todas)
                break
    return {
        "cpu": modelo_cpu,
        "simd": flags,
        "python": platform.python_version(),
        "onnxruntime": ort.__version__,
        "numpy": np.__version__,
        "pillow": PIL.__version__,
    }


def comprobar_contra_referencia(salida: Path, referencia: Path = CARPETA) -> dict:
    """Comprueba paridad en dos niveles (datos exactos + envolvente numérica de vectores) vía paridad_paquete."""
    if not (referencia / "manifiesto.jsonl").is_file():
        return {"referencia_presente": False}

    resultado = paridad_paquete.comparar(salida, referencia)
    if not resultado["ok"]:
        raise ValueError(f"Paridad fallida frente a la referencia: {resultado['fallos']}")
    return {"referencia_presente": True, **resultado}


def preparar(
    salida: Path,
    dir_imagenes: Path,
    *,
    usar_core50_fetch: bool = False,
    actualizar_referencia: bool = False,
    hilos: int = 1,
    lote: int = LOTE_DEFECTO,
    ruta_revision: Path = REVISION_PRIVACIDAD_JSON,
    max_bytes_total: int = MAX_BYTES_DESCARGA_F0,
) -> dict:
    seleccion, hashes_sellados = seleccionar_fotogramas()
    privacidad_ok, evidencia_priv = evaluar_evidencia_privacidad(seleccion, ruta_revision)
    if not privacidad_ok:
        raise ValueError(f"La evidencia de privacidad no cumple los requisitos: {evidencia_priv}")

    descargados, bytes_http, info_trans = descargar_seleccion(
        seleccion,
        dir_imagenes,
        usar_core50_fetch=usar_core50_fetch,
        max_bytes_total=max_bytes_total,
    )

    rutas = [dir_imagenes / item["id"] for item in seleccion]
    ids = [item["id"] for item in seleccion]
    vectores, tiempo_vec = vectorizar_originales(rutas, lote=lote, hilos=hilos)

    salida.mkdir(parents=True, exist_ok=True)
    cabecera = axiom3.escribir_vectores(
        salida / "vectores",
        vectores,
        ids,
        espacio=ESPACIO,
        modelo=EXTRACTOR,
        normalizada_l2=False,
        conjuntos=["core50"],
        aumento="ninguno",
    )
    esquema_vec = json.loads(
        (RAIZ / "coordinacion" / "contratos" / "vectores.schema.json").read_text(encoding="utf-8")
    )
    Draft202012Validator(esquema_vec).validate(cabecera)

    filas_manifiesto = []
    conteo_particiones: dict[str, int] = defaultdict(int)
    for item, vec in zip(seleccion, vectores, strict=True):
        conteo_particiones[item["particion"]] += 1
        filas_manifiesto.append(
            {
                "conjunto": "core50",
                "id": item["id"],
                "ruta": item["id"],
                "sha256": item["sha256"],
                "licencia": "CC-BY-4.0",
                "sesion": item["sesion"],
                "instancia": item["instancia"],
                "objeto": item["objeto"],
                "clase": item["clase"],
                "clase_core50": item["clase_core50"],
                "particion": item["particion"],
                "privacidad": {
                    "apta": True,
                    "solape_persona": 0.0,
                    "metodo": "ficha_conjunto",
                },
                "resumen_vector": resumen_vector(vec),
            }
        )

    dedup_ok, evidencia_dedup = evaluar_evidencia_deduplicacion(filas_manifiesto, hashes_sellados)
    if not dedup_ok:
        raise ValueError(f"La comprobación exacta frente a sellados falló: {evidencia_dedup}")

    manifiesto_ruta = salida / "manifiesto.jsonl"
    manifiesto_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in filas_manifiesto)
    man_tmp = salida / ".manifiesto.jsonl.part"
    man_tmp.write_text(manifiesto_texto, encoding="utf-8")
    os.replace(man_tmp, manifiesto_ruta)

    extractor_sha = axiom3.sha256_archivo(ARTEFACTO_EXTRACTOR)
    cabecera_sha = axiom3.sha256_archivo(salida / "vectores.json")
    manifiesto_sha = axiom3.sha256_archivo(manifiesto_ruta)

    trazabilidad_a0 = None
    if REFERENCIA_A0_JSON.is_file():
        ref_a0 = json.loads(REFERENCIA_A0_JSON.read_text(encoding="utf-8"))
        man_a0_presente = MANIFIESTO_A0_JSONL.is_file()
        if man_a0_presente and axiom3.sha256_archivo(MANIFIESTO_A0_JSONL) != ref_a0["manifiesto_sha256"]:
            raise ValueError("manifiesto-a0-lote16.jsonl no coincide con el SHA-256 oficial de A0")
        trazabilidad_a0 = {
            "version": ref_a0["version"],
            "commit_antigravity": ref_a0["commit_antigravity"],
            "commit_integracion": ref_a0["commit_integracion"],
            "lote_inferencia": ref_a0["lote_inferencia"],
            "manifiesto_archivo": MANIFIESTO_A0_JSONL.name if man_a0_presente else None,
            "manifiesto_sha256": ref_a0["manifiesto_sha256"],
            "cabecera_sha256": ref_a0["cabecera_sha256"],
            "archivo": REFERENCIA_A0_JSON.name,
        }

    entrega = {
        "version_paquete": VERSION_PAQUETE,
        "conjunto": "core50",
        "carril": "antigravity",
        "receta": "fabrica/datos/core50/receta.json",
        "extractor": EXTRACTOR,
        "extractor_sha256": extractor_sha,
        "lote_inferencia": lote,
        "manifiesto_sha256": manifiesto_sha,
        "cabecera_sha256": cabecera_sha,
        "privacidad_revisada": privacidad_ok,
        "deduplicado_frente_a_sellados": dedup_ok,
        "filas": len(filas_manifiesto),
        "filas_por_particion": dict(sorted(conteo_particiones.items())),
        "hashes_sellados_contrastados": evidencia_dedup["hashes_sellados_contrastados"],
        "evidencia_deduplicacion": evidencia_dedup,
        "revision_privacidad": evidencia_priv,
        "transferencia_http": info_trans,
        "entorno_generacion": info_entorno(),
    }
    if trazabilidad_a0:
        entrega["version_anterior_a0"] = trazabilidad_a0

    entrega_texto = json.dumps(entrega, ensure_ascii=False, indent=2) + "\n"
    ent_tmp = salida / ".entrega.json.part"
    ent_tmp.write_text(entrega_texto, encoding="utf-8")
    os.replace(ent_tmp, salida / "entrega.json")

    if actualizar_referencia:
        (CARPETA / "manifiesto.jsonl").write_text(manifiesto_texto, encoding="utf-8")
        (CARPETA / "entrega.json").write_text(entrega_texto, encoding="utf-8")
        paridad = {"referencia_actualizada": True}
    else:
        paridad = comprobar_contra_referencia(salida)

    return {
        "version_paquete": VERSION_PAQUETE,
        "filas": len(filas_manifiesto),
        "filas_por_particion": entrega["filas_por_particion"],
        "descargados": descargados,
        "bytes_http_descargados": bytes_http,
        "transferencia_http": info_trans,
        "fugas_sellados": evidencia_dedup["fugas_sellados"],
        "manifiesto_sha256": manifiesto_sha,
        "cabecera_sha256": cabecera_sha,
        **tiempo_vec,
        "paridad": paridad,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument(
        "--salida",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "salida" / "core50-f0",
        help="Directorio donde se escriben vectores.*, manifiesto.jsonl y entrega.json",
    )
    ap.add_argument(
        "--imagenes",
        type=Path,
        default=RAIZ / "fabrica" / "datos" / "local" / "core50",
        help="Directorio local donde se almacenan o reutilizan los PNG de CORe50",
    )
    ap.add_argument(
        "--usar-core50-fetch",
        action="store_true",
        help="Usa experiments/core50_fetch.py en lugar de la descarga selectiva por rangos",
    )
    ap.add_argument(
        "--actualizar-referencia",
        action="store_true",
        help="Copia manifiesto.jsonl y entrega.json en fabrica/datos/core50/ para publicar en git",
    )
    ap.add_argument("--hilos", type=int, default=1, help="Hilos intra-op de ONNX Runtime CPU (1 por defecto)")
    ap.add_argument("--lote", type=int, default=LOTE_DEFECTO, help="Tamaño de lote de inferencia (1 por defecto)")
    ap.add_argument(
        "--max-bytes-total",
        type=int,
        default=MAX_BYTES_DESCARGA_F0,
        help="Tope máximo de bytes HTTP por ejecución (acotado al tope de fase en presupuesto.json)",
    )
    args = ap.parse_args()
    resultado = preparar(
        args.salida.resolve(),
        args.imagenes.resolve(),
        usar_core50_fetch=args.usar_core50_fetch,
        actualizar_referencia=args.actualizar_referencia,
        hilos=args.hilos,
        lote=args.lote,
        max_bytes_total=args.max_bytes_total,
    )
    print(json.dumps(resultado, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
