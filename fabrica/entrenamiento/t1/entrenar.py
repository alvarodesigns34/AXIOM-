"""Entrena prototipos de categorías con abstención a partir de CLS de DINOv2 de producción."""
import argparse
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plantilla"))
from receta import (
    OPSET, SALIDA, SEMILLAS, artefacto, axiom3, entorno, escribir_ficha,
    escribir_json, exigir_ruta,
)
from calidad import calibrar_confianza, calibrar_umbral, decisiones, medir
from datos import DESCONOCIDAS, ESPACIO, EXTRACTOR, cargar_paquete, normalizar, separar
from exportar import exportar


def ajustar_prototipos(vectores, filas, entrenamiento, clases, semilla):
    generador = np.random.default_rng(semilla)
    capturas = defaultdict(list)
    for indice in entrenamiento:
        _, clase, instancia, sesion = filas[indice]
        capturas[clase, instancia, sesion].append(indice)
    por_instancia = defaultdict(list)
    for (clase, instancia, _), indices in sorted(capturas.items()):
        por_instancia[clase, instancia].append(vectores[generador.choice(indices)])
    por_clase = defaultdict(list)
    for (clase, _), filas_instancia in sorted(por_instancia.items()):
        por_clase[clase].append(normalizar(np.mean(filas_instancia, axis=0, keepdims=True))[0])
    medias = np.stack([np.mean(por_clase[clase], axis=0) for clase in clases])
    return normalizar(medias)


def registrar_ficha(destino, ruta_onnx, ruta_politica, clases, procedencia, humo):
    ficha = {
        "id": "t1-humo" if humo else "t1-core50-prototipos",
        "version": "0.1.0",
        "carril": "codex",
        "tarea": "clasificador",
        "estado": "experimento",
        "fecha": date.today().isoformat(),
        "arquitectura": "Prototipos por categoría con similitud coseno y abstención",
        "parametros": 384 * len(clases),
        "origen": {
            "padre": EXTRACTOR, "receta": "fabrica/entrenamiento/t1/entrenar.py",
            "commit": procedencia["commit"], "semillas": list(SEMILLAS),
        },
        "licencias": {
            "pesos": {"nombre": "Solo prueba interna" if humo else "CC-BY-4.0", "verificada": not humo},
            "datos": [] if humo else ["core50"],
        },
        "artefactos": [artefacto(ruta_onnx, "onnx", "fp32"), artefacto(ruta_politica, "json")],
        "interfaz": {
            "espacio": ESPACIO, "clases": axiom3.taxonomia()["version"],
            "entrada": {"nombre": "cls", "tipo": "float32", "forma": [1, 384],
                        "preprocesado": {"origen": "CLS crudo del extractor de producción", "normalizacion_l2": "ONNX"}},
            "salida": {"nombre": "similitudes", "tipo": "float32", "forma": [1, len(clases)]},
        },
        "compatibilidad": {"opset": OPSET},
        "notas": "La política JSON fija el orden de clases y el umbral. Artefacto de humo." if humo
        else "Desarrollo en CORe50. Datos base de Lomonaco y Maltoni, CoRL 2017, CC BY 4.0.",
    }
    if not humo:
        ficha["licencias"]["pesos"]["url"] = axiom3.conjunto("core50")["licencia"]["url"]
        ficha["licencias"]["pesos"]["por"] = "codex"
    escribir_ficha(ficha, publicar=False, directorio_local=destino)


def ejecutar(vectores, filas, destino, *, huella=None):
    if vectores.shape != (len(filas), 384) or vectores.dtype != np.float32:
        raise ValueError("Se esperaba un CLS float32 de 384 dimensiones por fila")
    partes, clases = separar(filas)
    unitarios = normalizar(vectores)
    etiquetas = np.asarray([fila[1] for fila in filas])
    procedencia = entorno(("numpy", "onnx", "onnxruntime", "jsonschema"))
    calibracion = partes["calibracion"]
    desarrollo = partes["desarrollo"]
    resultados = []
    destino.mkdir(parents=True, exist_ok=True)

    filas_medicion = calibracion + desarrollo
    ruta_onnx = destino / "cabeza.onnx"
    for semilla in SEMILLAS:
        prototipos = ajustar_prototipos(unitarios, filas, partes["entrenamiento"], clases, semilla)
        semilla_exportada = semilla == SEMILLAS[0]
        if semilla_exportada:
            # La política se ajusta con los valores del grafo que se entrega.
            similitudes = exportar(ruta_onnx, prototipos, vectores[filas_medicion])
        else:
            similitudes = unitarios[filas_medicion] @ prototipos.T
        puntuaciones_cal, pred_cal = decisiones(similitudes[:len(calibracion)], clases)
        umbral = calibrar_umbral(puntuaciones_cal, pred_cal == etiquetas[calibracion])
        coeficientes = calibrar_confianza(puntuaciones_cal, pred_cal == etiquetas[calibracion])
        puntuaciones_dev, pred_dev = decisiones(similitudes[len(calibracion):], clases)
        resultados.append({
            "semilla": semilla, "umbral_coseno": umbral,
            "motor": "onnxruntime-cpu" if semilla_exportada else "numpy",
            "calibracion": medir(puntuaciones_cal, pred_cal, etiquetas[calibracion], clases, umbral, coeficientes),
            "desarrollo": medir(puntuaciones_dev, pred_dev, etiquetas[desarrollo], clases, umbral, coeficientes),
        })
        if semilla_exportada:
            ruta_politica = destino / "politica.json"
            escribir_json(ruta_politica, {
                "espacio": ESPACIO, "clases": clases, "umbral_coseno": umbral,
                "confianza_top1_sigmoide": coeficientes,
                "artefacto_onnx_sha256": axiom3.sha256_archivo(ruta_onnx),
                "humo_sintetico": huella is None,
            })
            registrar_ficha(destino, ruta_onnx, ruta_politica, clases, procedencia, huella is None)

    claves = ("exactitud_equilibrada", "exactitud_peor_clase", "auroc_conocida_desconocida",
              "ece_top1", "cobertura", "precision_aceptadas")
    estabilidad = {}
    for clave in claves:
        valores = [r["desarrollo"][clave] for r in resultados if r["desarrollo"][clave] is not None]
        estabilidad[clave] = {
            "semillas_con_medicion": len(valores),
            "minimo": min(valores) if valores else None,
            "mediana": float(np.median(valores)) if valores else None,
            "maximo": max(valores) if valores else None,
        }
    escribir_json(destino / "resultado.json", {
        "sellado": False, "humo_sintetico": huella is None, "entrega_sha256": huella,
        "entorno": procedencia, "extractor": EXTRACTOR, "clases_conocidas": clases,
        "clases_desconocidas_del_protocolo": sorted(DESCONOCIDAS),
        "filas_por_particion": {parte: len(indices) for parte, indices in partes.items()},
        "semilla_exportada": SEMILLAS[0], "estabilidad_entre_semillas": estabilidad, "ejecuciones": resultados,
    })
    return resultados


if __name__ == "__main__":
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("paquete", type=Path)
    analizador.add_argument("salida", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    args = analizador.parse_args()
    vectores, filas, huella = cargar_paquete(args.paquete)
    ejecutar(vectores, filas, args.salida, huella=huella)
