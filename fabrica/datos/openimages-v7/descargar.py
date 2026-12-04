"""Receta endurecida de descarga selectiva y manifiesto de Open Images V7 (carril antigravity, A3.2).

Garantías aplicadas en código:
1. Partición: solo permite 'train' y 'validation'; rechaza 'test' (reservada para S2 sellado).
2. Red autorizada y protección frente a redirecciones: en F0 solo se permite 'storage.googleapis.com'
   (el servidor de imágenes S3 no está autorizado todavía y requiere autorización expresa de F1). Todas las
   peticiones HTTP utilizan un HTTPRedirectHandler seguro que valida el host y esquema de cualquier
   redirección 3xx contra la lista autorizada antes de seguirla.
3. Topes vinculados a coordinacion/presupuesto.json: ningún parámetro CLI (--max-bytes-total,
   --bytes-prefijo-cajas, --max-bytes-imagenes-csv, --max-bytes-imagen) puede superar los topes de la fase
   actual autorizada en presupuesto.json; siempre se aplica min(parametro, tope_fase).
4. Lectura por rangos HTTP estricta (206 obligatorio): tanto el prefijo de cajas como el CSV de imágenes
   se leen por rangos HTTP acotados con comprobación obligatoria de HTTP 206, Content-Length <= rango pedido
   y parada temprana al encontrar todos los ImageID o alcanzar el tope efectivo.
5. Presupuesto compartido entre hilos: PresupuestoBytes comprueba y suma bajo un mismo cerrojo. Con
   max_workers=4 y lectura en bloques de 64 KB, el margen máximo en vuelo sobre el cuerpo antes del
   registro es <= 4 * 64 KB = 256 KB (sin contar cabeceras HTTP ni sobrecarga TLS).
6. Integridad y trazabilidad del original: calcula en memoria sha256_original de los bytes descargados
   (que se conserva en la fila del manifiesto como sha256 y sha256_original para deduplicación contra
   conjuntos sellados), verifica OriginalMD5 (base64 del MD5) cuando consta en el CSV y registra el sha256
   propio de cada recorte dentro de su entrada en 'recortes'.
7. Orientación verificada: según el anuncio oficial de Open Images (2018-05-17), las cajas se anotaron
   sobre la imagen del sensor sin rotar y Rotation indica los grados antihorarios a aplicar. En el piloto
   solo se acepta Rotation == 0.0; cualquier otro valor (90, 180, 270, vacío o nan) se descarta con el
   motivo 'rotacion_no_verificada'.
8. Privacidad conservadora A5 y escritura transaccional: si cualquier anotación del subárbol sensible de
   una imagen tiene coordenadas inválidas, se descarta la imagen entera ('caja_sensible_invalida').
   Además, los recortes de una imagen se escriben en un directorio temporal dedicado y solo se mueven de
   forma atómica si todos los recortes tienen éxito; ante cualquier error se borran todos los temporales y
   restos parciales.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import http.client
import io
import json
import math
import os
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse

import numpy as np
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "deduplicacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import deduplicar  # noqa: E402
import huellas  # noqa: E402
import privacidad  # noqa: E402
import sellado  # noqa: E402

CONJUNTO = "openimages-v7"
RUTA_PRESUPUESTO = RAIZ / "coordinacion" / "presupuesto.json"
LICENCIA_CC_BY_2 = "https://creativecommons.org/licenses/by/2.0/"
SEMILLA_DEFECTO = 20261203
MAX_WORKERS_DESCARGA = 4
TAM_BLOQUE_LECTURA = 65536  # 64 KB; margen en vuelo <= MAX_WORKERS_DESCARGA * 64 KB = 256 KB
MAX_REDIRECCIONES = 3

MAX_IMAGENES_F0 = 200
MAX_BYTES_POR_IMAGEN = 20 * 1024 * 1024  # 20 MB por imagen
MAX_BYTES_PREFIJO_CAJAS_F0 = 16 * 1024 * 1024  # 16 MB
MAX_BYTES_IMAGENES_CSV_F0 = 64 * 1024 * 1024  # 64 MB por rangos en F0 (peor caso train completo: 638 MB)
MAX_BYTES_TOTAL_F0 = 250 * 1024 * 1024  # 250 MB totales en F0 (<< 2 GB)
TAM_BLOQUE_RANGO_CSV = 4 * 1024 * 1024  # 4 MB por petición Range
LADO_MIN = 0.08
AREA_MIN = 0.01

HOSTS_AUTORIZADOS_F0 = frozenset({"storage.googleapis.com"})

URLS_OFICIALES = {
    "clases": "https://storage.googleapis.com/openimages/v7/oidv7-class-descriptions-boxable.csv",
    "jerarquia": "https://storage.googleapis.com/openimages/2018_04/bbox_labels_600_hierarchy.json",
    "train_imagenes": "https://storage.googleapis.com/openimages/2018_04/train/train-images-boxable-with-rotation.csv",
    "train_cajas": "https://storage.googleapis.com/openimages/v6/oidv6-train-annotations-bbox.csv",
    "validation_imagenes": "https://storage.googleapis.com/openimages/2018_04/validation/validation-images-with-rotation.csv",
    "validation_cajas": "https://storage.googleapis.com/openimages/v5/validation-annotations-bbox.csv",
}
SHA256_OFICIALES = {
    "oidv7-class-descriptions-boxable.csv": "1839e0e7e84130ae281f7f67413768601b031581c0c42e7fc17527b8e2a99aa9",
    "bbox_labels_600_hierarchy.json": "a28f06e83c8378c4285d92d768ceda7568a48cac3c02994b6c346df804e7d612",
}


class ErrorHttpOpenImages(ValueError):
    """Error fatal de protocolo HTTP, rango o presupuesto de bytes."""


class PresupuestoBytes:
    """Contador seguro entre hilos que garantiza un tope duro de bytes transferidos."""

    def __init__(self, max_bytes: int) -> None:
        if max_bytes <= 0:
            raise ValueError(f"El presupuesto de bytes debe ser > 0, recibido {max_bytes}")
        self.max_bytes = int(max_bytes)
        self.consumidos = 0
        self._lock = threading.Lock()

    def restante(self) -> int:
        with self._lock:
            return max(0, self.max_bytes - self.consumidos)

    def comprobar_disponible(self, necesarios: int) -> None:
        with self._lock:
            if self.consumidos + necesarios > self.max_bytes:
                raise ErrorHttpOpenImages(
                    f"Presupuesto de transferencia agotado: consumidos={self.consumidos}, "
                    f"solicitados={necesarios}, tope={self.max_bytes}"
                )

    def registrar(self, cantidad: int) -> None:
        with self._lock:
            if self.consumidos + cantidad > self.max_bytes:
                raise ErrorHttpOpenImages(
                    f"Transferencia excede el tope de {self.max_bytes} bytes "
                    f"(consumidos={self.consumidos}, bloque={cantidad})"
                )
            self.consumidos += cantidad


def validar_host_autorizado(url: str, hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0) -> str:
    """Rechaza cualquier URL cuyo esquema o host no esté en la lista autorizada."""
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    if partes.scheme not in ("http", "https") or not host:
        raise ErrorHttpOpenImages(f"URL inválida: {url!r}")
    if host not in hosts_autorizados:
        raise PermissionError(
            f"Host «{host}» no autorizado (autorizados: {sorted(hosts_autorizados)}). "
            "La descarga desde servidores externos no autorizados queda bloqueada."
        )
    return host


class _ManejadorRedireccionSegura(urllib.request.HTTPRedirectHandler):
    """Valida el host y esquema de toda redirección HTTP 3xx antes de seguirla."""

    def __init__(
        self,
        hosts_autorizados: frozenset[str],
        *,
        max_redirecciones: int = MAX_REDIRECCIONES,
    ) -> None:
        super().__init__()
        self.hosts_autorizados = hosts_autorizados
        self.max_redirecciones = max_redirecciones
        self.redirecciones_vistas = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.redirecciones_vistas += 1
        if self.redirecciones_vistas > self.max_redirecciones:
            raise ErrorHttpOpenImages(
                f"Demasiadas redirecciones HTTP ({self.redirecciones_vistas} > {self.max_redirecciones})"
            )
        destino = urljoin(req.full_url, newurl)
        validar_host_autorizado(destino, self.hosts_autorizados)
        return super().redirect_request(req, fp, code, msg, headers, destino)


def _abrir_http_seguro(
    req: urllib.request.Request,
    *,
    hosts_autorizados: frozenset[str],
    timeout: int,
):
    """Abre una petición HTTP validando la URL inicial y cualquier redirección 3xx."""
    validar_host_autorizado(req.full_url, hosts_autorizados)
    opener = urllib.request.build_opener(_ManejadorRedireccionSegura(hosts_autorizados))
    return opener.open(req, timeout=timeout)


def limites_fase_presupuesto(ruta_presupuesto: Path = RUTA_PRESUPUESTO) -> dict:
    """Lee coordinacion/presupuesto.json y devuelve los topes duros de la fase actual autorizada."""
    datos = json.loads(ruta_presupuesto.read_text(encoding="utf-8"))
    fase_actual = datos["fase_actual"]
    info_fase = datos["fases"][fase_actual]
    if not info_fase.get("autorizada"):
        raise PermissionError(f"La fase actual «{fase_actual}» no está autorizada en {ruta_presupuesto}.")
    max_datos_gb = info_fase.get("max_datos_gb")
    if max_datos_gb is None or float(max_datos_gb) <= 0:
        raise PermissionError(f"La fase «{fase_actual}» no declara max_datos_gb > 0 en {ruta_presupuesto}.")
    tope_fase_bytes = int(float(max_datos_gb) * 1024 * 1024 * 1024)

    if fase_actual == "F0":
        return {
            "fase": fase_actual,
            "tope_presupuesto_fase_bytes": tope_fase_bytes,
            "max_bytes_total": min(MAX_BYTES_TOTAL_F0, tope_fase_bytes),
            "max_bytes_prefijo_cajas": min(MAX_BYTES_PREFIJO_CAJAS_F0, tope_fase_bytes),
            "max_bytes_imagenes_csv": min(MAX_BYTES_IMAGENES_CSV_F0, tope_fase_bytes),
            "max_bytes_imagen": min(MAX_BYTES_POR_IMAGEN, tope_fase_bytes),
            "max_imagenes": MAX_IMAGENES_F0,
        }
    return {
        "fase": fase_actual,
        "tope_presupuesto_fase_bytes": tope_fase_bytes,
        "max_bytes_total": tope_fase_bytes,
        "max_bytes_prefijo_cajas": min(2 * 1024 * 1024 * 1024, tope_fase_bytes),
        "max_bytes_imagenes_csv": min(700 * 1024 * 1024, tope_fase_bytes),
        "max_bytes_imagen": min(MAX_BYTES_POR_IMAGEN, tope_fase_bytes),
        "max_imagenes": 50_000,
    }


def resolver_topes_efectivos(
    *,
    bytes_prefijo_cajas: int,
    max_bytes_imagenes_csv: int,
    max_bytes_total: int,
    max_bytes_imagen: int = MAX_BYTES_POR_IMAGEN,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Acota cada parámetro al mínimo entre lo pedido y el tope duro de la fase en presupuesto.json."""
    for nombre, val in (
        ("bytes_prefijo_cajas", bytes_prefijo_cajas),
        ("max_bytes_imagenes_csv", max_bytes_imagenes_csv),
        ("max_bytes_total", max_bytes_total),
        ("max_bytes_imagen", max_bytes_imagen),
    ):
        if int(val) <= 0:
            raise ValueError(f"{nombre} debe ser > 0, recibido {val}")

    lim = limites_fase_presupuesto(ruta_presupuesto)
    total_ef = min(int(max_bytes_total), lim["max_bytes_total"])
    prefijo_ef = min(int(bytes_prefijo_cajas), lim["max_bytes_prefijo_cajas"], total_ef)
    csv_ef = min(int(max_bytes_imagenes_csv), lim["max_bytes_imagenes_csv"], total_ef)
    imagen_ef = min(int(max_bytes_imagen), lim["max_bytes_imagen"], total_ef)

    acotados = (
        total_ef != int(max_bytes_total)
        or prefijo_ef != int(bytes_prefijo_cajas)
        or csv_ef != int(max_bytes_imagenes_csv)
        or imagen_ef != int(max_bytes_imagen)
    )
    return {
        "fase": lim["fase"],
        "tope_presupuesto_fase_bytes": lim["tope_presupuesto_fase_bytes"],
        "max_bytes_total": total_ef,
        "bytes_prefijo_cajas": prefijo_ef,
        "max_bytes_imagenes_csv": csv_ef,
        "max_bytes_imagen": imagen_ef,
        "max_imagenes": lim["max_imagenes"],
        "topes_acotados_por_fase": acotados,
    }


def exigir_condiciones_openimages(
    particion: str,
    limite: int,
    *,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    """Comprueba la ficha base-openimages-v7, la fase autorizada y las restricciones de partición."""
    if particion not in ("train", "validation"):
        raise PermissionError(
            f"Partición «{particion}» prohibida: test está reservada para S2 sellado."
        )
    lim = limites_fase_presupuesto(ruta_presupuesto)
    if limite < 1 or limite > lim["max_imagenes"]:
        raise ValueError(
            f"En {lim['fase']} el límite de descarga debe estar entre 1 y {lim['max_imagenes']} "
            f"imágenes (recibido {limite})."
        )
    ficha = axiom3.conjunto(CONJUNTO)
    if not ficha["licencia"]["verificada"]:
        raise PermissionError("Open Images V7 no tiene la licencia verificada en el registro.")
    if ficha["usos"]["entrenamiento"] not in ("permitido", "condicionado"):
        raise PermissionError(f"Uso de entrenamiento no autorizado: {ficha['usos']['entrenamiento']}")
    return ficha


def expandir_subarbol(jerarquia: dict, mids_raiz: set[str]) -> set[str]:
    """Devuelve todos los MID descendientes (incluidos) de mids_raiz en la jerarquía oficial."""
    salida: set[str] = set()

    def visitar(nodo: dict, dentro: bool) -> None:
        ahora = dentro or (nodo.get("LabelName") in mids_raiz)
        if ahora and "LabelName" in nodo:
            salida.add(nodo["LabelName"])
        for hijo in nodo.get("Subcategory", []):
            visitar(hijo, ahora)

    visitar(jerarquia, False)
    return salida


def _parsear_content_length(cabeceras, *, obligatorio: bool) -> int | None:
    cl_raw = cabeceras.get("Content-Length")
    if cl_raw is None:
        if obligatorio:
            raise ErrorHttpOpenImages("Falta la cabecera Content-Length en la respuesta HTTP")
        return None
    try:
        valor = int(cl_raw)
    except ValueError as exc:
        raise ErrorHttpOpenImages(f"Content-Length inválido: {cl_raw!r}") from exc
    if valor < 0:
        raise ErrorHttpOpenImages(f"Content-Length negativo: {valor}")
    return valor


def leer_rango_http(
    url: str,
    inicio: int,
    fin: int,
    *,
    presupuesto: PresupuestoBytes,
    hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0,
    timeout: int = 60,
) -> tuple[bytes, int | None]:
    """Lee un rango HTTP exigiendo código 206, Content-Length <= rango, redirección segura y presupuesto."""
    validar_host_autorizado(url, hosts_autorizados)
    if inicio < 0 or fin < inicio:
        raise ErrorHttpOpenImages(f"Rango inválido: {inicio}-{fin}")
    esperado = fin - inicio + 1
    presupuesto.comprobar_disponible(1)

    req = urllib.request.Request(
        url,
        headers={"Range": f"bytes={inicio}-{fin}", "User-Agent": "AXIOM3-DataFactory/1.0"},
    )
    with _abrir_http_seguro(req, hosts_autorizados=hosts_autorizados, timeout=timeout) as resp:
        status = getattr(resp, "status", resp.getcode())
        if status == 200:
            raise ErrorHttpOpenImages(
                f"El servidor respondió HTTP 200 a una petición Range ({url}); se aborta para evitar descarga completa"
            )
        if status != 206:
            raise ErrorHttpOpenImages(f"Se esperaba HTTP 206 para lectura por rangos y se obtuvo {status}")

        cl = _parsear_content_length(resp.headers, obligatorio=True)
        assert cl is not None
        if cl > esperado:
            raise ErrorHttpOpenImages(
                f"Content-Length ({cl} bytes) supera el rango pedido ({esperado} bytes)"
            )
        presupuesto.comprobar_disponible(cl)

        tamano_total: int | None = None
        cr = resp.headers.get("Content-Range", "")
        if "/" in cr:
            suf = cr.rsplit("/", 1)[1].strip()
            if suf.isdigit():
                tamano_total = int(suf)

        trozos: list[bytes] = []
        leidos = 0
        while True:
            pedir = min(TAM_BLOQUE_LECTURA, esperado - leidos + 1)
            bloque = resp.read(pedir)
            if not bloque:
                break
            leidos += len(bloque)
            if leidos > esperado:
                raise ErrorHttpOpenImages(
                    f"El cuerpo recibido superó el rango pedido ({esperado} bytes)"
                )
            presupuesto.registrar(len(bloque))
            trozos.append(bloque)
        return b"".join(trozos), tamano_total


def descargar_archivo_acotado(
    url: str,
    destino: Path,
    *,
    presupuesto: PresupuestoBytes,
    max_bytes: int,
    usar_rango: bool = False,
    sha_esperado: str | None = None,
    hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0,
    timeout: int = 60,
) -> Path:
    """Descarga un archivo pequeño completo o un prefijo por rango HTTP (206 obligatorio)."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.is_file():
        parcial = destino.with_suffix(destino.suffix + ".part")
        try:
            if usar_rango:
                datos, _ = leer_rango_http(
                    url,
                    0,
                    max_bytes - 1,
                    presupuesto=presupuesto,
                    hosts_autorizados=hosts_autorizados,
                    timeout=timeout,
                )
                parcial.write_bytes(datos)
            else:
                req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-DataFactory/1.0"})
                with _abrir_http_seguro(req, hosts_autorizados=hosts_autorizados, timeout=timeout) as resp, parcial.open("wb") as out:
                    cl = _parsear_content_length(resp.headers, obligatorio=False)
                    if cl is not None:
                        if cl > max_bytes:
                            raise ErrorHttpOpenImages(
                                f"Content-Length ({cl} bytes) supera el tope del archivo ({max_bytes} bytes)"
                            )
                        presupuesto.comprobar_disponible(cl)
                    leidos = 0
                    while True:
                        bloque = resp.read(TAM_BLOQUE_LECTURA)
                        if not bloque:
                            break
                        leidos += len(bloque)
                        if leidos > max_bytes:
                            raise ErrorHttpOpenImages(
                                f"El archivo superó el tope permitido ({max_bytes} bytes)"
                            )
                        presupuesto.registrar(len(bloque))
                        out.write(bloque)
            os.replace(parcial, destino)
        except Exception:
            parcial.unlink(missing_ok=True)
            raise
    if sha_esperado:
        actual = axiom3.sha256_archivo(destino)
        if actual != sha_esperado:
            raise ValueError(f"{destino.name}: SHA-256 inesperado ({actual} != {sha_esperado})")
    return destino


def leer_cajas_prefijo(ruta_csv: Path, *, truncado: bool = True) -> dict[str, list[dict]]:
    """Lee en streaming las filas de cajas y descarta el último ImageID si el CSV fue cortado por rango."""
    por_imagen: dict[str, list[dict]] = defaultdict(list)
    ultimo_id: str | None = None
    with ruta_csv.open(encoding="utf-8", errors="ignore", newline="") as fh:
        cabecera_linea = fh.readline()
        if not cabecera_linea:
            return por_imagen
        columnas = next(csv.reader([cabecera_linea]))
        for linea in fh:
            if truncado and not linea.endswith("\n"):
                break
            valores = next(csv.reader([linea]))
            if len(valores) < 8:
                continue
            fila = dict(zip(columnas, valores))
            img_id = fila.get("ImageID", "")
            if not img_id:
                continue
            por_imagen[img_id].append(fila)
            ultimo_id = img_id
    if truncado and ultimo_id is not None and len(por_imagen) > 1:
        por_imagen.pop(ultimo_id, None)
    return por_imagen


def _extraer_meta_fila_imagen(fila: dict) -> dict:
    return {
        "License": fila.get("License", "").strip(),
        "Author": fila.get("Author", "").strip(),
        "AuthorProfileURL": fila.get("AuthorProfileURL", "").strip(),
        "OriginalLandingURL": fila.get("OriginalLandingURL", "").strip(),
        "OriginalSize": fila.get("OriginalSize", "").strip(),
        "OriginalMD5": fila.get("OriginalMD5", "").strip(),
        "Rotation": fila.get("Rotation", "").strip(),
        "Thumbnail300KURL": fila.get("Thumbnail300KURL", "").strip(),
    }


def leer_metadatos_imagenes_por_rangos(
    url: str,
    ids_objetivo: set[str],
    particion: str,
    *,
    presupuesto: PresupuestoBytes,
    max_bytes_csv: int = MAX_BYTES_IMAGENES_CSV_F0,
    tam_bloque: int = TAM_BLOQUE_RANGO_CSV,
    hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0,
    timeout: int = 60,
) -> tuple[dict[str, dict], dict]:
    """Lee el CSV oficial de imágenes por rangos HTTP (206) con tope duro y parada temprana.

    Nota empírica verificada sobre train-images-boxable-with-rotation.csv (638 MB): sus filas no siguen
    orden alfabético por ImageID (fila 1: 4fa8054781a4c382). Esta función detiene la lectura en cuanto
    reúne todos los ids_objetivo o alcanza max_bytes_csv (coste máximo en peor caso: archivo completo).
    """
    encontradas: dict[str, dict] = {}
    if not ids_objetivo:
        return encontradas, {"bytes_leidos": 0, "parada": "sin_objetivos"}

    offset = 0
    pendiente = b""
    columnas: list[str] | None = None
    motivo_parada = "tope_max_bytes_csv"

    while offset < max_bytes_csv and len(encontradas) < len(ids_objetivo):
        pedir = min(tam_bloque, max_bytes_csv - offset, presupuesto.restante())
        if pedir <= 0:
            motivo_parada = "presupuesto_agotado"
            break
        try:
            datos, tamano_total = leer_rango_http(
                url,
                offset,
                offset + pedir - 1,
                presupuesto=presupuesto,
                hosts_autorizados=hosts_autorizados,
                timeout=timeout,
            )
        except urllib.error.HTTPError as exc:
            if exc.code == 416:
                motivo_parada = "eof"
                break
            raise
        if not datos:
            motivo_parada = "eof"
            break
        offset += len(datos)
        buffer = pendiente + datos
        lineas = buffer.splitlines(keepends=True)
        if lineas and not lineas[-1].endswith((b"\n", b"\r")):
            pendiente = lineas.pop()
        else:
            pendiente = b""

        for linea_b in lineas:
            texto = linea_b.decode("utf-8", errors="ignore")
            if columnas is None:
                columnas = next(csv.reader([texto]))
                continue
            valores = next(csv.reader([texto]))
            if not valores:
                continue
            fila = dict(zip(columnas, valores))
            img_id = fila.get("ImageID", "")
            if img_id in ids_objetivo:
                if fila.get("Subset") and fila["Subset"] != particion:
                    continue
                encontradas[img_id] = _extraer_meta_fila_imagen(fila)
                if len(encontradas) == len(ids_objetivo):
                    motivo_parada = "todos_encontrados"
                    break

        if len(encontradas) == len(ids_objetivo):
            break
        if tamano_total is not None and offset >= tamano_total:
            motivo_parada = "eof"
            break
        if len(datos) < pedir:
            motivo_parada = "eof"
            break

    if motivo_parada == "eof" and pendiente and columnas is not None and len(encontradas) < len(ids_objetivo):
        valores = next(csv.reader([pendiente.decode("utf-8", errors="ignore")]))
        if valores:
            fila = dict(zip(columnas, valores))
            img_id = fila.get("ImageID", "")
            if img_id in ids_objetivo and (not fila.get("Subset") or fila["Subset"] == particion):
                encontradas[img_id] = _extraer_meta_fila_imagen(fila)

    return encontradas, {
        "bytes_leidos": offset,
        "parada": motivo_parada,
        "encontradas": len(encontradas),
        "solicitadas": len(ids_objetivo),
    }


def _parsear_caja_openimages(fila: dict) -> tuple[float, float, float, float] | None:
    """Convierte XMin/XMax/YMin/YMax a [x, y, ancho, alto] si están en [0, 1] y con área > 0."""
    try:
        xmin = float(fila["XMin"])
        xmax = float(fila["XMax"])
        ymin = float(fila["YMin"])
        ymax = float(fila["YMax"])
    except (KeyError, TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (xmin, xmax, ymin, ymax)):
        return None
    if not (0.0 <= xmin < xmax <= 1.0 and 0.0 <= ymin < ymax <= 1.0):
        return None
    caja = privacidad.desde_openimages(xmin, xmax, ymin, ymax)
    return caja if privacidad.caja_valida(caja) else None


def rotacion_verificada_cero(valor: object) -> bool:
    """Devuelve True solo si el campo Rotation declara explícitamente 0 grados (0 / 0.0)."""
    if valor is None:
        return False
    texto = str(valor).strip()
    if not texto or texto.lower() == "nan":
        return False
    try:
        grados = float(texto)
    except ValueError:
        return False
    return math.isfinite(grados) and grados == 0.0


def seleccionar_candidatos(
    cajas_por_imagen: dict[str, list[dict]],
    meta_imagenes: dict[str, dict],
    mapeo: dict,
    jerarquia: dict,
    *,
    particion: str,
    limite: int,
    semilla: int = SEMILLA_DEFECTO,
) -> tuple[list[dict], dict]:
    """Aplica licencia, autor, orientación verificada (Rotation == 0.0), privacidad conservadora A5 y exclusión S2."""
    mid_a_clase: dict[str, str] = {}
    for clase_tax, lista in mapeo["clases_detalle"].items():
        for elem in lista:
            mid_a_clase[elem["mid"]] = clase_tax

    mids_sens_map = mapeo["sensibles"]["mids"]
    mids_sensibles = expandir_subarbol(jerarquia, set(mids_sens_map.values()))
    mids_rostro = expandir_subarbol(jerarquia, {mids_sens_map["Human face"]}) if "Human face" in mids_sens_map else set()
    mids_cabeza = expandir_subarbol(jerarquia, {mids_sens_map["Human head"]}) if "Human head" in mids_sens_map else set()
    mids_matricula = (
        expandir_subarbol(jerarquia, {mids_sens_map["Vehicle registration plate"]})
        if "Vehicle registration plate" in mids_sens_map
        else set()
    )

    candidatos_ids = [{"conjunto": CONJUNTO, "id": img_id} for img_id in sorted(cajas_por_imagen)]
    no_sellados, desc_sellados, _ = deduplicar.filtrar_exactos(candidatos_ids)
    ids_limpios = [c["id"] for c in no_sellados]

    estad = Counter()
    estad["imagenes_selladas_descartadas"] = len(desc_sellados)
    reg_priv = privacidad.RegistroDescartes()
    por_clase_img: dict[str, list[dict]] = defaultdict(list)

    for img_id in ids_limpios:
        meta = meta_imagenes.get(img_id)
        if not meta:
            estad["imagenes_sin_metadatos"] += 1
            continue
        licencia_raw = (meta.get("License") or "").strip()
        autor_raw = (meta.get("Author") or "").strip()
        if not licencia_raw:
            estad["imagenes_sin_licencia_declarada"] += 1
            continue
        if not autor_raw:
            estad["imagenes_sin_autor"] += 1
            continue
        if licencia_raw != LICENCIA_CC_BY_2:
            estad["imagenes_sin_cc_by_2"] += 1
            continue
        if not rotacion_verificada_cero(meta.get("Rotation")):
            estad["imagenes_rotacion_no_verificada"] += 1
            continue

        filas = cajas_por_imagen[img_id]
        cajas_sensibles: list[privacidad.CajaSensible] = []
        caja_sensible_invalida = False
        for f in filas:
            m = f.get("LabelName", "")
            if m in mids_sensibles:
                caja_s = _parsear_caja_openimages(f)
                if caja_s is None:
                    # Política conservadora A3.2: una anotación sensible con coordenadas inválidas
                    # impide verificar la privacidad de cualquier recorte; se descarta la imagen entera.
                    estad["cajas_coordenadas_invalidas"] += 1
                    estad["imagenes_caja_sensible_invalida"] += 1
                    caja_sensible_invalida = True
                    break
                if m in mids_matricula:
                    tipo = "matricula"
                elif m in mids_rostro:
                    tipo = "rostro"
                elif m in mids_cabeza:
                    tipo = "cabeza"
                else:
                    tipo = "persona"
                cajas_sensibles.append(privacidad.CajaSensible(caja_s, tipo=tipo))

        if caja_sensible_invalida:
            continue

        recortes_ok = []
        clases_en_img = set()
        for f in filas:
            m = f.get("LabelName", "")
            if m not in mid_a_clase:
                continue
            if f.get("Confidence") != "1" or f.get("IsGroupOf") == "1" or f.get("IsDepiction") == "1":
                estad["recortes_grupo_o_dibujo"] += 1
                continue
            caja = _parsear_caja_openimages(f)
            if caja is None:
                estad["cajas_coordenadas_invalidas"] += 1
                continue
            if min(caja[2], caja[3]) < LADO_MIN or caja[2] * caja[3] < AREA_MIN:
                estad["recortes_pequenos"] += 1
                continue
            clase_tax = mid_a_clase[m]
            res_priv = privacidad.evaluar_recorte(caja, cajas_sensibles, clase=clase_tax, registro=reg_priv)
            if res_priv["descartada"]:
                continue
            recortes_ok.append(
                {
                    "clase": clase_tax,
                    "mid_oi": m,
                    "caja": [round(x, 6) for x in caja],
                    "privacidad": res_priv,
                }
            )
            clases_en_img.add(clase_tax)

        if not recortes_ok:
            continue

        tam_orig_raw = (meta.get("OriginalSize") or "").strip()
        tam_orig = int(tam_orig_raw) if tam_orig_raw.isdigit() else None
        entrada = {
            "conjunto": CONJUNTO,
            "id": img_id,
            "particion": particion,
            "licencia": "CC-BY-2.0",
            "licencia_url": licencia_raw,
            "autor": autor_raw,
            "autor_perfil": (meta.get("AuthorProfileURL") or "").strip(),
            "url_origen": meta.get("OriginalLandingURL", ""),
            "original_size": tam_orig,
            "original_md5": (meta.get("OriginalMD5") or "").strip(),
            "rotacion": 0.0,
            "rotacion_verificada": True,
            "tiene_cajas_sensibles": len(cajas_sensibles) > 0,
            "recortes": recortes_ok,
        }
        clase_clave = sorted(clases_en_img)[0]
        por_clase_img[clase_clave].append(entrada)

    rng = np.random.default_rng(semilla)
    colas = {}
    for cl in sorted(por_clase_img):
        lista = sorted(por_clase_img[cl], key=lambda x: x["id"])
        perm = rng.permutation(len(lista)).tolist()
        colas[cl] = [lista[i] for i in perm]

    elegidas: list[dict] = []
    clases_ordenadas = sorted(colas)
    while len(elegidas) < limite and clases_ordenadas:
        siguientes = []
        for cl in clases_ordenadas:
            if len(elegidas) >= limite:
                break
            if colas[cl]:
                elegidas.append(colas[cl].pop(0))
            if colas[cl]:
                siguientes.append(cl)
        clases_ordenadas = siguientes

    elegidas.sort(key=lambda x: x["id"])
    return elegidas, {
        "estadisticas_filtrado": dict(sorted(estad.items())),
        "privacidad": reg_priv.resumen(),
        "clases_candidatas": len(por_clase_img),
    }


def _guardar_recorte_jpeg(im: Image.Image, ruta: Path) -> None:
    """Guarda un recorte JPEG en la ruta dada (punto extensible en pruebas de fallo transaccional)."""
    im.save(ruta, format="JPEG", quality=92)


def _guardar_recortes_en_disco(
    im: Image.Image,
    entrada: dict,
    dir_img: Path,
    *,
    sha256_original: str,
    md5_aplicable: bool,
    md5_original_verificado: bool,
    bytes_original: int,
    solo_recortes: bool,
) -> dict:
    """Aplica minimización y escritura transaccional por imagen sin dejar recortes huérfanos ante error."""
    particion = entrada["particion"]
    img_id = entrada["id"]
    guardar_solo_recortes = solo_recortes or bool(entrada.get("tiene_cajas_sensibles"))
    ancho_orig, alto_orig = im.size
    dhash_original = huellas.a_hex(huellas.dhash(im))
    sufijo_tmp = f".tmp_{img_id}_{os.getpid()}_{threading.get_ident()}"

    if guardar_solo_recortes:
        dir_recortes = dir_img / particion / "recortes"
        dir_recortes.mkdir(parents=True, exist_ok=True)
        dir_tmp = dir_recortes / sufijo_tmp
        dir_tmp.mkdir(parents=True, exist_ok=True)
        pendientes_mover: list[tuple[Path, Path]] = []
        movidos: list[Path] = []
        recortes_guardados: list[dict] = []
        bytes_totales = 0
        try:
            for idx, rec in enumerate(entrada["recortes"]):
                x, y, w, h = rec["caja"]
                x0 = max(0, int(round(x * ancho_orig)))
                y0 = max(0, int(round(y * alto_orig)))
                x1 = min(ancho_orig, max(x0 + 1, int(round((x + w) * ancho_orig))))
                y1 = min(alto_orig, max(y0 + 1, int(round((y + h) * alto_orig))))
                recorte_im = im.crop((x0, y0, x1, y1)).convert("RGB")
                nombre = f"{img_id}_{idx:02d}.jpg"
                rel = f"{particion}/recortes/{nombre}"
                tmp_archivo = dir_tmp / nombre
                destino = dir_recortes / nombre
                _guardar_recorte_jpeg(recorte_im, tmp_archivo)
                tam = tmp_archivo.stat().st_size
                bytes_totales += tam
                pendientes_mover.append((tmp_archivo, destino))
                dhash_rec = huellas.a_hex(huellas.dhash(recorte_im))
                recortes_guardados.append(
                    {
                        **rec,
                        "ruta": rel,
                        "sha256": axiom3.sha256_archivo(tmp_archivo),
                        "dhash": dhash_rec,
                        "dhash64": dhash_rec,
                        "bytes": tam,
                        "ancho": recorte_im.width,
                        "alto": recorte_im.height,
                    }
                )
            for origen, destino in pendientes_mover:
                os.replace(origen, destino)
                movidos.append(destino)
        except Exception:
            for ruta_mov in movidos:
                ruta_mov.unlink(missing_ok=True)
            shutil.rmtree(dir_tmp, ignore_errors=True)
            raise
        finally:
            shutil.rmtree(dir_tmp, ignore_errors=True)

        return {
            **entrada,
            "almacenamiento": "solo_recortes",
            "ruta": recortes_guardados[0]["ruta"],
            "sha256": sha256_original,
            "sha256_original": sha256_original,
            "md5_aplicable": md5_aplicable,
            "md5_original_verificado": md5_original_verificado,
            "bytes_original": bytes_original,
            "dhash": dhash_original,
            "dhash64": dhash_original,
            "bytes": bytes_totales,
            "ancho": ancho_orig,
            "alto": alto_orig,
            "recortes": recortes_guardados,
        }

    # Solo permitido cuando la imagen NO tiene ninguna caja sensible y se desactiva solo_recortes.
    dir_part = dir_img / particion
    dir_part.mkdir(parents=True, exist_ok=True)
    rel = f"{particion}/{img_id}.jpg"
    destino = dir_img / rel
    parcial = dir_part / f"{sufijo_tmp}.jpg"
    try:
        _guardar_recorte_jpeg(im.convert("RGB"), parcial)
        sha_guardado = axiom3.sha256_archivo(parcial)
        tam_guardado = parcial.stat().st_size
        os.replace(parcial, destino)
    except Exception:
        parcial.unlink(missing_ok=True)
        raise
    return {
        **entrada,
        "almacenamiento": "imagen_completa",
        "ruta": rel,
        "sha256": sha256_original,
        "sha256_original": sha256_original,
        "sha256_guardado": sha_guardado,
        "md5_aplicable": md5_aplicable,
        "md5_original_verificado": md5_original_verificado,
        "bytes_original": bytes_original,
        "dhash": dhash_original,
        "dhash64": dhash_original,
        "bytes": tam_guardado,
        "ancho": ancho_orig,
        "alto": alto_orig,
    }


def verificar_original_md5(
    cuerpo: bytes,
    original_md5_b64: str | None,
    original_size: int | None = None,
) -> tuple[bool, bool, bool]:
    """Comprueba OriginalMD5 siguiendo la precisión 2026-12-04 (igual que fabrica/evaluacion/s2_preparar.py).

    - Si OriginalMD5 está vacío -> (True, False, False).
    - Si OriginalSize está informado y difiere de len(cuerpo) (copia reescalada en el bucket) ->
      no descarta la imagen y registra md5_aplicable=False: (True, False, False).
    - Si len(cuerpo) == OriginalSize (o OriginalSize ausente) -> comprueba MD5 base64 y descarta si difiere.

    Devuelve (valido, md5_aplicable, md5_verificado).
    """
    esperado = (original_md5_b64 or "").strip()
    if not esperado:
        return True, False, False
    if original_size is not None and int(original_size) > 0 and len(cuerpo) != int(original_size):
        return True, False, False
    actual = base64.b64encode(hashlib.md5(cuerpo).digest()).decode("ascii")
    coincide = actual == esperado
    return coincide, True, coincide


def descargar_una_imagen(
    entrada: dict,
    dir_img: Path,
    *,
    base_url_imagenes: str,
    presupuesto: PresupuestoBytes,
    hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0,
    max_bytes_imagen: int = MAX_BYTES_POR_IMAGEN,
    solo_recortes: bool = True,
    timeout: int = 30,
) -> tuple[dict | None, str | None]:
    """Descarga una imagen validando host/redirecciones, Content-Type, presupuesto, MD5, SHA-256 original y guardado atómico."""
    particion = entrada["particion"]
    img_id = entrada["id"]
    url = f"{base_url_imagenes.rstrip('/')}/{particion}/{img_id}.jpg"
    validar_host_autorizado(url, hosts_autorizados)

    cuerpo: bytes | None = None
    ultimo_error = "error_desconocido"

    for intento in range(3):
        try:
            presupuesto.comprobar_disponible(1)
            req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-DataFactory/1.0"})
            with _abrir_http_seguro(req, hosts_autorizados=hosts_autorizados, timeout=timeout) as resp:
                ct = (resp.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                if not ct.startswith("image/"):
                    return None, "content_type_invalido"

                cl = _parsear_content_length(resp.headers, obligatorio=False)
                if cl is not None:
                    if cl > max_bytes_imagen:
                        return None, "tamano_imagen_excedido"
                    if cl > presupuesto.restante():
                        return None, "presupuesto_agotado"

                buf = io.BytesIO()
                leidos = 0
                while True:
                    pedir = min(TAM_BLOQUE_LECTURA, max_bytes_imagen - leidos + 1)
                    bloque = resp.read(pedir)
                    if not bloque:
                        break
                    leidos += len(bloque)
                    if leidos > max_bytes_imagen:
                        return None, "tamano_imagen_excedido"
                    presupuesto.registrar(len(bloque))
                    buf.write(bloque)
                cuerpo = buf.getvalue()
                break
        except PermissionError:
            # Una redirección hacia un host no autorizado es siempre un bloqueo fatal.
            raise
        except ErrorHttpOpenImages:
            return None, "presupuesto_agotado"
        except urllib.error.HTTPError as exc:
            ultimo_error = f"http_{exc.code}"
            if 400 <= exc.code < 500:
                return None, ultimo_error
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionResetError,
            ConnectionError,
            http.client.IncompleteRead,
            http.client.HTTPException,
            OSError,
        ) as exc:
            ultimo_error = type(exc).__name__
        if intento < 2:
            time.sleep(0.2 * (intento + 1))

    if cuerpo is None:
        return None, ultimo_error

    sha256_original = hashlib.sha256(cuerpo).hexdigest()
    md5_ok, md5_aplicable, md5_verificado = verificar_original_md5(
        cuerpo, entrada.get("original_md5"), entrada.get("original_size")
    )
    if not md5_ok:
        return None, "md5_original_invalido"

    try:
        with Image.open(io.BytesIO(cuerpo)) as im:
            im.load()
            fila = _guardar_recortes_en_disco(
                im,
                entrada,
                dir_img,
                sha256_original=sha256_original,
                md5_aplicable=md5_aplicable,
                md5_original_verificado=md5_verificado,
                bytes_original=len(cuerpo),
                solo_recortes=solo_recortes,
            )
    except Exception:
        return None, "imagen_corrupta"

    fila["url_descarga"] = url
    return fila, None


def ejecutar(
    salida: Path,
    dir_meta: Path,
    dir_imagenes: Path,
    *,
    particion: str = "train",
    limite: int = 100,
    semilla: int = SEMILLA_DEFECTO,
    bytes_prefijo_cajas: int = MAX_BYTES_PREFIJO_CAJAS_F0,
    max_bytes_imagenes_csv: int = MAX_BYTES_IMAGENES_CSV_F0,
    max_bytes_total: int = MAX_BYTES_TOTAL_F0,
    max_bytes_imagen: int = MAX_BYTES_POR_IMAGEN,
    base_url_imagenes: str | None = None,
    hosts_autorizados: frozenset[str] = HOSTS_AUTORIZADOS_F0,
    urls: dict[str, str] | None = None,
    comprobar_sha_oficiales: bool = True,
    solo_recortes: bool = True,
    ruta_presupuesto: Path = RUTA_PRESUPUESTO,
) -> dict:
    exigir_condiciones_openimages(particion, limite, ruta_presupuesto=ruta_presupuesto)
    if base_url_imagenes is None:
        raise PermissionError(
            "No se especificó --base-url-imagenes autorizado. En F0 el servidor S3 de Open Images "
            "no está autorizado; usa la prueba de humo sin red (humo.py) hasta autorización de F1."
        )
    validar_host_autorizado(base_url_imagenes, hosts_autorizados)

    topes = resolver_topes_efectivos(
        bytes_prefijo_cajas=bytes_prefijo_cajas,
        max_bytes_imagenes_csv=max_bytes_imagenes_csv,
        max_bytes_total=max_bytes_total,
        max_bytes_imagen=max_bytes_imagen,
        ruta_presupuesto=ruta_presupuesto,
    )

    urls_uso = {**URLS_OFICIALES, **(urls or {})}
    presupuesto = PresupuestoBytes(topes["max_bytes_total"])
    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))

    descargar_archivo_acotado(
        urls_uso["clases"],
        dir_meta / "oidv7-class-descriptions-boxable.csv",
        presupuesto=presupuesto,
        max_bytes=min(1 * 1024 * 1024, topes["max_bytes_total"]),
        sha_esperado=SHA256_OFICIALES["oidv7-class-descriptions-boxable.csv"] if comprobar_sha_oficiales else None,
        hosts_autorizados=hosts_autorizados,
    )
    ruta_jer = descargar_archivo_acotado(
        urls_uso["jerarquia"],
        dir_meta / "bbox_labels_600_hierarchy.json",
        presupuesto=presupuesto,
        max_bytes=min(2 * 1024 * 1024, topes["max_bytes_total"]),
        sha_esperado=SHA256_OFICIALES["bbox_labels_600_hierarchy.json"] if comprobar_sha_oficiales else None,
        hosts_autorizados=hosts_autorizados,
    )
    jerarquia = json.loads(ruta_jer.read_text(encoding="utf-8"))

    ruta_cajas = descargar_archivo_acotado(
        urls_uso[f"{particion}_cajas"],
        dir_meta / f"{particion}-annotations-bbox-prefijo.csv",
        presupuesto=presupuesto,
        max_bytes=topes["bytes_prefijo_cajas"],
        usar_rango=True,
        hosts_autorizados=hosts_autorizados,
    )
    cajas_por_img = leer_cajas_prefijo(ruta_cajas, truncado=True)

    meta_imgs, info_meta_csv = leer_metadatos_imagenes_por_rangos(
        urls_uso[f"{particion}_imagenes"],
        set(cajas_por_img),
        particion,
        presupuesto=presupuesto,
        max_bytes_csv=topes["max_bytes_imagenes_csv"],
        hosts_autorizados=hosts_autorizados,
    )

    elegidas, info_sel = seleccionar_candidatos(
        cajas_por_img,
        meta_imgs,
        mapeo,
        jerarquia,
        particion=particion,
        limite=limite,
        semilla=semilla,
    )

    descargadas: list[dict] = []
    errores_descarga: Counter = Counter()

    def _bajar(entrada: dict):
        return descargar_una_imagen(
            entrada,
            dir_imagenes,
            base_url_imagenes=base_url_imagenes,
            presupuesto=presupuesto,
            hosts_autorizados=hosts_autorizados,
            max_bytes_imagen=topes["max_bytes_imagen"],
            solo_recortes=solo_recortes,
        )

    with ThreadPoolExecutor(max_workers=MAX_WORKERS_DESCARGA) as pool:
        for fila, err in pool.map(_bajar, elegidas):
            if err is not None or fila is None:
                errores_descarga[err or "error_desconocido"] += 1
            else:
                descargadas.append(fila)

    descargadas.sort(key=lambda x: x["id"])
    fugas = sellado.fugas(descargadas)
    if fugas:
        raise ValueError(f"Fugas selladas detectadas en Open Images: {fugas[:5]}")

    salida.mkdir(parents=True, exist_ok=True)
    man_ruta = salida / "manifiesto.jsonl"
    man_tmp = salida / ".manifiesto.jsonl.part"
    man_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in descargadas)
    man_tmp.write_text(man_texto, encoding="utf-8")
    os.replace(man_tmp, man_ruta)

    clases_cubiertas = sorted({r["clase"] for f in descargadas for r in f["recortes"]})
    total_recortes = sum(len(f["recortes"]) for f in descargadas)
    total_bytes_disco = sum(f["bytes"] for f in descargadas)

    resumen = {
        "conjunto": CONJUNTO,
        "fase": topes["fase"],
        "particion": particion,
        "semilla": semilla,
        "limite_solicitado": limite,
        "imagenes_candidatas": len(elegidas),
        "imagenes_descargadas": len(descargadas),
        "imagenes_no_disponibles": sum(errores_descarga.values()),
        "errores_descarga_por_tipo": dict(sorted(errores_descarga.items())),
        "recortes_aceptados": total_recortes,
        "clases_cubiertas": len(clases_cubiertas),
        "bytes_guardados_disco": total_bytes_disco,
        "bytes_transferidos_http": presupuesto.consumidos,
        "tope_bytes_http": topes["max_bytes_total"],
        "tope_prefijo_cajas_bytes": topes["bytes_prefijo_cajas"],
        "tope_imagenes_csv_bytes": topes["max_bytes_imagenes_csv"],
        "tope_imagen_bytes": topes["max_bytes_imagen"],
        "tope_presupuesto_fase_bytes": topes["tope_presupuesto_fase_bytes"],
        "topes_acotados_por_fase": topes["topes_acotados_por_fase"],
        "margen_bloques_en_vuelo_bytes": MAX_WORKERS_DESCARGA * TAM_BLOQUE_LECTURA,
        "fugas_sellados": len(fugas),
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        "lectura_csv_imagenes": info_meta_csv,
        **info_sel,
    }
    res_tmp = salida / ".resumen.json.part"
    res_tmp.write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(res_tmp, salida / "resumen.json")
    return resumen


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--particion", default="train", help="Partición autorizada: train o validation (nunca test)")
    ap.add_argument("--limite", type=int, default=100, help="Número máximo de imágenes (<= 200 en F0)")
    ap.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO)
    ap.add_argument("--bytes-prefijo-cajas", type=int, default=MAX_BYTES_PREFIJO_CAJAS_F0)
    ap.add_argument("--max-bytes-imagenes-csv", type=int, default=MAX_BYTES_IMAGENES_CSV_F0)
    ap.add_argument("--max-bytes-total", type=int, default=MAX_BYTES_TOTAL_F0)
    ap.add_argument("--max-bytes-imagen", type=int, default=MAX_BYTES_POR_IMAGEN)
    ap.add_argument("--base-url-imagenes", default=None, help="URL base autorizada para imágenes (pendiente de F1)")
    ap.add_argument("--salida", type=Path, default=RAIZ / "fabrica" / "datos" / "salida" / "openimages-humo")
    ap.add_argument("--metadatos", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "meta")
    ap.add_argument("--imagenes", type=Path, default=RAIZ / "fabrica" / "datos" / "local" / "openimages-v7" / "imagenes")
    args = ap.parse_args()
    res = ejecutar(
        args.salida.resolve(),
        args.metadatos.resolve(),
        args.imagenes.resolve(),
        particion=args.particion,
        limite=args.limite,
        semilla=args.semilla,
        bytes_prefijo_cajas=args.bytes_prefijo_cajas,
        max_bytes_imagenes_csv=args.max_bytes_imagenes_csv,
        max_bytes_total=args.max_bytes_total,
        max_bytes_imagen=args.max_bytes_imagen,
        base_url_imagenes=args.base_url_imagenes,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
