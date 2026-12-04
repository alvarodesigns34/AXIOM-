"""Métricas T1 v2 y bootstrap agrupado con memoria acotada para desarrollo."""
import numpy as np

from calibracion import estadistica, intervalo
from paquetes import DESCONOCIDO


def medir(etiquetas, grupos, clases, predicciones, *, remuestreos, universo=None):
    mejores, puntos, confianza, emitidas = predicciones
    dominio = np.isin(etiquetas, clases)
    desconocidas = etiquetas == DESCONOCIDO
    acierto = mejores == etiquetas
    correctas = emitidas & acierto
    n = len(etiquetas)
    if not n:
        raise ValueError("No hay filas para medir")
    n_emitidas = int(emitidas.sum())
    n_correctas = int(correctas.sum())
    cobertura = float(correctas[dominio].mean()) if dominio.any() else None
    rechazo = float((~emitidas[desconocidas]).mean()) if desconocidas.any() else None
    precision = n_correctas / n_emitidas if n_emitidas else None
    ic_cobertura = intervalo(correctas[dominio], np.ones(dominio.sum()), grupos[dominio], remuestreos)
    ic_precision = intervalo(correctas, emitidas, grupos, remuestreos)
    wilson = estadistica.wilson(n_correctas, n_emitidas)
    clases_actuales = np.unique(etiquetas)
    por_clase = {
        str(clase): {"n": int(filas.sum()), "grupos": len(np.unique(grupos[filas])),
                     "exactitud": float((~emitidas if clase == DESCONOCIDO else correctas)[filas].mean())}
        for clase in clases_actuales if (filas := etiquetas == clase).any()
    }
    clases_conocidas = [c for c in clases_actuales if c != DESCONOCIDO]
    macro_top1 = [float(acierto[etiquetas == c].mean()) for c in clases_conocidas]
    macro_emitida = [por_clase[c]["exactitud"] for c in clases_conocidas]
    peor = min(por_clase, key=lambda clase: por_clase[clase]["exactitud"])
    return {
        "n": n, "grupos": len(np.unique(grupos)), "n_vocabulario": int(dominio.sum()),
        "n_desconocidas": int(desconocidas.sum()),
        "grupos_desconocidos": len(np.unique(grupos[desconocidas])),
        "grupos_en_vocabulario": len(np.unique(grupos[dominio])),
        "n_conocidas_fuera_vocabulario": int((~dominio & ~desconocidas).sum()),
        "fraccion_ejemplos_conocidos_en_vocabulario": int(dominio.sum()) / len(etiquetas[~desconocidas])
        if (~desconocidas).any() else None, "n_emitidas": n_emitidas, "n_correctas_emitidas": n_correctas,
        "n_emitidas_fuera_vocabulario": int((emitidas & ~dominio & ~desconocidas).sum()),
        "tasa_emision": n_emitidas / n, "abstencion": 1 - n_emitidas / n,
        "cobertura_correcta": cobertura, "ic95_cobertura_correcta": ic_cobertura,
        "precision": precision, "ic95_precision_agrupada": ic_precision,
        "precision_li_conservador": min(wilson[0], ic_precision[0]), "ic95_wilson_precision": list(wilson),
        "rechazo_desconocidos": rechazo,
        "promedio_cobertura_rechazo": (cobertura + rechazo) / 2
        if cobertura is not None and rechazo is not None else None,
        "exactitud_equilibrada_top1_conocidas": float(np.mean(macro_top1)) if macro_top1 else None,
        "exactitud_equilibrada_emitida_conocidas": float(np.mean(macro_emitida)) if macro_emitida else None,
        "clases_en_macro_conocidas": len(clases_conocidas),
        "clases_en_vocabulario": len(clases),
        "cobertura_vocabulario_taxonomia_activa": len(set(clases) & universo) / len(universo)
        if universo else None,
        "auroc": estadistica.auroc(puntos[dominio], puntos[desconocidas]) if dominio.any() and desconocidas.any() else None,
        "ece_top1": estadistica.ece(confianza, acierto, 10),
        "ece_ponderado_por_grupo": ece_grupal(confianza, acierto, grupos),
        "vocabulario": clases.tolist(), "por_clase": por_clase, "peor_clase": peor,
    }


def ece_grupal(confianza, acierto, grupos):
    _, ids, cuenta = np.unique(grupos, return_inverse=True, return_counts=True)
    peso = 1 / cuenta[ids]
    bins = np.clip(np.ceil(confianza * 10).astype(int) - 1, 0, 9)
    diferencia = np.bincount(bins, weights=(acierto - confianza) * peso, minlength=10)
    return float(np.abs(diferencia).sum() / peso.sum())


def elegible(m, c):
    return (
        m["precision"] is not None and m["precision"] >= c["min_precision"]
        and m["precision_li_conservador"] >= c["min_wilson_precision"]
        and m["ic95_cobertura_correcta"][0] > c["min_li_cobertura"]
        and m["auroc"] is not None and m["auroc"] >= c["min_auroc"]
        and m["ece_top1"] <= c["max_ece"]
    )
