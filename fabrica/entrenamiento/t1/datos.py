"""Carga paquetes CORe50 de desarrollo entregados por el carril de datos."""
import json
import re
from collections import defaultdict
from pathlib import PurePosixPath

import numpy as np
from jsonschema import Draft202012Validator

from receta import LOCAL, RAIZ, REGISTRO, axiom3, exigir_ruta, leer_json

ESPACIO = "dinov2s-q8-cls-v1"
EXTRACTOR = "dinov2s-q8@1.0.0"
DESCONOCIDAS = frozenset({"pelota", "rotulador"})
SESIONES_ENTRENAMIENTO = frozenset({1, 2, 4, 5, 6})
SESIONES_PERMITIDAS = SESIONES_ENTRENAMIENTO | {8, 9}
MAX_FILAS = 512
SHA256 = re.compile(r"[0-9a-f]{64}")


def particion(sesion, instancia):
    if type(sesion) is not int or sesion not in SESIONES_PERMITIDAS:
        raise ValueError("Solo se admiten sesiones CORe50 1, 2, 4, 5, 6, 8 y 9")
    if type(instancia) is not int or instancia not in range(1, 6):
        raise ValueError("La instancia CORe50 debe ser de 1 a 5")
    if sesion in SESIONES_ENTRENAMIENTO and instancia <= 3:
        return "entrenamiento"
    if (sesion, instancia) == (8, 4):
        return "calibracion"
    if (sesion, instancia) == (9, 5):
        return "desarrollo"
    raise ValueError("La combinación de sesión e instancia queda fuera de esta receta F0")


def normalizar(vectores):
    normas = np.linalg.norm(vectores, axis=1, keepdims=True)
    if not np.isfinite(normas).all() or (normas < 1e-8).any():
        raise ValueError("Los vectores deben ser finitos y no nulos")
    return vectores / normas


def cargar_paquete(paquete):
    axiom3.exigir_uso("core50", "entrenamiento")
    axiom3.exigir_uso("core50", "evaluacion")
    directorio = exigir_ruta(paquete, LOCAL)
    manifiesto = exigir_ruta(directorio / "manifiesto.jsonl", directorio)
    cabecera_ruta = exigir_ruta(directorio / "vectores.json", directorio)
    entrega_ruta = exigir_ruta(directorio / "entrega.json", directorio)

    if sum(ruta.stat().st_size for ruta in (manifiesto, cabecera_ruta, entrega_ruta)) > 2_000_000:
        raise ValueError("Metadatos demasiado grandes para una submuestra de F0")
    entrega = leer_json(entrega_ruta)
    referencia = leer_json(REGISTRO / "base-dinov2s-q8.json")["artefactos"][0]["sha256"]
    if (
        entrega["conjunto"] != "core50" or entrega["carril"] != "antigravity"
        or entrega["privacidad_revisada"] is not True or entrega["deduplicado_frente_a_sellados"] is not True
        or entrega["extractor_sha256"] != referencia
        or entrega["manifiesto_sha256"] != axiom3.sha256_archivo(manifiesto)
        or entrega["cabecera_sha256"] != axiom3.sha256_archivo(cabecera_ruta)
    ):
        raise ValueError("La entrega debe identificar el extractor, la privacidad, la deduplicación y sus hashes")

    filas = {}
    imagenes = set()
    with manifiesto.open(encoding="utf-8") as archivo:
        for linea in archivo:
            fila = json.loads(linea)
            id_ = fila["id"]
            ruta_imagen = PurePosixPath(fila["ruta"])
            digest = fila["sha256"]
            clase = axiom3.clase_de("core50", fila["clase_core50"])
            parte = particion(fila["sesion"], fila["instancia"])
            if (
                len(filas) >= MAX_FILAS or not clase or not isinstance(id_, str) or not id_
                or id_ in filas or not SHA256.fullmatch(digest) or digest in imagenes
                or fila["licencia"] != "CC-BY-4.0" or ruta_imagen.is_absolute()
                or not ruta_imagen.parts or ".." in ruta_imagen.parts or "\\" in fila["ruta"]
                or fila["privacidad"]["apta"] is not True
                or not 0 <= fila["privacidad"]["solape_persona"] < 0.1
            ):
                raise ValueError("El manifiesto excede F0 o contiene una fila duplicada, excluida o sin procedencia válida")
            if axiom3.esta_sellado("core50", id_, digest) or axiom3.esta_sellado("core50", ruta_imagen.as_posix()):
                raise ValueError(f"{id_}: fila sellada por id, ruta o SHA-256")
            filas[id_] = (parte, clase, fila["instancia"], fila["sesion"])
            imagenes.add(digest)

    cabecera = leer_json(cabecera_ruta)
    esquema = leer_json(RAIZ / "coordinacion/contratos/vectores.schema.json")
    Draft202012Validator(esquema).validate(cabecera)
    if (
        cabecera["espacio"] != ESPACIO or cabecera["modelo"] != EXTRACTOR
        or cabecera["dimension"] != 384 or cabecera["filas"] != len(filas)
        or cabecera["normalizada_l2"] or cabecera["aumento"] != "ninguno"
        or cabecera["conjuntos"] != ["core50"]
    ):
        raise ValueError("Se exige un paquete de CLS crudos del extractor de producción, sin aumentos")
    npy = exigir_ruta(directorio / cabecera["npy"]["ruta"], directorio)
    ids = exigir_ruta(directorio / cabecera["ids"]["ruta"], directorio)
    if npy.stat().st_size > 512 + MAX_FILAS * 384 * 4 or ids.stat().st_size > 1_000_000:
        raise ValueError("Paquete de vectores demasiado grande para F0")

    # Valida primero la forma real del NPY sin materializar un array no confiable.
    arreglo = np.load(npy, mmap_mode="r", allow_pickle=False)
    if arreglo.dtype.str != "<f4" or arreglo.shape != (len(filas), 384) or not arreglo.flags.c_contiguous:
        raise ValueError("Los vectores deben ser [N, 384] float32 little-endian en orden C")
    del arreglo
    vectores, ids_en_orden, _ = axiom3.leer_vectores(cabecera_ruta, ESPACIO)
    if len(set(ids_en_orden)) != len(filas) or set(ids_en_orden) != filas.keys():
        raise ValueError("El manifiesto y los IDs de los vectores deben coincidir exactamente")
    orden = sorted(range(len(ids_en_orden)), key=ids_en_orden.__getitem__)
    return vectores[orden], [filas[ids_en_orden[i]] for i in orden], axiom3.sha256_archivo(entrega_ruta)


def separar(filas):
    partes = defaultdict(list)
    for indice, (parte, clase, _, _) in enumerate(filas):
        if parte != "entrenamiento" or clase not in DESCONOCIDAS:
            partes[parte].append(indice)
    conocidas = sorted({filas[indice][1] for indice in partes["entrenamiento"]})
    if len(conocidas) < 2:
        raise ValueError("Se necesitan al menos dos clases conocidas de entrenamiento")
    for parte in ("calibracion", "desarrollo"):
        presentes = {filas[indice][1] for indice in partes[parte]}
        if presentes != set(conocidas) | DESCONOCIDAS:
            raise ValueError(f"{parte}: deben estar todas las clases conocidas y las dos desconocidas declaradas")
    return partes, conocidas
