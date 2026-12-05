"""Precalcula en varios procesos el punto de reanudación de `regenerar.py` para el espacio activo del plan.

Cada proceso usa el mismo `reproducir_f1.Extractor`, con un hilo de ORT y lote 1, y la misma entrada (los bytes del
PNG verificado por SHA-256). Así cada vector es idéntico al que calcularía la regeneración secuencial. Solo cambia
el reparto del trabajo. El resultado se guarda en el formato de checkpoint que `regenerar.cargar_parcial` ya acepta
y verifica: identidad del registro y del extractor, subsecuencia de ids y cabecera firmada. `regenerar` reutiliza
esos vectores y vuelve a comprobar el SHA-256 de cada recorte.

    python precalcular_paralelo.py REGISTRO RECEPCION RECORTES [--procesos 4]
"""
from __future__ import annotations

import argparse
import hashlib
import resource
from io import BytesIO
from multiprocessing import Pool
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, process_time

import numpy as np

import paquetes
from receta import RAIZ, axiom3, escribir_json, exigir_ruta, leer_json
from regenerar import PARCIAL, escribir_vectores, identidad_cls, ruta_recorte

_ext = None


def _inicio(clave):
    global _ext
    from reproducir_f1 import Extractor
    _ext = Extractor(hilos=1, clave=clave)


def _uno(tarea):
    ruta, sha = tarea
    datos = Path(ruta).read_bytes()
    if hashlib.sha256(datos).hexdigest() != sha:
        raise ValueError(f"SHA-256 distinto: {ruta}")
    with BytesIO(datos) as entrada:
        return _ext([entrada], lote=1)[0]


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("registro"); p.add_argument("recepcion"); p.add_argument("recortes")
    p.add_argument("--procesos", type=int, default=4)
    a = p.parse_args()
    plan = leer_json(Path(__file__).with_name("plan-f2.json"))
    paquetes.usar_representacion(plan.get("representacion", "cls"))
    carpeta = exigir_ruta(a.registro, paquetes.LOCAL)
    recortes = exigir_ruta(a.recortes, paquetes.LOCAL)
    evidencia = paquetes.recepcion_integrada(a.recepcion, "F2-T1")
    filas, digest = paquetes.registro(carpeta, evidencia, plan["pliegues"])
    ficha = leer_json(RAIZ / "coordinacion/registro/modelos" / paquetes.FICHA)
    dimension = ficha["interfaz"]["salida"]["dimension"]
    identidad = identidad_cls(digest, ficha["artefactos"][0]["sha256"])
    final = carpeta / PARCIAL
    if final.exists():
        raise FileExistsError(f"Ya existe {final}")
    inicio, reloj = process_time(), monotonic()
    tareas = [(str(ruta_recorte(recortes, f)), f["sha256"]) for f in filas]
    with Pool(a.procesos, initializer=_inicio, initargs=(paquetes.MODELO,)) as pool:
        vectores = pool.map(_uno, tareas, chunksize=16)
    precalculados = {f["id"]: v for f, v in zip(filas, vectores)}
    hijos = resource.getrusage(resource.RUSAGE_CHILDREN)
    with TemporaryDirectory(prefix="checkpoint-paralelo-", dir=carpeta) as temporal:
        destino = Path(temporal) / PARCIAL
        destino.mkdir()
        # Mismo escritor que la regeneración: vuelve a verificar cada PNG y reutiliza los vectores calculados.
        bytes_recortes = escribir_vectores(destino, filas, recortes, None, 10**12, dimension, precalculados)
        meta = {"identidad": identidad, "ids": [f["id"] for f in filas], "bytes_recortes": bytes_recortes,
                "cabecera_sha256": axiom3.sha256_archivo(destino / "vectores.json"),
                "cls_reutilizados": 0, "procesos": a.procesos,
                "cpu_s": process_time() - inicio + hijos.ru_utime + hijos.ru_stime,
                "pared_s": monotonic() - reloj, "rss_max_kib": hijos.ru_maxrss}
        escribir_json(destino / "checkpoint.json", meta)
        destino.rename(final)
    print(f"{len(filas)} vectores de {dimension} componentes en {meta['pared_s']:.0f} s")


if __name__ == "__main__":
    principal()
