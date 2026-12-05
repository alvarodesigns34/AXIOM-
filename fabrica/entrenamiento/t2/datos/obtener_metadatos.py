"""Obtiene los seis metadatos oficiales de T2-X por HTTPS y verifica sus tamaños."""

import argparse
import os
from urllib.request import Request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from preparar_t2x import META, METADATOS, LOCAL, exigir_autorizacion, exigir_ruta, oi, verificar_metadatos
from reconstruir_recortes import reintentar

FUENTES = {"clases.csv": "clases", "jerarquia.json": "jerarquia",
           "validation-imagenes.csv": "validation_imagenes", "validation-cajas.csv": "validation_cajas",
           "train-imagenes.csv": "train_imagenes", "train-cajas.csv": "train_cajas"}
BLOQUE = 8 * 1024**2
HOSTS = frozenset({"storage.googleapis.com"})


def obtener(destino, trabajadores):
    limite = exigir_autorizacion()
    destino.mkdir(parents=True, exist_ok=True)
    presupuesto = oi.PresupuestoBytes(min(sum(METADATOS.values()) * 2, limite))
    with ThreadPoolExecutor(trabajadores) as cola:
        for nombre, fuente in FUENTES.items():
            ruta = destino / nombre
            if ruta.exists():
                continue
            tamano = METADATOS[nombre]
            url = oi.URLS_OFICIALES[fuente]
            temporal = ruta.with_suffix(".por-rangos")
            with temporal.open("wb") as f:
                # Cada trabajador escribe en su propio desplazamiento dentro del archivo.
                def bloque(inicio):
                    fin = min(inicio + BLOQUE, tamano) - 1

                    def leer():
                        req = Request(url, headers={"Range": f"bytes={inicio}-{fin}"})
                        with oi._abrir_http_seguro(req, hosts_autorizados=HOSTS, timeout=60) as resp:
                            if resp.status != 206 or resp.headers.get("Content-Range") != f"bytes {inicio}-{fin}/{tamano}":
                                raise ValueError(f"{nombre}: Content-Range incompatible con el bloque")
                            datos = resp.read(fin - inicio + 2)
                        presupuesto.registrar(len(datos))
                        if len(datos) != fin - inicio + 1:
                            raise ValueError(f"{nombre}: longitud del bloque inesperada")
                        return datos

                    datos = reintentar(leer)
                    if os.pwrite(f.fileno(), datos, inicio) != len(datos):
                        raise OSError("Escritura incompleta de metadatos")

                for _ in cola.map(bloque, range(0, tamano, BLOQUE)):
                    pass
            temporal.replace(ruta)
            print(f"{nombre}: {tamano} bytes", flush=True)
    for nombre, firma in verificar_metadatos(destino).items():
        print(f"{firma['sha256']}  {nombre}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--salida", type=Path, default=META)
    p.add_argument("--trabajadores", type=int, default=8)
    a = p.parse_args()
    if not 1 <= a.trabajadores <= 12:
        p.error("Elige entre 1 y 12 conexiones simultáneas")
    obtener(exigir_ruta(a.salida, LOCAL), a.trabajadores)
