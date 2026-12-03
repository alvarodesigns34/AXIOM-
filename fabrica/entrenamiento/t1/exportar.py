"""Exporta la cabeza de similitud coseno con contrato fijo y paridad NumPy/ORT."""
import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

from receta import OPSET, sesion_cpu


def exportar(ruta, prototipos, entradas):
    pesos = np.ascontiguousarray(prototipos.T, dtype=np.float32)
    grafo = helper.make_graph(
        [
            helper.make_node("ReduceL2", ["cls"], ["norma"], axes=[1], keepdims=1),
            helper.make_node("Max", ["norma", "epsilon"], ["denominador"]),
            helper.make_node("Div", ["cls", "denominador"], ["unitario"]),
            helper.make_node("MatMul", ["unitario", "prototipos"], ["similitudes"]),
        ],
        "conocimiento_previo_t1",
        [helper.make_tensor_value_info("cls", TensorProto.FLOAT, [1, 384])],
        [helper.make_tensor_value_info("similitudes", TensorProto.FLOAT, [1, pesos.shape[1]])],
        [numpy_helper.from_array(pesos, "prototipos"), numpy_helper.from_array(np.float32(1e-8), "epsilon")],
    )
    modelo = helper.make_model(grafo, opset_imports=[helper.make_opsetid("", OPSET)], ir_version=8)
    onnx.checker.check_model(modelo)
    onnx.save_model(modelo, ruta)
    sesion = sesion_cpu(ruta)
    observadas = np.concatenate([
        sesion.run(["similitudes"], {"cls": fila[None, :]})[0] for fila in entradas
    ])
    esperado = (entradas / np.linalg.norm(entradas, axis=1, keepdims=True)) @ pesos
    np.testing.assert_allclose(observadas, esperado, rtol=0, atol=1e-5)
    return observadas
