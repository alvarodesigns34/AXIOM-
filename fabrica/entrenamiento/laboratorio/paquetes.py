"""Entrada de vectores autorizados, con separación de instancias y procedencia fijada."""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plantilla"))
from receta import RAIZ, LOCAL, axiom3, exigir_ruta, leer_json

DESCONOCIDO = "desconocido"
PARTES = ("entrenamiento", "calibracion", "desarrollo")
ESPACIO = "dinov2s-q8-cls-v1"
MODELO = "dinov2s-q8@1.0.0"
HEX = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class Paquete:
    vectores: np.ndarray
    filas: tuple[dict, ...]
    identidad: dict

    def indices(self, parte):
        return np.flatnonzero([fila["particion"] == parte for fila in self.filas])


def exigir_fase(fase, objetivo):
    presupuesto = leer_json(RAIZ / "coordinacion/presupuesto.json")
    actual = presupuesto["fases"][fase]
    if presupuesto["fase_actual"] != fase or not actual["autorizada"] or not actual.get("autorizacion_propietario"):
        raise PermissionError(f"{objetivo} real requiere {fase} autorizada en el presupuesto publicado")
    return actual


def bucket(imagen):
    return int(hashlib.sha256(imagen.encode("utf-8")).hexdigest(), 16) % 100


def _ordenar_fila(fila, conocidas, *, fixture=False):
    obligatorias = {"id", "sha256", "imagen", "grupo", "particion", "clase", "conjunto",
                    "origen", "licencia", "privacidad"}
    if not obligatorias <= fila.keys():
        raise ValueError("Fila sin los campos de procedencia obligatorios")
    if any(not isinstance(fila[k], str) or not fila[k] for k in obligatorias - {"privacidad"}):
        raise ValueError("Campos de procedencia vacíos o con tipo incorrecto")
    if not HEX.fullmatch(fila["sha256"]) or fila["particion"] not in PARTES:
        raise ValueError("Huella inválida o partición fuera del protocolo")
    priv = fila["privacidad"]
    solape = priv.get("solape_persona")
    if (priv.get("apta") is not True or type(solape) not in (int, float) or not 0 <= solape < 0.1
            or priv.get("interseccion_sensible") is not False):
        raise ValueError("Fila sin control suficiente de privacidad")
    if fila["clase"] not in conocidas | {DESCONOCIDO}:
        raise ValueError("Clase fuera de la taxonomía")
    if fila["particion"] == "entrenamiento" and fila["clase"] == DESCONOCIDO:
        raise ValueError("Los desconocidos se reservan para calibración y desarrollo")
    if fixture:
        if fila["conjunto"] != "fixture" or fila["origen"] != "generador":
            raise ValueError("Identidad de fixture incorrecta")
        return
    if fila["conjunto"] == "openimages-v7":
        if fila["grupo"] != fila["imagen"] or fila["licencia"] != "CC-BY-2.0":
            raise ValueError("Open Images requiere ImageID como grupo y licencia individual")
        if not re.fullmatch(r"[a-f0-9]{16}", fila["imagen"]):
            raise ValueError("ImageID inválido")
        parte = fila["particion"]
        if parte == "entrenamiento":
            valido = fila["origen"] == "train"
        else:
            cubo = bucket(fila["imagen"])
            valido = fila["origen"] == "validation" and (
                cubo < 50 if parte == "calibracion" else 50 <= cubo < 75
            )
        if not valido:
            raise ValueError("Split de Open Images fuera del prerregistro")
    elif fila["conjunto"] == "core50":
        sesion = fila.get("sesion")
        if (type(sesion) is not int or sesion not in {1, 2, 4, 5, 6}
                or fila["particion"] != "entrenamiento" or fila["origen"] != f"s{sesion}"
                or fila["licencia"] != "CC-BY-4.0"):
            raise ValueError("CORe50 real solo aporta ajuste de sesiones autorizadas al selector F2")
        objeto = fila.get("objeto")
        if type(objeto) is not int or not 1 <= objeto <= 50 or fila["grupo"] != f"o{objeto}" or not fila["id"].startswith(f"s{sesion}/o{objeto}/"):
            raise ValueError("CORe50 requiere un identificador de objeto físico coherente")
    else:
        raise ValueError("Conjunto fuera del contrato F2")
    if axiom3.esta_sellado(fila["conjunto"], fila["id"], fila["sha256"]) or axiom3.esta_sellado(
        fila["conjunto"], fila["imagen"]
    ):
        raise ValueError("El filtro de exclusiones del integrador rechazó la fila")


def comprobar_filas(filas, conocidas, *, fixture=False):
    ids, hashes, grupos, imagenes = set(), {}, {}, {}
    for fila in filas:
        _ordenar_fila(fila, conocidas, fixture=fixture)
        parte = fila["particion"]
        if fila["id"] in ids:
            raise ValueError("ID repetido")
        ids.add(fila["id"])
        grupo = (fila["conjunto"], fila["grupo"])
        if hashes.setdefault(fila["sha256"], grupo) != grupo:
            raise ValueError("Una huella identifica más de una instancia física")
        for tabla, clave in ((grupos, grupo), (imagenes, (fila["conjunto"], fila["imagen"]))):
            if tabla.setdefault(clave, parte) != parte:
                raise ValueError("Una huella, imagen o instancia cruza particiones")
    if {f["particion"] for f in filas} != set(PARTES):
        raise ValueError("Faltan particiones")
    return ids


def _jsonl(ruta):
    with ruta.open(encoding="utf-8") as archivo:
        return [json.loads(linea) for linea in archivo]


def cargar_matriz(v, rutas, ids):
    """Verifica el transporte y abre la matriz en solo lectura."""
    for campo, nombre in (("npy", "vectores.npy"), ("ids", "vectores.jsonl")):
        if v[campo] != {"ruta": nombre, "sha256": axiom3.sha256_archivo(rutas[nombre])}:
            raise ValueError(f"{nombre}: ruta o SHA-256 incorrecto")
    orden = [f["id"] for f in _jsonl(rutas["vectores.jsonl"])]
    if set(orden) != ids or len(orden) != len(ids) or v["filas"] != len(ids):
        raise ValueError("Los IDs del manifiesto y de los vectores deben ser biyectivos")
    x = np.load(rutas["vectores.npy"], mmap_mode="r", allow_pickle=False)
    if x.shape != (len(ids), v["dimension"]) or x.dtype.str != "<f4" or not x.flags.c_contiguous:
        raise ValueError("La matriz no es float32 LE contigua con las dimensiones declaradas")
    for inicio in range(0, len(x), 1024):
        bloque = x[inicio:inicio + 1024]
        normas = np.linalg.norm(bloque, axis=1)
        if not np.isfinite(bloque).all() or not np.isfinite(normas).all() or np.any(normas < 1e-8):
            raise ValueError("CLS nulo o no finito")
    return x, orden


def cargar(carpeta):
    fase = exigir_fase("F2", "Entrenamiento T1")
    carpeta = exigir_ruta(carpeta, LOCAL)
    ident = exigir_ruta(carpeta / "entrega.json", carpeta)
    if ident.stat().st_size > 64_000:
        raise ValueError("Cabecera de entrega demasiado grande")
    entrega = leer_json(ident)
    if (
        entrega.get("formato") != "axiom-codex-paquete-f2-v1"
        or not re.fullmatch(r"\d+\.\d+\.\d+", entrega.get("version", ""))
        or entrega.get("carril") != "antigravity"
        or any(entrega.get(k) is not True for k in ("privacidad_revisada", "deduplicado_frente_a_sellados"))
        or not HEX.fullmatch(entrega.get("auditoria_sha256", ""))
    ):
        raise ValueError("Falta identificación o auditoría de la entrega")
    conjuntos = entrega["conjuntos"]
    if (not isinstance(conjuntos, list) or not conjuntos or len(conjuntos) != len(set(conjuntos))
            or set(conjuntos) - {"core50", "openimages-v7"}):
        raise ValueError("Lista de conjuntos inválida")
    for conjunto in conjuntos:
        axiom3.exigir_uso(conjunto, "entrenamiento")
        if conjunto == "openimages-v7":
            axiom3.exigir_uso(conjunto, "evaluacion")
    rutas = {}
    for nombre in ("auditoria.json", "manifiesto.jsonl", "vectores.json", "vectores.npy", "vectores.jsonl"):
        rutas[nombre] = exigir_ruta(carpeta / nombre, carpeta)
    limites = (int(fase["max_datos_gb"] * 10**9), 256_000_000)
    if sum(r.stat().st_size for r in rutas.values()) > min(limites):
        raise ValueError("El paquete vectorial supera el tope de esta receta")
    if (rutas["auditoria.json"].stat().st_size > 64_000
            or rutas["vectores.json"].stat().st_size > 64_000
            or rutas["manifiesto.jsonl"].stat().st_size > 32_000_000
            or rutas["vectores.jsonl"].stat().st_size > 8_000_000):
        raise ValueError("Metadatos vectoriales demasiado grandes")
    for nombre, campo in (("manifiesto.jsonl", "manifiesto_sha256"), ("vectores.json", "cabecera_sha256"),
                          ("auditoria.json", "auditoria_sha256")):
        if axiom3.sha256_archivo(rutas[nombre]) != entrega[campo]:
            raise ValueError(f"{nombre}: SHA-256 incorrecto")

    auditoria = leer_json(rutas["auditoria.json"])
    if (auditoria.get("por") != "claude" or auditoria.get("conforme") is not True
            or auditoria.get("manifiesto_sha256") != entrega["manifiesto_sha256"]
            or auditoria.get("cabecera_sha256") != entrega["cabecera_sha256"]):
        raise ValueError("La auditoría debe identificar esta entrega y sus hashes exactos")

    v = leer_json(rutas["vectores.json"])
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/vectores.schema.json")).validate(v)
    ficha = leer_json(RAIZ / "coordinacion/registro/modelos/base-dinov2s-q8.json")
    taxonomia = axiom3.taxonomia()
    if (v["espacio"] != ESPACIO or v["modelo"] != MODELO or v["dimension"] != 384
            or not 1 <= v["filas"] <= 100_000 or v["normalizada_l2"] or v.get("aumento") != "ninguno"
            or sorted(v.get("conjuntos", [])) != sorted(conjuntos) or entrega.get("lote") != 1
            or entrega.get("taxonomia") != taxonomia["version"]
            or entrega.get("extractor_sha256") != ficha["artefactos"][0]["sha256"]):
        raise ValueError("El contrato requiere CLS crudo de producción en lote 1 y taxonomía exacta")
    filas = _jsonl(rutas["manifiesto.jsonl"])
    if {f["conjunto"] for f in filas} != set(conjuntos):
        raise ValueError("La entrega y el manifiesto discrepan en los conjuntos usados")
    ids = comprobar_filas(filas, {f["id"] for f in axiom3.clases_activas()})
    x, orden = cargar_matriz(v, rutas, ids)
    mapa = {f["id"]: f for f in filas}
    return Paquete(x, tuple(mapa[i] for i in orden), {
        **entrega, "espacio": v["espacio"], "modelo": v["modelo"],
        "entrega_sha256": axiom3.sha256_archivo(ident), "vectores_sha256": v["npy"]["sha256"],
    })


def distribucion(filas):
    return {
        parte: {
            "filas": dict(sorted(Counter(f["clase"] for f in filas if f["particion"] == parte).items())),
            "grupos": len({(f["conjunto"], f["grupo"]) for f in filas if f["particion"] == parte}),
        }
        for parte in PARTES
    }
