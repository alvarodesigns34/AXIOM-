"""Métricas de clasificación abierta calculadas solo en desarrollo."""
import numpy as np


def decisiones(similitudes, clases):
    indices = similitudes.argmax(axis=1)
    return similitudes[np.arange(len(indices)), indices], np.asarray(clases)[indices]


def calibrar_umbral(puntuaciones, aciertos, precision_objetivo=0.95):
    """Mayor cobertura factible en calibración. Los empates entran juntos."""
    inferior = -1.0
    for umbral in np.unique(puntuaciones):
        aceptadas = puntuaciones >= umbral
        if aciertos[aceptadas].mean() >= precision_objetivo:
            return (inferior + float(umbral)) / 2
        inferior = float(umbral)
    return None


def calibrar_confianza(puntuaciones, aciertos):
    """Ajusta una sigmoide regularizada a acierto del top-1 en calibración."""
    x = np.column_stack((np.ones(len(puntuaciones)), puntuaciones))
    coeficientes = np.zeros(2)
    penalizacion = np.diag([0.1, 0.1])
    for _ in range(20):
        prob = sigmoide(x @ coeficientes)
        gradiente = x.T @ (prob - aciertos) + penalizacion @ coeficientes
        hessiana = x.T @ (x * (prob * (1 - prob))[:, None]) + penalizacion
        paso = np.linalg.solve(hessiana, gradiente)
        coeficientes -= paso
        if np.linalg.norm(paso) < 1e-8:
            break
    return coeficientes.tolist()


def sigmoide(logits):
    return 1 / (1 + np.exp(-np.clip(logits, -40, 40)))


def ece(binarios, confianza):
    intervalos = np.minimum((confianza * 10).astype(int), 9)
    return float(sum(
        grupo.mean() * abs(binarios[grupo].mean() - confianza[grupo].mean())
        for indice in range(10) if (grupo := intervalos == indice).any()
    ))


def medir(puntuaciones, predicciones, etiquetas, clases, umbral, coeficientes):
    conocidas = np.isin(etiquetas, clases)
    if not conocidas.any() or conocidas.all():
        raise ValueError("La partición debe contener clases conocidas y desconocidas")
    aciertos = conocidas & (predicciones == etiquetas)
    aceptadas = puntuaciones >= umbral if umbral is not None else np.zeros(len(etiquetas), dtype=bool)
    correctas = aciertos & aceptadas
    tasa_conocidas = correctas[conocidas].mean()
    tasa_desconocidas = (~aceptadas[~conocidas]).mean()
    por_clase = {
        str(clase): float(correctas[filas].mean() if clase in clases else (~aceptadas[filas]).mean())
        for clase in np.unique(etiquetas) if (filas := etiquetas == clase).any()
    }
    diferencias = puntuaciones[conocidas, None] - puntuaciones[~conocidas]
    confianza = sigmoide(coeficientes[0] + coeficientes[1] * puntuaciones)
    return {
        "n": int(len(etiquetas)),
        "n_conocidas": int(conocidas.sum()),
        "n_aceptadas": int(aceptadas.sum()),
        "n_aceptadas_correctas": int(correctas.sum()),
        "exactitud_equilibrada": float((tasa_conocidas + tasa_desconocidas) / 2),
        "reconocimiento_conocidas": float(tasa_conocidas),
        "rechazo_desconocidas": float(tasa_desconocidas),
        "auroc_conocida_desconocida": float((diferencias > 0).mean() + 0.5 * (diferencias == 0).mean()),
        "ece_top1": ece(aciertos, confianza),
        "cobertura": float(aceptadas.mean()),
        "precision_aceptadas": float(correctas.sum() / aceptadas.sum()) if aceptadas.any() else None,
        "exactitud_por_clase": por_clase,
        "peor_clase": min(por_clase, key=por_clase.get),
    }
