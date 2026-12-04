"""Compara el efecto del lote sobre la cabeza T1 congelada, sin reajustarla."""
import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plantilla"))
from receta import FABRICA, LOCAL, SALIDA, axiom3, escribir_json, exigir_ruta, leer_json

import cabeza
from calidad import medir
from datos import cargar_paquete, separar

sys.path.insert(0, str(FABRICA / "datos/core50"))
from preparar import vectorizar_originales


def resultados(cargada, vectores, etiquetas):
    inferencias = [cabeza.aplicar(cargada, vector) for vector in vectores]
    antes_del_umbral = np.array([fila["mejor"] for fila in inferencias])
    puntuaciones = np.array([fila["puntuacion"] for fila in inferencias])
    decisiones = np.array([fila["clase"] or "" for fila in inferencias])
    metricas = medir(
        puntuaciones, antes_del_umbral, etiquetas, cargada["clases"], cargada["umbral"],
        (cargada["a"], cargada["b"]),
    )
    return decisiones, metricas


def ejecutar(paquete, imagenes, ruta_cabeza, destino):
    vectores, metadatos, huella = cargar_paquete(paquete)
    partes, clases = separar(metadatos)
    modelo = cabeza.cargar(leer_json(ruta_cabeza))
    if modelo["clases"] != clases:
        raise ValueError("La cabeza debe tener exactamente las clases del paquete A0")

    verificar = leer_json(ruta_cabeza.parent / "resultado.json")
    if verificar["sellado"] or verificar["humo_sintetico"] or verificar["entrega_sha256"] != huella:
        raise ValueError("Se necesita la cabeza real obtenida con este mismo paquete A0")
    ficha = leer_json(ruta_cabeza.parent / "codex-t1-core50-prototipos-0.1.0.json")
    firmado = next(a for a in ficha["artefactos"] if a["ruta"].endswith("/cabeza.json"))
    sha_cabeza = axiom3.sha256_archivo(ruta_cabeza)
    if sha_cabeza != firmado["sha256"]:
        raise ValueError("La cabeza no coincide con su ficha")

    filas = sorted(
        (json.loads(linea) for linea in (paquete / "manifiesto.jsonl").read_text(encoding="utf-8").splitlines()),
        key=lambda fila: fila["id"],
    )
    nombres = ("calibracion", "desarrollo")
    seleccion = [i for nombre in nombres for i in partes[nombre]]
    rutas = [exigir_ruta(imagenes / filas[i]["ruta"], imagenes) for i in seleccion]
    for i, ruta in zip(seleccion, rutas, strict=True):
        if axiom3.sha256_archivo(ruta) != filas[i]["sha256"]:
            raise ValueError("Una imagen de robustez no coincide con su SHA-256 en A0")

    lote_1, tiempos = vectorizar_originales(rutas, lote=1, hilos=1)
    informe = {}
    posicion = 0
    for nombre in nombres:
        indices = partes[nombre]
        a = vectores[indices].astype(np.float64)
        b = lote_1[posicion:posicion + len(indices)].astype(np.float64)
        posicion += len(indices)
        cosenos = np.sum(a * b, axis=1) / (np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1))
        etiquetas = np.array([metadatos[i][1] for i in indices])
        decisiones_a, metricas_a = resultados(modelo, a, etiquetas)
        decisiones_b, metricas_b = resultados(modelo, b, etiquetas)
        informe[nombre] = {
            "n": len(indices),
            "coseno_minimo": float(cosenos.min()),
            "coseno_mediano": float(np.median(cosenos)),
            "cambios_de_decision": int(np.count_nonzero(decisiones_a != decisiones_b)),
            "cambios_de_abstencion": int(np.count_nonzero((decisiones_a == "") != (decisiones_b == ""))),
            "lote_16": metricas_a,
            "lote_1": metricas_b,
        }
    escribir_json(destino, {
        "sellado": False, "conjunto": "core50", "entrega_sha256": huella,
        "cabeza_sha256": sha_cabeza, "lotes": [16, 1], "reajuste": False,
        "vectorizacion_lote_1": tiempos, "particiones": informe,
    })


if __name__ == "__main__":
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("paquete", type=lambda ruta: exigir_ruta(ruta, LOCAL))
    analizador.add_argument("imagenes", type=lambda ruta: exigir_ruta(ruta, LOCAL))
    analizador.add_argument("cabeza", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    analizador.add_argument("salida", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    args = analizador.parse_args()
    ejecutar(args.paquete, args.imagenes, args.cabeza, args.salida)
