"""Prueba autocontenida de exportación, ejecución e inscripción de una ficha."""
import argparse
from datetime import date

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from receta import (
    OPSET, SALIDA, SEMILLAS, artefacto, entorno, escribir_ficha, escribir_json, exigir_ruta, sesion_cpu,
)


def ejecutar(destino):
    destino.mkdir(parents=True, exist_ok=True)
    ruta = destino / "lineal.onnx"
    generador = np.random.default_rng(SEMILLAS[0])
    pesos = generador.normal(size=(4, 2)).astype(np.float32)
    entrada = generador.normal(size=(1, 4)).astype(np.float32)
    grafo = helper.make_graph(
        [helper.make_node("MatMul", ["entrada", "pesos"], ["salida"])],
        "humo_plantilla",
        [helper.make_tensor_value_info("entrada", TensorProto.FLOAT, [1, 4])],
        [helper.make_tensor_value_info("salida", TensorProto.FLOAT, [1, 2])],
        [numpy_helper.from_array(pesos, "pesos")],
    )
    modelo = helper.make_model(grafo, opset_imports=[helper.make_opsetid("", OPSET)], ir_version=8)
    onnx.checker.check_model(modelo)
    onnx.save_model(modelo, ruta)
    salida = sesion_cpu(ruta).run(["salida"], {"entrada": entrada})[0]
    np.testing.assert_allclose(salida, entrada @ pesos, atol=1e-6)
    procedencia = entorno(("numpy", "onnx", "onnxruntime", "jsonschema"))
    ficha = {
        "id": "humo-plantilla",
        "version": "0.1.0",
        "carril": "codex",
        "tarea": "clasificador",
        "estado": "experimento",
        "fecha": date.today().isoformat(),
        "arquitectura": "Multiplicación matricial con parámetros sintéticos",
        "licencias": {"pesos": {"nombre": "Solo prueba interna", "verificada": False}, "datos": []},
        "origen": {
            "receta": "fabrica/entrenamiento/plantilla/humo.py",
            "commit": procedencia["commit"],
            "semillas": procedencia["semillas"],
        },
        "artefactos": [artefacto(ruta, "onnx", "fp32")],
        "interfaz": {
            "entrada": {"nombre": "entrada", "forma": [1, 4], "tipo": "float32"},
            "salida": {"nombre": "salida", "forma": [1, 2], "tipo": "float32"},
        },
    }
    # La ficha es local y no se reutiliza entre versiones del código.
    ficha_local = escribir_ficha(ficha, publicar=False, directorio_local=destino)
    escribir_json(destino / "entorno.json", procedencia)
    escribir_json(destino / "metricas.json", {"metricas": {"salidas_verificadas": int(salida.size)}})
    print(f"Prueba de humo correcta. Ficha: {ficha_local}")


if __name__ == "__main__":
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("salida", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    ejecutar(analizador.parse_args().salida)
