"""Recupera solo los fotogramas de ajuste certificados en T1d desde el origen CORe50."""

import hashlib
import re
import struct
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from PIL import Image

from preparar_t2x import FABRICA, LOCAL, RAIZ, exigir_autorizacion, exigir_ruta, filas_json
import axiom3
import huellas
from receta import escribir_json, leer_json
from reconstruir_recortes import URL_CORE50, guardar, reintentar, ya_verificado
from red_segura import ArchivoRemoto, Cliente


class RangosExactos(ArchivoRemoto):
    """Lee la tabla de contenidos sin redondear hacia los datos de las imágenes."""

    def read(self, n=-1):
        restante = self.tam - self.pos
        n = restante if n < 0 else min(restante, n)
        inicio = self.pos
        self.pos += max(0, n)
        return b"".join(
            reintentar(lambda a=a: self.c.obtener(self.url, (a, min(a + self.bloque, inicio + n) - 1)))
            for a in range(inicio, inicio + n, self.bloque)
        )


def extraer(archivo, info):
    inicio = info.header_offset
    c, url = archivo.c, archivo.url
    cabecera = reintentar(lambda: c.obtener(url, (inicio, inicio + 29)))
    if cabecera[:4] != b"PK\x03\x04" or info.compress_size < 1:
        raise ValueError("Cabecera local de CORe50 inválida")
    nombre_bytes, extras = struct.unpack_from("<HH", cabecera, 26)
    inicio += 30 + nombre_bytes + extras
    fin = inicio + info.compress_size - 1
    if fin >= archivo.tam:
        raise ValueError("La entrada del archivo CORe50 excede el archivo")
    comprimido = reintentar(lambda: c.obtener(url, (inicio, fin)))
    if info.compress_type == zipfile.ZIP_STORED:
        datos = comprimido
    elif info.compress_type == zipfile.ZIP_DEFLATED:
        datos = zlib.decompress(comprimido, -15)
    else:
        raise ValueError("Compresión CORe50 no admitida")
    if len(datos) != info.file_size or zlib.crc32(datos) != info.CRC:
        raise ValueError("La entrada CORe50 tiene un CRC o tamaño distinto")
    return datos


def recuperar():
    exigir_autorizacion()
    axiom3.exigir_uso("core50", "entrenamiento")
    recepcion = leer_json(RAIZ / "coordinacion/solicitudes/claude-20261205-recepcion-t1d.json")
    manifiesto = FABRICA / "evaluacion/registro-t1d/manifiesto.jsonl"
    if axiom3.sha256_archivo(manifiesto) != recepcion["digests"]["manifiesto.jsonl"]:
        raise ValueError("El manifiesto T1d difiere de su recepción")
    filas = [f for f in filas_json(manifiesto) if f["conjunto"] == "core50"]
    destino = LOCAL / "t2x" / "core50"
    pendientes = []
    for f in filas:
        if (f["particion"] != "entrenamiento" or f["sesion"] not in (1, 2, 4, 5, 6)
                or not re.fullmatch(rf"s{f['sesion']}/o[0-9]+/C_[0-9_]+\.png", f["id"])):
            raise PermissionError("Fotograma fuera del ajuste certificado")
        ruta = exigir_ruta(destino / f["id"], destino)
        if not ya_verificado(ruta, f):
            pendientes.append((f, ruta))
    cliente = Cliente({"bias.csr.unibo.it"}, 120 * 1024**2, 1024**2, esquemas=("http",))
    if pendientes:
        remoto = RangosExactos(cliente, URL_CORE50)
        with zipfile.ZipFile(remoto) as zf:
            entradas = {f["id"]: zf.getinfo(f"core50_128x128/{f['id']}") for f, _ in pendientes}

        def una(tarea):
            fila, ruta = tarea
            datos = extraer(remoto, entradas[fila["id"]])
            if hashlib.sha256(datos).hexdigest() != fila["sha256"]:
                raise ValueError("SHA-256 de fotograma CORe50 distinto del certificado")
            with Image.open(BytesIO(datos)) as im:
                if huellas.a_hex(huellas.dhash(im)) != fila["dhash"]:
                    raise ValueError("dHash de fotograma CORe50 distinto del certificado")
            guardar(ruta, datos, fila)

        with ThreadPoolExecutor(8) as cola:
            for n, _ in enumerate(cola.map(una, pendientes), start=1):
                if n % 100 == 0:
                    print(f"{n}/{len(pendientes)} fotogramas de ajuste verificados", flush=True)
    escribir_json(destino / "recuperacion.json", {
        "filas": filas, "bytes_recibidos": cliente.total, "manifiesto_t1d_sha256": recepcion["digests"]["manifiesto.jsonl"],
    })
    print(f"{len(filas)} fotogramas disponibles", flush=True)


if __name__ == "__main__":
    recuperar()
