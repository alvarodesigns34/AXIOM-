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

import paquetes
from paquetes import cargar_matriz
from receta import axiom3, entorno, escribir_json, exigir_ruta, leer_json

SUBCARPETA = "regenerado"
PARCIAL = "cls-verificados"


def ruta_recorte(base, fila):
    if fila["conjunto"] == "core50":
        return exigir_ruta(base / "core50" / fila["id"], base)
    nombre = fila["id"].replace("#", "_") + ".png"
    return exigir_ruta(base / "openimages-v7" / fila["particion"] / "recortes" / nombre, base)


def escribir_vectores(carpeta, filas, recortes, extractor, limite_bytes, dimension, reutilizables=None):
    """Procesa una fila por inferencia y verifica el PNG exacto que consume el extractor."""
    reutilizables = {} if reutilizables is None else reutilizables
    consumidos = len(filas) * dimension * np.dtype("<f4").itemsize
    if consumidos > limite_bytes:
        raise ValueError("La matriz supera el presupuesto de datos del trabajo")
    with ExitStack() as recursos:
        matriz = np.lib.format.open_memmap(carpeta / "vectores.npy", mode="w+", dtype="<f4",
                                          shape=(len(filas), dimension))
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
            if fila["id"] in reutilizables:
                matriz[i] = reutilizables[fila["id"]]
            else:
                with BytesIO(datos) as entrada:
                    v = extractor([entrada], lote=1)
                norma = np.linalg.norm(v)
                if v.shape != (1, dimension) or not np.isfinite(norma) or norma < 1e-8:
                    raise ValueError(f"Vector inválido para {fila['id']}")
                matriz[i] = v[0]
            indice.write(json.dumps({"id": fila["id"]}, ensure_ascii=False) + "\n")
        matriz.flush()

    def firma(nombre):
        return {"ruta": nombre, "sha256": axiom3.sha256_archivo(carpeta / nombre)}

    escribir_json(carpeta / "vectores.json", {
        "espacio": paquetes.ESPACIO, "modelo": paquetes.MODELO, "dimension": dimension, "filas": len(filas),
        "normalizada_l2": False, "aumento": "ninguno",
        "conjuntos": sorted({f["conjunto"] for f in filas}),
        "npy": firma("vectores.npy"), "ids": firma("vectores.jsonl"),
    })
    return consumidos - matriz.nbytes


def identidad_cls(registro_sha256, extractor_sha256):
    import reproducir_f1

    info = entorno(("numpy", "onnxruntime", "pillow"), ())
    with Path("/proc/cpuinfo").open(encoding="utf-8") as cpu:
        cpu_firma = {}
        for linea in cpu:
            if not linea.strip():
                break
            if ":" in linea:
                clave, valor = (s.strip() for s in linea.split(":", 1))
                if clave in {"model name", "flags", "Features", "microcode"}:
                    cpu_firma[clave] = valor
    codigo = [Path(reproducir_f1.__file__), Path(reproducir_f1.vectorizar.__file__)]
    return {"registro_sha256": registro_sha256, "extractor_sha256": extractor_sha256, "lote": 1,
            "hilos_ort": 1, "cpu": cpu_firma,
            "pila": {k: info[k] for k in ("plataforma", "arquitectura", "python", "paquetes")},
            "implementacion_sha256": {p.name: axiom3.sha256_archivo(p) for p in codigo}}


def cargar_parcial(carpeta, filas, identidad):
    # La caché anterior sigue disponible si se interrumpe la escritura de una ampliación.
    versiones = sorted(carpeta.glob(f"{PARCIAL}-[0-9][0-9][0-9][0-9][0-9]"), reverse=True)
    for parcial in [*versiones, carpeta / PARCIAL]:
        if not parcial.is_dir():
            continue
        meta = leer_json(exigir_ruta(parcial / "checkpoint.json", carpeta))
        if meta["identidad"] == identidad:
            return verificar_parcial(parcial, carpeta, filas, meta)
    return {}, None


def verificar_parcial(parcial, carpeta, filas, meta):
    ids = meta["ids"]
    conjunto_ids = set(ids)
    if not ids or [f["id"] for f in filas if f["id"] in conjunto_ids] != ids:
        raise ValueError("El checkpoint debe ser una subsecuencia del manifiesto")
    cabecera = exigir_ruta(parcial / "vectores.json", carpeta)
    if axiom3.sha256_archivo(cabecera) != meta["cabecera_sha256"]:
        raise ValueError("Cabecera del checkpoint alterada")
    v = leer_json(cabecera)
    dimension = paquetes.ficha_extractor()["interfaz"]["salida"]["dimension"]
    if v["espacio"] != paquetes.ESPACIO or v["modelo"] != paquetes.MODELO or v["dimension"] != dimension:
        raise ValueError("Espacio vectorial incompatible en el checkpoint")
    rutas = {n: exigir_ruta(parcial / n, carpeta) for n in ("vectores.npy", "vectores.jsonl")}
    x, _ = cargar_matriz(v, rutas, ids)
    return dict(zip(ids, x, strict=True)), meta


def preparar_disponibles(carpeta, recortes, filas, registro_sha256, limite_bytes):
    """Genera un punto de reanudación. El ajuste sigue exigiendo todas las filas."""
    from reproducir_f1 import Extractor

    disponibles = [f for f in filas if ruta_recorte(recortes, f).is_file()]
    if not disponibles or len(disponibles) == len(filas):
        raise ValueError("El checkpoint requiere un subconjunto propio no vacío del registro")
    final = carpeta / PARCIAL
    if final.exists():
        final = carpeta / f"{PARCIAL}-{len(disponibles):05d}"
    inicio, reloj = process_time(), monotonic()
    ficha = paquetes.ficha_extractor()
    dimension = ficha["interfaz"]["salida"]["dimension"]
    identidad = identidad_cls(registro_sha256, ficha["artefactos"][0]["sha256"])
    reutilizables, anterior = cargar_parcial(carpeta, filas, identidad)
    if final.exists() or (reutilizables and len(disponibles) <= len(reutilizables)):
        raise FileExistsError("Ya existe un checkpoint de CLS de ese tamaño o mayor")
    with TemporaryDirectory(prefix="checkpoint-cls-", dir=carpeta) as temporal:
        destino = Path(temporal) / PARCIAL
        destino.mkdir()
        bytes_recortes = escribir_vectores(destino, disponibles, recortes, Extractor(hilos=1, clave=paquetes.MODELO),
                                           limite_bytes, dimension, reutilizables)
        meta = {"identidad": identidad, "ids": [f["id"] for f in disponibles], "bytes_recortes": bytes_recortes,
                "cabecera_sha256": axiom3.sha256_archivo(destino / "vectores.json"),
                "cls_reutilizados": sum(f["id"] in reutilizables for f in disponibles),
                "cpu_s": (anterior["cpu_s"] if anterior else 0) + process_time() - inicio,
                "pared_s": (anterior["pared_s"] if anterior else 0) + monotonic() - reloj,
                "rss_max_kib": max(anterior["rss_max_kib"] if anterior else 0,
                                   resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)}
        escribir_json(destino / "checkpoint.json", meta)
        destino.rename(final)
    return len(disponibles)


def regenerar(carpeta, recortes, filas, registro_sha256, limite_bytes):
    from reproducir_f1 import Extractor

    final = carpeta / SUBCARPETA
    if final.exists():
        raise FileExistsError("Usa el paquete regenerado existente o prepara otro directorio de registro limpio")
    inicio, reloj = process_time(), monotonic()
    ficha = paquetes.ficha_extractor()
    dimension = ficha["interfaz"]["salida"]["dimension"]
    identidad = identidad_cls(registro_sha256, ficha["artefactos"][0]["sha256"])
    reutilizables, meta = cargar_parcial(carpeta, filas, identidad)
    with TemporaryDirectory(prefix="regeneracion-", dir=carpeta) as temporal:
        destino = Path(temporal) / SUBCARPETA
        destino.mkdir()
        bytes_recortes = escribir_vectores(destino, filas, recortes, Extractor(hilos=1, clave=paquetes.MODELO),
                                           limite_bytes, dimension, reutilizables)
        escribir_json(destino / "regeneracion.json", {
            "registro_sha256": registro_sha256,
            "cabecera_local_sha256": axiom3.sha256_archivo(destino / "vectores.json"),
            "extractor_sha256": ficha["artefactos"][0]["sha256"], "lote": 1, "hilos_ort": 1,
            "recortes_sha256_verificados": len(filas), "bytes_recortes": bytes_recortes, "bytes_red": 0,
            "entorno": entorno(("numpy", "onnxruntime", "pillow"), ()),
            "cls_reutilizados": len(reutilizables),
            "cpu_s_checkpoint": meta["cpu_s"] if meta else 0,
            "cpu_s": process_time() - inicio, "pared_s": monotonic() - reloj,
            "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        })
        destino.rename(final)
