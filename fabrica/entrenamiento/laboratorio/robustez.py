"""Paridad por fila completa, estabilidad de decisiones y QDQ sobre un grafo de prueba."""
from dataclasses import dataclass
from time import perf_counter_ns

import numpy as np
from onnxruntime.quantization import CalibrationDataReader, QuantFormat, QuantType, quantize_dynamic, quantize_static

from metodos import l2


@dataclass(frozen=True)
class Serie:
    ids: tuple[str, ...]
    vectores: np.ndarray
    espacio: str
    implementacion: str
    lote: int


def comparar(a, b, decidir=None):
    if a.ids != b.ids or len(set(a.ids)) != len(a.ids):
        raise ValueError("La comparación exige los mismos IDs únicos en el mismo orden")
    x, y = [np.asarray(s.vectores, dtype=np.float64) for s in (a, b)]
    if x.shape != y.shape or x.ndim != 2 or len(x) != len(a.ids) or not len(x):
        raise ValueError("Formas incompatibles para paridad")
    normas = np.linalg.norm(x, axis=1), np.linalg.norm(y, axis=1)
    if not all(np.isfinite(z).all() and (z > 0).all() for z in normas):
        raise ValueError("La comparación exige vectores finitos y no nulos")
    cosenos = np.clip(np.einsum("ij,ij->i", x, y) / (normas[0] * normas[1]), -1, 1)
    cambio = np.linalg.norm(x - y, axis=1) / normas[0]
    res = {
        "n": len(x), "origen": {"espacio": a.espacio, "lote": a.lote, "runtime": a.implementacion},
        "alternativa": {"espacio": b.espacio, "lote": b.lote, "runtime": b.implementacion},
        "coseno_minimo": float(cosenos.min()), "coseno_p05": float(np.quantile(cosenos, .05)),
        "coseno_mediano": float(np.median(cosenos)), "error_l2_relativo_max": float(cambio.max()),
        "error_componente_max": float(np.max(np.abs(x - y))),
        "comparacion_de_vistas_emparejadas": True,
    }
    if decidir is not None:
        if a.espacio != b.espacio:
            raise ValueError("Una cabeza congelada no se aplica a un espacio ajeno")
        p, q = map(lambda z: np.asarray(decidir(z), dtype=object), (x, y))
        if p.shape != (len(x),) or q.shape != p.shape:
            raise ValueError("La decisión debe devolver una etiqueta o abstención por fila")
        res["cambios_decision"] = int(np.count_nonzero(p != q))
        res["cambios_abstencion"] = int(np.count_nonzero((p == None) != (q == None)))  # noqa: E711
    return res


def perfilar(inferir, repeticiones=12, calentamientos=3):
    for _ in range(calentamientos):
        inferir()
    tiempos = []
    for _ in range(repeticiones):
        inicio = perf_counter_ns()
        inferir()
        tiempos.append((perf_counter_ns() - inicio) / 1e6)
    return dict(zip(("p50_ms", "p90_ms", "p95_ms"), np.quantile(tiempos, [.5, .9, .95]).tolist(), strict=True))


class Lector(CalibrationDataReader):
    def __init__(self, x):
        self.muestras = iter(x)

    def get_next(self):
        fila = next(self.muestras, None)
        return None if fila is None else {"cls": fila[None, :]}


def cuantizar_fixture(fp32, dinamica, estatica, lote_calibracion):
    """Instrumento QDQ sin permiso para abrir datos reales en F0."""
    quantize_dynamic(
        str(fp32), str(dinamica), op_types_to_quantize=["MatMul"],
        per_channel=True, weight_type=QuantType.QUInt8,
        extra_options={"MatMulConstBOnly": True},
    )
    quantize_static(
        str(fp32), str(estatica), Lector(lote_calibracion),
        quant_format=QuantFormat.QDQ, op_types_to_quantize=["MatMul"],
        per_channel=True, activation_type=QuantType.QUInt8, weight_type=QuantType.QInt8,
    )
