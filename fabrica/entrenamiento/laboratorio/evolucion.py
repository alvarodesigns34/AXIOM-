"""Simulación aislada de propuestas, deriva y rollback de generaciones."""
from dataclasses import dataclass
from math import isfinite

import numpy as np


def deriva(referencia, observada):
    """Divergencia Jensen–Shannon en base 2 para histogramas fijados de antemano."""
    p, q = map(lambda n: np.asarray(n, dtype=float), (referencia, observada))
    if (p.ndim != 1 or p.shape != q.shape or not np.isfinite(p).all() or not np.isfinite(q).all()
            or np.any(p < 0) or np.any(q < 0) or p.sum() == 0 or q.sum() == 0):
        raise ValueError("Histogramas inválidos")
    p, q = p / p.sum(), q / q.sum()
    m = (p + q) / 2
    def kl(a):
        usar = a > 0
        return float(np.sum(a[usar] * np.log2(a[usar] / m[usar])))
    return (kl(p) + kl(q)) / 2


def seleccionar_experiencias(experiencias, max_por_grupo):
    """Solo evidencia pública aprobada. Diversidad de grupos antes de repetir uno."""
    if max_por_grupo < 1:
        raise ValueError("El límite por grupo debe ser positivo")
    publicas = [e for e in experiencias if e["origen"] == "publico_autorizado" and e["consentimiento"] is True]
    if any(not isfinite(e["informacion"]) for e in publicas):
        raise ValueError("Puntuación de información no finita")
    ordenadas = sorted(publicas, key=lambda e: (-e["informacion"], e["id"]))
    elegidas, grupos, ids = [], {}, set()
    for e in ordenadas:
        clave = (e["clase"], e["grupo"])
        if grupos.get(clave, 0) < max_por_grupo and e["id"] not in ids:
            elegidas.append(e["id"])
            ids.add(e["id"])
            grupos[clave] = grupos.get(clave, 0) + 1
    return elegidas


def cache_por_espacio(memoria, espacio, vectores, dimension):
    """Añade una caché al lado de la anterior, con validación y sin modificar la entrada."""
    if set(memoria) != set(vectores) or not espacio or dimension <= 0:
        raise ValueError("La migración requiere cobertura completa y espacio versionado")
    nueva = {}
    for id_, espacios in memoria.items():
        v = np.asarray(vectores[id_], dtype=float)
        if espacio in espacios or v.shape != (dimension,) or not np.isfinite(v).all() or not np.linalg.norm(v) > 0:
            raise ValueError("No se puede sobrescribir un espacio ni añadir un vector inválido")
        nueva[id_] = {**espacios, espacio: tuple(v.tolist())}
    return nueva


@dataclass(frozen=True)
class Generacion:
    id: str
    padre: str | None
    espacio: str


class Historial:
    def __init__(self, inicial):
        self.activas = [inicial]
        self.ids = {inicial.id}
        self.espacios = {inicial.espacio}

    def promover(self, nueva, *, evaluacion_independiente, limites_inferiores, max_caida):
        if nueva.padre != self.activas[-1].id or nueva.id in self.ids or nueva.espacio in self.espacios:
            raise ValueError("Propuesta fuera de la línea activa, versión o espacio ya utilizado")
        if (evaluacion_independiente is not True or not limites_inferiores
                or any(not isfinite(x) or x < -max_caida for x in limites_inferiores)):
            return False
        self.activas.append(nueva)
        self.ids.add(nueva.id)
        self.espacios.add(nueva.espacio)
        return True

    def rollback(self):
        if len(self.activas) <= 1:
            raise ValueError("No hay una generación anterior")
        self.activas.pop()
        return self.activas[-1]
