"""Contrato experimental de propuestas para objetos cotidianos en escenas."""
from dataclasses import dataclass

import numpy as np

from paquetes import axiom3


@dataclass(frozen=True)
class Region:
    xyxy: tuple[float, float, float, float]
    clase: str
    puntuacion: float


def iou(a, b):
    inter = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    return inter / (area_a + area_b - inter)


def propuestas(cajas, puntuaciones, clases, *, vocabulario, umbral, solape=0.5, maximo=50):
    activas = {c["id"] for c in axiom3.clases_activas()}
    if not set(vocabulario) <= activas:
        raise ValueError("Solo se admiten clases activas de objetos cotidianos")
    cajas = np.asarray(cajas, dtype=float)
    puntuaciones = np.asarray(puntuaciones, dtype=float)
    if (cajas.shape != (len(clases), 4) or puntuaciones.shape != (len(clases),)
            or not np.isfinite(cajas).all() or not np.isfinite(puntuaciones).all()
            or not np.all((0 <= puntuaciones) & (puntuaciones <= 1))
            or not np.all((0 <= cajas) & (cajas <= 1)) or not np.all(cajas[:, 2:] > cajas[:, :2])
            or not 0 <= solape <= 1 or not 0 <= umbral <= 1 or maximo <= 0):
        raise ValueError("Propuestas fuera del contrato XYXY normalizado")
    regiones = []
    for i in np.argsort(-puntuaciones, kind="stable"):
        if puntuaciones[i] < umbral:
            break
        clase = clases[i]
        if clase not in vocabulario:
            continue
        caja = tuple(cajas[i].tolist())
        if all(r.clase != clase or iou(r.xyxy, caja) < solape for r in regiones):
            regiones.append(Region(caja, clase, float(puntuaciones[i])))
            if len(regiones) == maximo:
                break
    return regiones


def sugerir_regiones(regiones, clasificar, vocabulario):
    """La cabeza puede abstenerse en cualquier propuesta. Conserva el origen de cada decisión."""
    activas = {c["id"] for c in axiom3.clases_activas()}
    if not set(vocabulario) <= activas:
        raise ValueError("Solo se admiten clases activas de objetos cotidianos")
    return [
        {"region": r, "sugerencia": sugerida if sugerida in vocabulario else None}
        for r in regiones for sugerida in [clasificar(r.xyxy)]
    ]
