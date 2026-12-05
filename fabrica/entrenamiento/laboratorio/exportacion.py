"""Exportación afín bajo el contrato vigente y paridad Python/ONNX/TypeScript."""
import json
import subprocess
from pathlib import Path

import numpy as np
import onnx
from jsonschema import Draft202012Validator
from onnx import TensorProto, helper, numpy_helper

import paquetes
from receta import OPSET, RAIZ, axiom3, artefacto, escribir_json, leer_json, sesion_cpu
import cabeza


def predecir_json(documento, entradas):
    referencia = cabeza.cargar(documento)
    filas = [cabeza.aplicar(referencia, fila) for fila in entradas]
    return (np.array([f["mejor"] for f in filas]), np.array([f["puntuacion"] for f in filas]),
            np.array([f["confianza"] for f in filas]), np.array([f["clase"] is not None for f in filas]))


def afine(metodo, regla):
    return (
        metodo in {"prototipos", "lineal", "logistica"}
        and regla["puntuacion"] == "maximo" and regla["calibrador"] == "sigmoide"
        and regla["abstencion"] == "global"
    )


def tensor(nombre, x):
    return numpy_helper.from_array(np.ascontiguousarray(x, dtype=np.float32), nombre)


def normalizacion(entrada, salida, prefijo):
    norma, segura = prefijo + "_norma", prefijo + "_segura"
    return [
        helper.make_node("ReduceL2", [entrada], [norma], axes=[1], keepdims=1),
        helper.make_node("Max", [norma, "epsilon"], [segura]),
        helper.make_node("Div", [entrada, segura], [salida]),
    ]


def grafo(ruta, nombre, d, salida_d, nodos, inicializadores, *, entrada="cls", salida="puntuaciones"):
    m = helper.make_model(helper.make_graph(
        nodos, nombre,
        [helper.make_tensor_value_info(entrada, TensorProto.FLOAT, [1, d])],
        [helper.make_tensor_value_info(salida, TensorProto.FLOAT, [1, salida_d])],
        inicializadores,
    ), opset_imports=[helper.make_opsetid("", OPSET)], ir_version=8)
    onnx.checker.check_model(m)
    onnx.save_model(m, ruta)


def exportar(destino, modelo, politica, entradas, procedencia, *, id_="t1-f2-afine", version="0.1.0"):
    regla = {"puntuacion": politica.puntuacion, "calibrador": politica.calibrador,
             "abstencion": "global" if politica.por_clase is None else "categoria"}
    if not afine(modelo.metodo, regla):
        raise ValueError("El contrato de cabeza 1 no representa exactamente esta combinación")
    w = modelo.parametros["w"]
    b = modelo.parametros["b"]
    d, c = w.shape
    clases = modelo.clases.tolist()
    documento = cabeza.construir(
        id=id_, version=version, clases=clases, pesos=w.T, sesgo=b, tipo="lineal",
        umbral=politica.global_, a=politica.parametros["a"], b=politica.parametros["b"],
        espacio=paquetes.ESPACIO, extractor=paquetes.MODELO, taxonomia=axiom3.taxonomia()["version"],
        procedencia={"ficha": f"{id_}@{version}", "commit": procedencia["commit"],
                    "receta": "fabrica/entrenamiento/laboratorio/receta.json"},
    )
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/cabeza.schema.json")).validate(documento)
    json_ruta, onnx_ruta = destino / "cabeza.json", destino / "cabeza.onnx"
    escribir_json(json_ruta, documento)
    grafo(onnx_ruta, "cabeza_laboratorio", d, c, normalizacion("cls", "x", "entrada") + [
        helper.make_node("MatMul", ["x", "w"], ["productos"]),
        helper.make_node("Add", ["productos", "b"], ["similitudes"]),
    ], [tensor("w", w), tensor("b", b), tensor("epsilon", np.array([1e-8]))], salida="similitudes")
    escribir_json(destino / "politica.json", {
        "clases": clases, "espacio": paquetes.ESPACIO, "umbral_coseno": politica.global_,
        "confianza_top1_sigmoide": [politica.parametros["a"], politica.parametros["b"]],
        "artefacto_onnx_sha256": axiom3.sha256_archivo(onnx_ruta),
    })
    sesion = sesion_cpu(onnx_ruta)
    calculadas = np.vstack([sesion.run(None, {"cls": fila[None, :]})[0] for fila in entradas])
    referencia = cabeza.cargar(documento)
    python = [cabeza.aplicar(referencia, fila) for fila in entradas]
    esperadas = np.array([f["puntuaciones"] for f in python])
    np.testing.assert_allclose(calculadas, esperadas, rtol=0, atol=1e-5)
    clases_onnx = np.argmax(calculadas, axis=1)
    cortes_onnx = calculadas.max(axis=1).astype(np.float64)
    sugeridas = [
        clases[i] if politica.global_ is not None and p >= politica.global_ else None
        for i, p in zip(clases_onnx, cortes_onnx, strict=True)
    ]
    if sugeridas != [f["clase"] for f in python]:
        raise ValueError("La decisión ONNX discrepa de la cabeza JSON")
    ts = subprocess.run(
        ["node", "--no-warnings", "--experimental-strip-types", str(Path(__file__).with_name("paridad.mjs")), str(json_ruta)],
        input=json.dumps(entradas.tolist()), text=True, capture_output=True, check=True,
    )
    js = json.loads(ts.stdout)
    for a, b in zip(python, js, strict=True):
        if (a["clase"], a["mejor"]) != (b["classId"], b["best"]):
            raise ValueError("Abstención o clase diferente entre Python y TypeScript")
        np.testing.assert_allclose([a["puntuacion"], a["confianza"]], [b["score"], b["confidence"]], rtol=0, atol=1e-7)
    return {
        "artefactos": [
            artefacto(json_ruta, "json"), artefacto(onnx_ruta, "onnx", "fp32"),
            artefacto(destino / "politica.json", "json"),
        ],
        "paridad_filas": len(js), "diferencia_max_onnx": float(np.max(np.abs(calculadas - esperadas))),
    }
