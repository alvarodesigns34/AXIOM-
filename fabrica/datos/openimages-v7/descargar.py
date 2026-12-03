"""Receta endurecida de descarga selectiva y manifiesto de Open Images V7 (carril antigravity, A3.1).

Garantías aplicadas en código:
1. Partición: solo permite 'train' y 'validation'; rechaza 'test' (reservada para S2 sellado).
2. Red autorizada: en F0 solo se permite 'storage.googleapis.com' (el servidor de imágenes S3 no está
   autorizado todavía y requiere autorización expresa de F1).
3. Lectura por rangos HTTP estricta (206 obligatorio): tanto el prefijo de cajas como el CSV de imágenes
   de train se leen por rangos HTTP acotados con comprobación obligatoria de HTTP 206, Content-Length
   <= rango pedido y parada temprana al encontrar todos los ImageID o alcanzar el tope declarado.
4. Topes efectivos de transferencia: máximo por imagen (20 MB por defecto), tope total compartido entre
   hilos (250 MB por defecto en F0 << 2 GB) y validación obligatoria de Content-Type image/*.
5. Resiliencia de red (R5): captura HTTPError, URLError, TimeoutError, ConnectionResetError,
   http.client.IncompleteRead y OSError sin tumbar el pool, registrando imagenes_no_disponibles y desglose.
6. Metadatos y coordenadas: distingue License ausente, Author ausente y License != CC BY 2.0; valida y
   contabiliza filas de cajas con coordenadas fuera de [0, 1] o invertidas.
7. Privacidad A5 y minimización: aplica intersección cero (> 0) para Human face, Human head y Vehicle
   registration plate, y solape >= 0,1 para el resto del subárbol humano; si una imagen tiene cualquier
   caja sensible, nunca guarda la imagen completa en disco — solo guarda los recortes aceptados.
"""
from __future__ import annotations

import argparse
import csv
import http.client
import io
import json
import math
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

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
import privacidad  # noqa: E402
import sellado  # noqa: E402

CONJUNTO = "openimages-v7"
LICENCIA_CC_BY_2 = "https://creativecommons.org/licenses/by/2.0/"
SEMILLA_DEFECTO = 20261203
MAX_IMAGENES_F0 = 200
MAX_BYTES_POR_IMAGEN = 20 * 1024 * 1024  # 20 MB por imagen
MAX_BYTES_PREFIJO_CAJAS_F0 = 16 * 1024 * 1024  # 16 MB
MAX_BYTES_IMAGENES_CSV_F0 = 64 * 1024 * 1024  # 64 MB por rangos en F0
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
    """Rechaza cualquier URL cuyo host no esté en la lista autorizada."""
    partes = urlparse(url)
    host = (partes.hostname or "").lower()
    if partes.scheme not in ("http", "https") or not host:
        raise ErrorHttpOpenImages(f"URL inválida: {url!r}")
    if host not in hosts_autorizados:
        raise PermissionError(
            f"Host «{host}» no autorizado en F0 (autorizados: {sorted(hosts_autorizados)}). "
            "La descarga masiva desde servidores de imágenes externos requiere autorización de F1."
        )
    return host


def exigir_condiciones_openimages(particion: str, limite: int) -> dict:
    """Comprueba la ficha base-openimages-v7 y las restricciones de partición y cupo F0."""
    if particion not in ("train", "validation"):
        raise PermissionError(
            f"Partición «{particion}» prohibida: test está reservada para S2 sellado."
        )
    if limite < 1 or limite > MAX_IMAGENES_F0:
        raise ValueError(
            f"En F0 el límite de descarga debe estar entre 1 y {MAX_IMAGENES_F0} imágenes (recibido {limite})."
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
    """Lee un rango HTTP exigiendo código 206, Content-Length <= rango y tope de presupuesto.

    Devuelve (bytes_leidos, tamano_total_si_consta_en_Content_Range).
    """
    validar_host_autorizado(url, hosts_autorizados)
    if inicio < 0 or fin < inicio:
        raise ErrorHttpOpenImages(f"Rango inválido: {inicio}-{fin}")
    esperado = fin - inicio + 1
    presupuesto.comprobar_disponible(1)

    req = urllib.request.Request(
        url,
        headers={"Range": f"bytes={inicio}-{fin}", "User-Agent": "AXIOM3-DataFactory/1.0"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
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
            pedir = min(65536, esperado - leidos + 1)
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
                validar_host_autorizado(url, hosts_autorizados)
                req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-DataFactory/1.0"})
                with urllib.request.urlopen(req, timeout=timeout) as resp, parcial.open("wb") as out:
                    cl = _parsear_content_length(resp.headers, obligatorio=False)
                    if cl is not None:
                        if cl > max_bytes:
                            raise ErrorHttpOpenImages(
                                f"Content-Length ({cl} bytes) supera el tope del archivo ({max_bytes} bytes)"
                            )
                        presupuesto.comprobar_disponible(cl)
                    leidos = 0
                    while True:
                        bloque = resp.read(65536)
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
            # Si fue truncado por rango, una línea sin salto final puede estar cortada a mitad.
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
        # Descarta todas las filas del último ImageID porque puede estar incompleto (privacidad).
        por_imagen.pop(ultimo_id, None)
    return por_imagen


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

    Nota empírica verificada sobre train-images-boxable-with-rotation.csv: a diferencia del CSV de
    cajas, sus filas no siguen orden alfabético por ImageID (fila 1: 4fa8054781a4c382). Por ello,
    esta función detiene la lectura en cuanto reúne todos los ids_objetivo o alcanza max_bytes_csv.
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
                encontradas[img_id] = {
                    "License": fila.get("License", "").strip(),
                    "Author": fila.get("Author", "").strip(),
                    "OriginalLandingURL": fila.get("OriginalLandingURL", "").strip(),
                    "Rotation": fila.get("Rotation", "").strip(),
                    "Thumbnail300KURL": fila.get("Thumbnail300KURL", "").strip(),
                }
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

    # Procesa última línea sin salto al llegar a EOF.
    if motivo_parada == "eof" and pendiente and columnas is not None and len(encontradas) < len(ids_objetivo):
        valores = next(csv.reader([pendiente.decode("utf-8", errors="ignore")]))
        if valores:
            fila = dict(zip(columnas, valores))
            img_id = fila.get("ImageID", "")
            if img_id in ids_objetivo and (not fila.get("Subset") or fila["Subset"] == particion):
                encontradas[img_id] = {
                    "License": fila.get("License", "").strip(),
                    "Author": fila.get("Author", "").strip(),
                    "OriginalLandingURL": fila.get("OriginalLandingURL", "").strip(),
                    "Rotation": fila.get("Rotation", "").strip(),
                    "Thumbnail300KURL": fila.get("Thumbnail300KURL", "").strip(),
                }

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
    """Aplica licencia y autor por imagen, coordenadas válidas, privacidad endurecida A5 y exclusión S2."""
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

        filas = cajas_por_imagen[img_id]
        cajas_sensibles: list[privacidad.CajaSensible] = []
        for f in filas:
            m = f.get("LabelName", "")
            if m in mids_sensibles:
                caja_s = _parsear_caja_openimages(f)
                if caja_s is None:
                    estad["cajas_coordenadas_invalidas"] += 1
                    continue
                if m in mids_matricula:
                    tipo = "matricula"
                elif m in mids_rostro:
                    tipo = "rostro"
                elif m in mids_cabeza:
                    tipo = "cabeza"
                else:
                    tipo = "persona"
                cajas_sensibles.append(privacidad.CajaSensible(caja_s, tipo=tipo))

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

        entrada = {
            "conjunto": CONJUNTO,
            "id": img_id,
            "particion": particion,
            "licencia": "CC-BY-2.0",
            "licencia_url": licencia_raw,
            "autor": autor_raw,
            "url_origen": meta.get("OriginalLandingURL", ""),
            "rotacion": meta.get("Rotation", ""),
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


def _guardar_recortes_en_disco(
    im: Image.Image,
    entrada: dict,
    dir_img: Path,
    *,
    solo_recortes: bool,
) -> dict:
    """Aplica minimización: si hay cajas sensibles (o solo_recortes=True), guarda únicamente los recortes."""
    particion = entrada["particion"]
    img_id = entrada["id"]
    guardar_solo_recortes = solo_recortes or bool(entrada.get("tiene_cajas_sensibles"))
    ancho_orig, alto_orig = im.size

    if guardar_solo_recortes:
        recortes_guardados = []
        bytes_totales = 0
        for idx, rec in enumerate(entrada["recortes"]):
            x, y, w, h = rec["caja"]
            x0 = max(0, int(round(x * ancho_orig)))
            y0 = max(0, int(round(y * alto_orig)))
            x1 = min(ancho_orig, max(x0 + 1, int(round((x + w) * ancho_orig))))
            y1 = min(alto_orig, max(y0 + 1, int(round((y + h) * alto_orig))))
            recorte_im = im.crop((x0, y0, x1, y1)).convert("RGB")
            rel = f"{particion}/recortes/{img_id}_{idx:02d}.jpg"
            destino = dir_img / rel
            destino.parent.mkdir(parents=True, exist_ok=True)
            parcial = destino.with_suffix(".jpg.part")
            recorte_im.save(parcial, format="JPEG", quality=92)
            os.replace(parcial, destino)
            tam = destino.stat().st_size
            bytes_totales += tam
            recortes_guardados.append(
                {
                    **rec,
                    "ruta": rel,
                    "sha256": axiom3.sha256_archivo(destino),
                    "dhash64": deduplicar.dhash64_hex(recorte_im),
                    "bytes": tam,
                    "ancho": recorte_im.width,
                    "alto": recorte_im.height,
                }
            )
        return {
            **entrada,
            "almacenamiento": "solo_recortes",
            "ruta": recortes_guardados[0]["ruta"],
            "sha256": recortes_guardados[0]["sha256"],
            "dhash64": recortes_guardados[0]["dhash64"],
            "bytes": bytes_totales,
            "ancho": ancho_orig,
            "alto": alto_orig,
            "recortes": recortes_guardados,
        }

    # Solo permitido cuando la imagen NO tiene ninguna caja sensible y se desactiva solo_recortes.
    rel = f"{particion}/{img_id}.jpg"
    destino = dir_img / rel
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_suffix(".jpg.part")
    im.convert("RGB").save(parcial, format="JPEG", quality=92)
    os.replace(parcial, destino)
    return {
        **entrada,
        "almacenamiento": "imagen_completa",
        "ruta": rel,
        "sha256": axiom3.sha256_archivo(destino),
        "dhash64": deduplicar.dhash64_hex(im),
        "bytes": destino.stat().st_size,
        "ancho": ancho_orig,
        "alto": alto_orig,
    }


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
    """Descarga una imagen con tope por imagen, Content-Type, presupuesto total y minimización.

    Devuelve (fila_manifiesto, None) o (None, motivo_error). No propaga errores transitorios al pool.
    """
    particion = entrada["particion"]
    img_id = entrada["id"]
    url = f"{base_url_imagenes.rstrip('/')}/{particion}/{img_id}.jpg"
    # La validación de host autorizado sí es fatal (nunca debe contactar hosts no autorizados).
    validar_host_autorizado(url, hosts_autorizados)

    cuerpo: bytes | None = None
    ultimo_error = "error_desconocido"

    for intento in range(3):
        try:
            presupuesto.comprobar_disponible(1)
            req = urllib.request.Request(url, headers={"User-Agent": "AXIOM3-DataFactory/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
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
                    pedir = min(65536, max_bytes_imagen - leidos + 1)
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

    try:
        with Image.open(io.BytesIO(cuerpo)) as im:
            im.load()
            fila = _guardar_recortes_en_disco(im, entrada, dir_img, solo_recortes=solo_recortes)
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
) -> dict:
    exigir_condiciones_openimages(particion, limite)
    if base_url_imagenes is None:
        raise PermissionError(
            "No se especificó --base-url-imagenes autorizado. En F0 el servidor S3 de Open Images "
            "no está autorizado; usa la prueba de humo sin red (humo.py) hasta autorización de F1."
        )
    validar_host_autorizado(base_url_imagenes, hosts_autorizados)

    urls_uso = {**URLS_OFICIALES, **(urls or {})}
    presupuesto = PresupuestoBytes(max_bytes_total)
    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))

    descargar_archivo_acotado(
        urls_uso["clases"],
        dir_meta / "oidv7-class-descriptions-boxable.csv",
        presupuesto=presupuesto,
        max_bytes=1 * 1024 * 1024,
        sha_esperado=SHA256_OFICIALES["oidv7-class-descriptions-boxable.csv"] if comprobar_sha_oficiales else None,
        hosts_autorizados=hosts_autorizados,
    )
    ruta_jer = descargar_archivo_acotado(
        urls_uso["jerarquia"],
        dir_meta / "bbox_labels_600_hierarchy.json",
        presupuesto=presupuesto,
        max_bytes=2 * 1024 * 1024,
        sha_esperado=SHA256_OFICIALES["bbox_labels_600_hierarchy.json"] if comprobar_sha_oficiales else None,
        hosts_autorizados=hosts_autorizados,
    )
    jerarquia = json.loads(ruta_jer.read_text(encoding="utf-8"))

    ruta_cajas = descargar_archivo_acotado(
        urls_uso[f"{particion}_cajas"],
        dir_meta / f"{particion}-annotations-bbox-prefijo.csv",
        presupuesto=presupuesto,
        max_bytes=bytes_prefijo_cajas,
        usar_rango=True,
        hosts_autorizados=hosts_autorizados,
    )
    cajas_por_img = leer_cajas_prefijo(ruta_cajas, truncado=True)

    meta_imgs, info_meta_csv = leer_metadatos_imagenes_por_rangos(
        urls_uso[f"{particion}_imagenes"],
        set(cajas_por_img),
        particion,
        presupuesto=presupuesto,
        max_bytes_csv=max_bytes_imagenes_csv,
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
            max_bytes_imagen=max_bytes_imagen,
            solo_recortes=solo_recortes,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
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
    man_texto = "".join(json.dumps(f, ensure_ascii=False) + "\n" for f in descargadas)
    man_ruta.write_text(man_texto, encoding="utf-8")

    clases_cubiertas = sorted({r["clase"] for f in descargadas for r in f["recortes"]})
    total_recortes = sum(len(f["recortes"]) for f in descargadas)
    total_bytes_disco = sum(f["bytes"] for f in descargadas)

    resumen = {
        "conjunto": CONJUNTO,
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
        "tope_bytes_http": max_bytes_total,
        "fugas_sellados": len(fugas),
        "manifiesto_sha256": axiom3.sha256_archivo(man_ruta),
        "lectura_csv_imagenes": info_meta_csv,
        **info_sel,
    }
    (salida / "resumen.json").write_text(json.dumps(resumen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return resumen


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--particion", default="train", help="Partición autorizada: train o validation (nunca test)")
    ap.add_argument("--limite", type=int, default=100, help="Número máximo de imágenes (<= 200 en F0)")
    ap.add_argument("--semilla", type=int, default=SEMILLA_DEFECTO)
    ap.add_argument("--bytes-prefijo-cajas", type=int, default=MAX_BYTES_PREFIJO_CAJAS_F0)
    ap.add_argument("--max-bytes-imagenes-csv", type=int, default=MAX_BYTES_IMAGENES_CSV_F0)
    ap.add_argument("--max-bytes-total", type=int, default=MAX_BYTES_TOTAL_F0)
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
        base_url_imagenes=args.base_url_imagenes,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
