"""Métricas y criterios propios de T1 (conocimiento previo de categorías con abstención).

Prerregistrado el 2026-12-03, antes de existir ningún resultado real de T1 (docs/axiom3/plan-f1-f2.md §3.1).
Las definiciones no se ajustan a la vista de un candidato. Cambiarlas exige subir `T1.version` en criterios.json
y anotar el motivo.

La cabeza se aplica tal cual: su umbral y su calibración vienen fijados de fábrica, y aquí no se reajusta nada.
Cada recorte del protocolo tiene una etiqueta, que es una clase de la taxonomía o «desconocido», y un grupo, que es
la imagen de origen. Sobre ellos:

- **Vocabulario:** las clases de la cabeza. Un recorte conocido de una clase fuera del vocabulario no cuenta para
  la cobertura. Si la cabeza muestra una etiqueta en él, cuenta como error de precisión: la cabeza no debe nombrar
  lo que no sabe.
- **Mostrado:** la cabeza no se abstiene; su umbral no es nulo y la puntuación máxima lo alcanza.
- **Cobertura:** mostrados y correctos, dividido entre los recortes conocidos del vocabulario. El IC 95 % sale de
  un bootstrap por imagen con 10 000 remuestreos y semilla 12345.
- **Precisión:** correctos, dividido entre todos los mostrados (incluidos los desconocidos y los de fuera del
  vocabulario). Se da con su límite inferior de Wilson y, desde T1 v2, también con un IC por bootstrap de grupos
  (mismos remuestreos y semilla que la cobertura). Wilson trata cada recorte como independiente; con varios recortes
  por imagen, o fotogramas de una misma instancia física, subestima la varianza. El criterio usa el menor de los
  dos límites inferiores.
- **AUROC conocido/desconocido:** la puntuación máxima de los recortes del vocabulario frente a la de los
  desconocidos.
- **ECE top-1:** la confianza calibrada de la cabeza frente al acierto de la clase top-1 (en un desconocido, el
  acierto es siempre falso), con 10 intervalos de ancho fijo y sobre todos los recortes.
"""
from __future__ import annotations

import numpy as np

import estadistica as est

DESCONOCIDO = 'desconocido'


def metricas(sugerencias: list[dict], etiquetas: list[str], grupos: list[str], vocabulario: list[str],
             contenedores: int = 10, remuestreos: int = 10000, semilla: int = 12345) -> dict:
    """sugerencias: salida de cabeza.aplicar() por recorte, en el mismo orden que etiquetas y grupos."""
    if not (len(sugerencias) == len(etiquetas) == len(grupos)):
        raise ValueError('sugerencias, etiquetas y grupos deben tener la misma longitud')
    voc = set(vocabulario)
    etiquetas_a = np.array(etiquetas, dtype=object)
    grupos_a = np.array(grupos, dtype=object)
    en_voc = np.array([e in voc for e in etiquetas])
    desconocido = etiquetas_a == DESCONOCIDO
    mostrado = np.array([s['clase'] is not None for s in sugerencias])
    correcto_mostrado = np.array([s['clase'] is not None and s['clase'] == e for s, e in zip(sugerencias, etiquetas)])
    acierto_top1 = np.array([s['mejor'] == e for s, e in zip(sugerencias, etiquetas)])
    puntuacion = np.array([s['puntuacion'] for s in sugerencias], float)
    confianza = np.array([s['confianza'] for s in sugerencias], float)

    n_voc = int(en_voc.sum())
    cubiertos = correcto_mostrado & en_voc
    # Bootstrap de la cobertura agrupado por imagen (como s2-final).
    orden = sorted(set(grupos_a[en_voc]))
    idx = {g: i for i, g in enumerate(orden)}
    s = np.zeros(len(orden)); n = np.zeros(len(orden))
    for g, c in zip(grupos_a[en_voc], cubiertos[en_voc]):
        s[idx[g]] += c; n[idx[g]] += 1
    if len(orden):
        w = np.random.default_rng(semilla).multinomial(len(orden), np.full(len(orden), 1 / len(orden)), size=remuestreos)
        dist = (w @ s) / np.maximum(w @ n, 1)
        ic_cob = [float(x) for x in np.quantile(dist, [0.025, 0.975])]
    else:
        ic_cob = [0.0, 0.0]

    n_most = int(mostrado.sum()); n_ok = int(correcto_mostrado.sum())
    wil = est.wilson(n_ok, n_most)
    # Bootstrap de la precisión agrupado (T1 v2): mismos grupos, remuestreos y semilla.
    orden_p = sorted(set(grupos_a)); idx_p = {g: i for i, g in enumerate(orden_p)}
    sp = np.zeros(len(orden_p)); npm = np.zeros(len(orden_p))
    for g, m_, c_ in zip(grupos_a, mostrado, correcto_mostrado):
        sp[idx_p[g]] += c_; npm[idx_p[g]] += m_
    if n_most:
        wp = np.random.default_rng(semilla).multinomial(len(orden_p), np.full(len(orden_p), 1 / len(orden_p)), size=remuestreos)
        dist_p = (wp @ sp) / np.maximum(wp @ npm, 1)
        ic_pre_g = [float(x) for x in np.quantile(dist_p, [0.025, 0.975])]
    else:
        ic_pre_g = [0.0, 0.0]
    return {
        't1_cobertura': {'valor': float(cubiertos.sum() / n_voc) if n_voc else 0.0, 'ic95': ic_cob, 'n': n_voc},
        't1_precision': {'valor': n_ok / n_most if n_most else 0.0, 'ic95': [wil[0], wil[1]], 'n': n_most},
        't1_precision_wilson_li': {'valor': wil[0], 'n': n_most},
        't1_precision_grupos': {'valor': n_ok / n_most if n_most else 0.0, 'ic95': ic_pre_g, 'n': n_most,
                                'grupos': len(orden_p)},
        't1_auroc': {'valor': est.auroc(puntuacion[en_voc], puntuacion[desconocido]) if en_voc.any() and desconocido.any()
                     else float('nan'), 'n': int(en_voc.sum() + desconocido.sum())},
        't1_ece': {'valor': est.ece(confianza, acierto_top1, contenedores), 'n': len(sugerencias)},
        't1_mostrados_fuera_vocabulario': {'valor': int((mostrado & ~en_voc & ~desconocido).sum()),
                                           'n': int((~en_voc & ~desconocido).sum())},
        't1_mostrados_desconocidos': {'valor': int((mostrado & desconocido).sum()), 'n': int(desconocido.sum())},
    }


def criterios(m: dict, u: dict) -> list[dict]:
    """Criterios de T1 a partir de las métricas de una evaluación S2 sellada. u: bloque «T1» de criterios.json."""
    def c(nombre, cumple, valor, umbral):
        return {'criterio': nombre, 'cumple': cumple, 'valor': valor, 'umbral': umbral}
    if not m or 't1_cobertura' not in m:
        return [{'criterio': n, 'cumple': None, 'valor': None, 'umbral': None, 'nota': 'Sin evaluación T1 en S2.'}
                for n in ('T1-cobertura', 'T1-precision', 'T1-auroc', 'T1-ece')]
    cob, pre, li = m['t1_cobertura'], m['t1_precision'], m['t1_precision_wilson_li']['valor']
    if u.get('version', 1) >= 2:
        if 't1_precision_grupos' not in m:
            raise ValueError('T1 v2 exige t1_precision_grupos: recalcula las métricas con t1.py actual')
        li = min(li, m['t1_precision_grupos']['ic95'][0])
    auroc, ece = m['t1_auroc']['valor'], m['t1_ece']['valor']
    return [
        c('T1-cobertura', cob['ic95'][0] > u['min_li_cobertura'], f'{cob["valor"]:.4f} (IC95 {cob["ic95"][0]:.4f}–{cob["ic95"][1]:.4f})',
          f'límite inferior > {u["min_li_cobertura"]}'),
        c('T1-precision', pre['valor'] >= u['min_precision'] and li >= u['min_wilson_precision'],
          f'{pre["valor"]:.4f} (LI {li:.4f}, n={pre["n"]})',
          f'≥ {u["min_precision"]} y LI ≥ {u["min_wilson_precision"]}' + (' (mínimo de Wilson y bootstrap por grupos)' if u.get('version', 1) >= 2 else ' (Wilson)')),
        c('T1-auroc', bool(np.isfinite(auroc)) and auroc >= u['min_auroc'], f'{auroc:.4f}', f'≥ {u["min_auroc"]}'),
        c('T1-ece', bool(np.isfinite(ece)) and ece <= u['max_ece'], f'{ece:.4f}', f'≤ {u["max_ece"]} ({u["contenedores_ece"]} intervalos)'),
    ]
