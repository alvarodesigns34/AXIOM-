"""Instrumentos E1–E6. El panel recibido se usa solo para diagnósticos."""
from dataclasses import replace

import numpy as np

from calibracion import ajustar_politica, cruzar, puntuacion, umbral
from metodos import ajustar
from metricas import medir
from paquetes import DESCONOCIDO
from robustez import Serie, comparar


def ejecutar(x, x_individual, etiquetas, grupos, instancias, sesiones, config, regla, criterios, semilla, *, remuestreos):
    """El panel contiene únicamente las vistas aprobadas y emparejadas del diagnóstico."""
    if set(np.unique(sesiones)) - {1, 2, 4, 5, 6, 8, 9}:
        raise ValueError("El panel contiene sesiones fuera del diagnóstico")
    if len(set(map(len, (x, x_individual, etiquetas, grupos, instancias, sesiones)))) != 1:
        raise ValueError("El panel necesita una fila de metadatos por CLS")
    conocidas = etiquetas != DESCONOCIDO
    base = np.isin(sesiones, [1, 2, 4, 5, 6]) & (instancias <= 3) & conocidas
    cal_unica = (sesiones == 8) & (instancias == 4)
    desarrollo = (sesiones == 9) & (instancias == 5)
    cal_mult = (sesiones == 8) & (instancias <= 4)

    def ajuste(metodo, filas):
        return ajustar(metodo, x_individual[filas], etiquetas[filas], grupos[filas], semilla, config)

    def ajustar_corte(m, filas, r):
        logits, distancia = m.puntuar(x_individual[filas])
        return ajustar_politica(logits, distancia, etiquetas[filas], grupos[filas], m.clases, r, criterios)

    def medir_identico(m, pol, filas):
        logits, distancia = m.puntuar(x_individual[filas])
        return medir(etiquetas[filas], grupos[filas], m.clases, pol.aplicar(logits, distancia, m.clases),
                     remuestreos=remuestreos)

    prototipo = ajuste("prototipos", base)
    corte_unico = ajustar_corte(prototipo, cal_unica, regla)
    e1 = {}
    for sesion in (8, 9):
        vista = (sesiones == sesion) & (instancias <= 3)
        e1[f"sesion_{sesion}_instancias_vistas"] = medir_identico(prototipo, corte_unico, vista)
    e1["sesion_9_instancia_nueva"] = medir_identico(prototipo, corte_unico, desarrollo)

    # La instancia retenida se excluye también de los fotogramas de ajuste del clasificador.
    puntuaciones, aciertos, grupos_oof = [], [], []
    for instancia in range(1, 5):
        prueba = cal_mult & (instancias == instancia)
        m = ajuste("prototipos", base & (instancias != instancia))
        logits, distancia = m.puntuar(x_individual[prueba])
        puntuaciones.extend(puntuacion(logits, distancia, regla["puntuacion"]))
        aciertos.extend(m.clases[logits.argmax(axis=1)] == etiquetas[prueba])
        grupos_oof.extend(grupos[prueba])
    corte_multiple = umbral(np.array(puntuaciones), np.array(aciertos), np.array(grupos_oof),
                            regla["minimo_aceptadas"], criterios, minimo_grupos=2)
    e2 = {
        "n_calibracion_cruzada": len(puntuaciones),
        "ajuste_del_clasificador_excluye_instancia_retenida": True,
        "umbral_unico": corte_unico.global_, "umbral_oof": corte_multiple,
        "desarrollo_umbral_unico": e1["sesion_9_instancia_nueva"],
        "desarrollo_umbral_oof": medir_identico(prototipo, replace(corte_unico, global_=corte_multiple), desarrollo),
    }
    e3 = {}
    for metodo in ("prototipos", "1-nn", "k-nn", "logistica"):
        m = ajuste(metodo, base)
        e3[metodo] = medir_identico(m, ajustar_corte(m, cal_unica, regla), desarrollo)
    # E4 calibra también sobre puntuaciones de modelos que excluyeron cada instancia de ajuste.
    logits_f4, dist_f4 = [], []
    for instancia in range(1, 5):
        m = ajuste("prototipos", base & (instancias != instancia))
        logits, dist = m.puntuar(x_individual[cal_mult & (instancias == instancia)])
        logits_f4.extend(logits)
        dist_f4.extend(dist)
    orden4 = np.concatenate([np.flatnonzero(cal_mult & (instancias == i)) for i in range(1, 5)])
    e4 = {
        tipo: medir(
            etiquetas[orden4], grupos[orden4], prototipo.clases,
            cruzar(np.array(logits_f4), np.array(dist_f4), etiquetas[orden4], grupos[orden4], prototipo.clases,
                   {**regla, "calibrador": tipo}, criterios, 4, semilla),
            remuestreos=remuestreos,
        )
        for tipo in ("sigmoide", "temperatura", "isotonica")
    }
    ids = tuple(str(i) for i in np.flatnonzero(desarrollo))
    def decidir(z):
        logits, dist = prototipo.puntuar(z)
        mejor, _, _, emite = corte_unico.aplicar(logits, dist, prototipo.clases)
        return [c if p else None for c, p in zip(mejor, emite, strict=True)]
    e5 = comparar(
        Serie(ids, x_individual[desarrollo], "panel-exacto", "referencia individual", 1),
        Serie(ids, x[desarrollo], "panel-exacto", "alternativa emparejada", 16),
        decidir,
    )
    # E6 es una sonda de diagnóstico. El grupo físico completo queda fuera en cada pliegue.
    e6 = []
    for instancia in range(1, 6):
        retenidas = (instancias == instancia) & conocidas
        m = ajuste("lineal", ~retenidas & conocidas)
        logits, _ = m.puntuar(x_individual[retenidas])
        verdad = etiquetas[retenidas]
        pred = m.clases[logits.argmax(axis=1)]
        grupos_retenidos = grupos[retenidas]
        aciertos = [np.mean((pred == verdad)[grupos_retenidos == g]) for g in np.unique(grupos_retenidos)]
        e6.append({"instancia": instancia, "n": int(retenidas.sum()), "grupos": len(aciertos),
                   "exactitud_top1_por_instancia": float(np.mean(aciertos))})
    return {"uso": "solo diagnóstico", "E1": e1, "E2": e2, "E3": e3, "E4": e4, "E5": e5, "E6": e6}
