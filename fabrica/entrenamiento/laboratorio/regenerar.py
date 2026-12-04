"""Vectoriza recortes certificados que ya se regeneraron localmente. Sin red."""
from contextlib import ExitStack
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, process_time
import hashlib
import json
import resource

import numpy as np

from paquetes import ESPACIO, MODELO
from receta import RAIZ, axiom3, entorno, escribir_json, exigir_ruta, leer_json

SUBCARPETA = "regenerado"


def ruta_recorte(base, fila):
    if fila["conjunto"] == "core50":
        return exigir_ruta(base / "core50" / fila["id"], base)
    nombre = fila["id"].replace("#", "_") + ".png"
    return exigir_ruta(base / "openimages-v7" / fila["particion"] / "recortes" / nombre, base)


def escribir_vectores(carpeta, filas, recortes, extractor, limite_bytes):
    """Procesa una fila por inferencia y verifica el PNG exacto que consume el extractor."""
    consumidos = len(filas) * 384 * np.dtype("<f4").itemsize
    if consumidos > limite_bytes:
        raise ValueError("La matriz supera el presupuesto de datos del trabajo")
    with ExitStack() as recursos:
        matriz = np.lib.format.open_memmap(carpeta / "vectores.npy", mode="w+", dtype="<f4",
                                          shape=(len(filas), 384))
        indice = recursos.enter_context((carpeta / "vectores.jsonl").open("x", encoding="utf-8"))
        for i, fila in enumerate(filas):
            ruta = ruta_recorte(recortes, fila)
            if ruta.stat().st_size > min(16 * 1024**2, limite_bytes - consumidos):
                raise ValueError(f"Tamaño de recorte inesperado para {fila['id']}")
            datos = ruta.read_bytes()
            consumidos += len(datos)
            if consumidos > limite_bytes:
                raise ValueError("Los recortes superan el presupuesto de datos del trabajo")
            if hashlib.sha256(datos).hexdigest() != fila["sha256"]:
                raise ValueError(f"El SHA-256 del recorte no coincide para {fila['id']}")
            with BytesIO(datos) as entrada:
                v = extractor([entrada], lote=1)
            norma = np.linalg.norm(v)
            if v.shape != (1, 384) or not np.isfinite(norma) or norma < 1e-8:
                raise ValueError(f"CLS inválido para {fila['id']}")
            matriz[i] = v[0]
            indice.write(json.dumps({"id": fila["id"]}, ensure_ascii=False) + "\n")
        matriz.flush()

    def firma(nombre):
        return {"ruta": nombre, "sha256": axiom3.sha256_archivo(carpeta / nombre)}

    escribir_json(carpeta / "vectores.json", {
        "espacio": ESPACIO, "modelo": MODELO, "dimension": 384, "filas": len(filas),
        "normalizada_l2": False, "aumento": "ninguno",
        "conjuntos": sorted({f["conjunto"] for f in filas}),
        "npy": firma("vectores.npy"), "ids": firma("vectores.jsonl"),
    })
    return consumidos - matriz.nbytes


def regenerar(carpeta, recortes, filas, registro_sha256, limite_bytes):
    from reproducir_f1 import Extractor

    final = carpeta / SUBCARPETA
    if final.exists():
        raise FileExistsError("Usa el paquete regenerado existente o prepara otro directorio de registro limpio")
    inicio, reloj = process_time(), monotonic()
    ficha = leer_json(RAIZ / "coordinacion/registro/modelos/base-dinov2s-q8.json")
    with TemporaryDirectory(prefix="regeneracion-", dir=carpeta) as temporal:
        destino = Path(temporal) / SUBCARPETA
        destino.mkdir()
        bytes_recortes = escribir_vectores(destino, filas, recortes, Extractor(hilos=1), limite_bytes)
        escribir_json(destino / "regeneracion.json", {
            "registro_sha256": registro_sha256,
            "cabecera_local_sha256": axiom3.sha256_archivo(destino / "vectores.json"),
            "extractor_sha256": ficha["artefactos"][0]["sha256"], "lote": 1, "hilos_ort": 1,
            "recortes_sha256_verificados": len(filas), "bytes_recortes": bytes_recortes, "bytes_red": 0,
            "entorno": entorno(("numpy", "onnxruntime", "pillow"), ()),
            "cpu_s": process_time() - inicio, "pared_s": monotonic() - reloj,
            "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        })
        destino.rename(final)
