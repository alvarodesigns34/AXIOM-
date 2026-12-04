"""Ejecuta el plan T1 integrado, o un fixture generado para F0."""
import argparse
import json
import re
import resource
import subprocess
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import process_time, monotonic

import numpy as np

from calibracion import ajustar_politica, cruzar
from exportacion import afine, exportar
from metodos import ajustar
from metricas import elegible, medir
from paquetes import RAIZ, cargar, distribucion, exigir_fase
from receta import SALIDA, artefacto, axiom3, entorno, escribir_json, exigir_ruta, leer_json

CARPETA = Path(__file__).resolve().parent
PLAN = CARPETA / "plan-f2.json"
CRITERIOS = RAIZ / "fabrica/evaluacion/criterios.json"


def guardar_modelo(ruta, modelo):
    parametros = dict(modelo.parametros)
    if "grupos" in parametros:
        for i, grupo in enumerate(parametros.pop("grupos")):
            parametros[f"prototipos_{i}"] = grupo
    np.savez(ruta, metodo=modelo.metodo, clases=modelo.clases, centros=modelo.centros, **parametros)


def separar(paquete, nombre):
    # La ordenación canónica evita que cambien las semillas al reempaquetar.
    orden = sorted(paquete.indices(nombre), key=lambda i: paquete.filas[i]["id"])
    filas = [paquete.filas[i] for i in orden]
    return (paquete.vectores[orden], np.array([f["clase"] for f in filas]),
            np.array([f'{f["conjunto"]}/{f["grupo"]}' for f in filas]))


def ejecutar(paquete, destino, plan, *, fixture=False):
    inicio, reloj = process_time(), monotonic()
    hijos_antes = resource.getrusage(resource.RUSAGE_CHILDREN)
    criterios = leer_json(CRITERIOS)["T1"]
    if plan["criterios_t1_version"] != criterios["version"]:
        raise ValueError("El prerregistro debe corresponder a la versión vigente de T1")
    destino.mkdir(parents=True, exist_ok=False)
    procedencia = entorno(("numpy", "onnx", "onnxruntime", "jsonschema"), plan["semillas"])
    x, y, grupos = separar(paquete, "entrenamiento")
    xc, yc, gc = separar(paquete, "calibracion")
    resultados = []
    opciones = []
    for hipotesis in plan["comparaciones"]:
        nombre = hipotesis["id"]
        if not re.fullmatch(r"[a-z0-9-]+", nombre):
            raise ValueError("Identificador de hipótesis inválido")
        regla = {k: hipotesis.get(k, v) for k, v in plan["politica_base"].items()}
        detalle = []
        salida_hipotesis = destino / nombre
        salida_hipotesis.mkdir()
        for semilla in plan["semillas"]:
            t0 = process_time()
            modelo = ajustar(hipotesis["metodo"], x, y, grupos, semilla, plan["ajuste"])
            logits, distancia = modelo.puntuar(xc)
            pred = cruzar(logits, distancia, yc, gc, modelo.clases, regla, criterios, plan["pliegues"], semilla)
            metricas = medir(yc, gc, modelo.clases, pred, remuestreos=plan["remuestreos"])
            politica = ajustar_politica(logits, distancia, yc, gc, modelo.clases, regla, criterios)
            modelo_ruta = salida_hipotesis / f"{semilla}.npz"
            politica_ruta = salida_hipotesis / f"{semilla}.json"
            guardar_modelo(modelo_ruta, modelo)
            escribir_json(politica_ruta, asdict(politica))
            detalle.append({
                "semilla": semilla, "calibracion_cruzada": metricas, "elegible": elegible(metricas, criterios),
                "cpu_s": process_time() - t0, "rss_max_proceso_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                "artefactos": [artefacto(modelo_ruta, "otro"), artefacto(politica_ruta, "json")],
            })
            if semilla == plan["semilla_exportable"]:
                seleccionado = (hipotesis, modelo, politica)
        mediana_cobertura = median((d["calibracion_cruzada"]["cobertura_correcta"] or 0) for d in detalle)
        mediana_ece = median(d["calibracion_cruzada"]["ece_top1"] for d in detalle)
        exportable = afine(hipotesis["metodo"], regla)
        resultados.append({"configuracion": hipotesis, "politica": regla, "exportable": exportable,
                           "mediana_cobertura_correcta": mediana_cobertura, "mediana_ece": mediana_ece,
                           "semillas": detalle})
        if exportable and all(d["elegible"] for d in detalle):
            # Conservar solo parámetros afines pequeños, nunca las memorias de k-NN.
            opciones.append((-mediana_cobertura, mediana_ece, len(resultados), seleccionado))

    elegido = None
    if opciones and not fixture:
        _, _, _, (hipotesis, modelo, politica) = min(opciones, key=lambda opcion: opcion[:3])
        exportados = exportar(destino, modelo, politica, xc[:32], procedencia)
        xd, yd, gd = separar(paquete, "desarrollo")
        logits, distancia = modelo.puntuar(xd)
        elegido = {"id": hipotesis["id"], "semilla": plan["semilla_exportable"], "exportacion": exportados,
                   "desarrollo_fresco": medir(yd, gd, modelo.clases, politica.aplicar(logits, distancia, modelo.clases),
                                               remuestreos=plan["remuestreos"])}
    hijos_despues = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu_hijos = (hijos_despues.ru_utime - hijos_antes.ru_utime) + (hijos_despues.ru_stime - hijos_antes.ru_stime)
    informe = {
        "sellado": False, "fixture": fixture, "paquete": paquete.identidad, "plan": plan,
        "criterios_sha256": axiom3.sha256_archivo(CRITERIOS), "entorno": procedencia,
        "particiones": distribucion(paquete.filas), "experimentos": resultados, "elegido": elegido,
        "cpu_s": process_time() - inicio + cpu_hijos, "cpu_hijos_s": cpu_hijos, "pared_s": monotonic() - reloj,
        "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "rss_max_hijos_kib": hijos_despues.ru_maxrss,
        "limitaciones": ["La calibración cruzada guía selección interna, sin decisión de promoción.",
                         "Las políticas de margen, distancia, temperatura, isotónica o por clase requieren evolución del contrato.",
                         "La RSS por experimento es el máximo acumulado del proceso."],
    }
    escribir_json(destino / "resultado.json", informe)
    return informe


def presupuesto_cpu(horas):
    segundos = int(horas * 3600)
    if segundos <= 0:
        raise ValueError("Presupuesto CPU inválido")
    anterior, duro = resource.getrlimit(resource.RLIMIT_CPU)
    topes = [x for x in (segundos, anterior, duro) if x != resource.RLIM_INFINITY]
    resource.setrlimit(resource.RLIMIT_CPU, (min(topes), duro))


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--paquete", type=Path, required=True)
    p.add_argument("--salida", type=lambda r: exigir_ruta(r, SALIDA), required=True)
    args = p.parse_args()
    fase = exigir_fase("F2", "Entrenamiento T1")
    presupuesto_cpu(fase["max_cpu_horas_por_trabajo"])
    ruta_relativa = PLAN.relative_to(RAIZ).as_posix()
    registrado = subprocess.check_output(["git", "show", f"origin/axiom3/integracion:{ruta_relativa}"], cwd=RAIZ)
    if registrado != PLAN.read_bytes():
        raise PermissionError("El plan local debe coincidir con el prerregistro integrado")
    plan = json.loads(registrado)
    if len(plan["semillas"]) != 5 or plan["semilla_exportable"] != plan["semillas"][0]:
        raise ValueError("El plan real requiere cinco semillas y exportación prefijada")
    informe = ejecutar(cargar(args.paquete), args.salida, plan)
    print(json.dumps({"elegido": informe["elegido"], "cpu_s": informe["cpu_s"]}, ensure_ascii=False))


if __name__ == "__main__":
    principal()
