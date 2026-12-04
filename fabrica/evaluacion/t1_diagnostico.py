"""Diagnóstico de una cabeza T1: dónde falla, no si se publica.

Complementa a t1.py. Las métricas y criterios de decisión son los de t1.py y criterios.json; nada de aquí cambia una
decisión. Su objetivo es encontrar defectos que una media oculta:

- **Confusiones:** matriz real → sugerida, con «abstiene» como columna, y las confusiones más frecuentes.
- **Riesgo-cobertura:** al variar el umbral sobre las puntuaciones, cobertura correcta frente a riesgo selectivo
  (errores entre mostrados) y aceptación de desconocidos. El punto del umbral congelado se marca. Es descriptivo: el
  umbral **no** se reajusta con estos datos.
- **Abstención por clase.**
- **Estratos:** cobertura, precisión, emisión y rechazo de desconocidos por dominio, instancia física, sesión
  (en CORe50, sustituto de iluminación y fondo) y escala (fracción de imagen de la caja). La estabilidad entre
  entornos es la diferencia máxima entre estratos con n suficiente.
- **Clases pequeñas:** las que tienen < N_MIN recortes o < G_MIN grupos se marcan como no evaluables por separado.
- **Fiabilidad:** contenedores de confianza con su acierto (la curva del ECE).
- **Representación:** con los vectores, 1-NN coseno dejando fuera el grupo propio (instancia o imagen), solo sobre
  clases presentes en ≥ 2 grupos. Mide si el espacio generaliza entre objetos físicos sin aprender nada; no es una
  métrica de la cabeza. En el desarrollo CORe50 A0 cada clase tiene una sola instancia y no es medible.
- **Coste:** tamaño de la cabeza y tiempo medio por aplicación en esta CPU (comparativo, no del iPhone).

Las alertas señalan defectos concretos (una clase con precisión mostrada muy baja, un estrato que se hunde). Son
para investigar, no para justificar.

Separación de lo sellado: en un protocolo sellado (S2, S3) el diagnóstico se calcula solo en la caché local del
evaluador y nunca se publica ni se entrega a los carriles de entrenamiento (`publicable = False`). Las confusiones
por clase de S2 son señal de ajuste.

Umbrales fijados el 2026-12-04, antes de cualquier evaluación de S2: N_MIN = 20, G_MIN = 3, tramos de escala
< 0,1, 0,1–0,4 y ≥ 0,4, precisión de alerta < 0,5 con ≥ 10 mostrados, y caída de estrato > 0,25 frente al global.
"""
from __future__ import annotations

import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

import estadistica as est
from t1 import DESCONOCIDO

N_MIN = 20
G_MIN = 3
TRAMOS_ESCALA = ((0.1, 'pequeña'), (0.4, 'mediana'), (float('inf'), 'grande'))
ALERTA_PRECISION = 0.5
ALERTA_MIN_MOSTRADOS = 10
ALERTA_CAIDA = 0.25
ABSTIENE = '(abstiene)'


def tramo_escala(area: float) -> str:
    for limite, nombre in TRAMOS_ESCALA:
        if area < limite:
            return nombre
    raise ValueError(area)


def estratos_de_filas(filas: list[dict], tipo: str) -> dict[str, list[str]]:
    """Estratos disponibles en las filas del protocolo, en su orden."""
    if tipo == 'recortes_abiertos':
        return {'dominio': [f.get('fuente', 'openimages') for f in filas],
                'escala': [tramo_escala((f['caja'][1] - f['caja'][0]) * (f['caja'][3] - f['caja'][2])) for f in filas]}
    if tipo == 'core50_a0_t1':
        return {'dominio': ['core50'] * len(filas), 'sesion': [f's{f.get("sesion", "?")}' for f in filas],
                'instancia': [f'{f["clase"]}#o{f["objeto"]}' for f in filas]}
    if tipo == 'objectnet_t1':
        return {'dominio': ['objectnet'] * len(filas)}
    raise ValueError(f'tipo sin estratos: {tipo}')


def _resumen(sel, en_voc, desconocido, mostrado, correcto):
    n_voc = int((sel & en_voc).sum()); n_desc = int((sel & desconocido).sum()); n_most = int((sel & mostrado).sum())
    ok = int((sel & correcto).sum())
    return {'n': int(sel.sum()), 'n_vocabulario': n_voc, 'n_desconocidos': n_desc, 'mostrados': n_most,
            'cobertura': ok / n_voc if n_voc else None,
            'precision': ok / n_most if n_most else None,
            'precision_wilson_li': est.wilson(ok, n_most)[0] if n_most else None,
            'emision': n_most / int(sel.sum()) if sel.any() else None,
            'rechazo_desconocidos': 1 - int((sel & desconocido & mostrado).sum()) / n_desc if n_desc else None}


def representacion(vectores: np.ndarray, etiquetas: list[str], grupos: list[str], vocabulario: list[str]) -> dict:
    """1-NN coseno sobre los recortes del vocabulario, excluyendo los vecinos del mismo grupo."""
    voc = set(vocabulario)
    # Solo cuentan los recortes cuya clase aparece en otro grupo: si no, el vecino correcto no existe y el 0 engaña.
    grupos_clase = defaultdict(set)
    for e_, g_ in zip(etiquetas, grupos):
        grupos_clase[e_].add(g_)
    idx = np.array([i for i, e in enumerate(etiquetas) if e in voc and len(grupos_clase[e]) >= 2], dtype=int)
    excluidos = sum(1 for e in etiquetas if e in voc) - len(idx)
    if len(idx) < 2:
        return {'n': int(len(idx)), 'excluidos_clase_con_un_grupo': excluidos, 'acierto_1nn_otro_grupo': None,
                'nota': 'Ninguna clase tiene recortes en dos grupos: la separabilidad entre instancias no es medible aquí.'}
    v = vectores[idx].astype(np.float64)
    v /= np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
    g = np.array(grupos, dtype=object)[idx]; e = np.array(etiquetas, dtype=object)[idx]
    sim = v @ v.T
    sim[g[:, None] == g[None, :]] = -np.inf
    validos = np.isfinite(sim).any(axis=1)
    vecino = sim.argmax(axis=1)
    acierto = (e[vecino] == e) & validos
    por_clase = {c: float(acierto[(e == c) & validos].mean()) for c in sorted(set(e)) if ((e == c) & validos).any()}
    return {'n': int(validos.sum()), 'excluidos_clase_con_un_grupo': excluidos, 'acierto_1nn_otro_grupo': float(acierto[validos].mean()) if validos.any() else None,
            'por_clase': por_clase}


def coste(ruta_cabeza: Path, aplicar, vector: np.ndarray, repeticiones: int = 200) -> dict:
    tam = {p.name: p.stat().st_size for p in sorted(Path(ruta_cabeza).parent.glob('cabeza.*'))}
    aplicar(vector)
    t0 = time.perf_counter()
    for _ in range(repeticiones):
        aplicar(vector)
    return {'bytes': tam, 'us_por_aplicacion_cpu': (time.perf_counter() - t0) / repeticiones * 1e6,
            'nota': 'Comparativo en la CPU del evaluador; no es una medida del iPhone.'}


def diagnosticar(sugerencias: list[dict], etiquetas: list[str], grupos: list[str], vocabulario: list[str],
                 estratos: dict[str, list[str]] | None = None, umbral: float | None = None,
                 vectores: np.ndarray | None = None, contenedores: int = 10, puntos: int = 41) -> dict:
    n = len(sugerencias)
    if not (n == len(etiquetas) == len(grupos)):
        raise ValueError('sugerencias, etiquetas y grupos deben tener la misma longitud')
    voc = set(vocabulario)
    e = np.array(etiquetas, dtype=object); g = np.array(grupos, dtype=object)
    en_voc = np.array([x in voc for x in etiquetas]); desconocido = e == DESCONOCIDO
    sug = np.array([s['clase'] if s['clase'] is not None else ABSTIENE for s in sugerencias], dtype=object)
    mostrado = sug != ABSTIENE
    correcto = mostrado & (sug == e)
    punt = np.array([s['puntuacion'] for s in sugerencias], float)
    conf = np.array([s['confianza'] for s in sugerencias], float)
    mejor = np.array([s['mejor'] for s in sugerencias], dtype=object)

    # Confusiones (real → sugerida).
    matriz: dict[str, Counter] = defaultdict(Counter)
    for r, s in zip(e, sug):
        matriz[r][s] += 1
    confusiones = sorted(((c, r, s) for r, fila in matriz.items() for s, c in fila.items() if s not in (r, ABSTIENE)),
                         key=lambda x: (-x[0], x[1], x[2]))

    # Riesgo-cobertura: el umbral recorre los cuantiles de la puntuación; se aplica a la clase top-1 («mejor»).
    acierto_mejor = mejor == e
    curva = []
    for u in np.unique(np.quantile(punt, np.linspace(0, 1, puntos))):
        m = punt >= u
        ok = m & acierto_mejor
        curva.append({'umbral': float(u), 'emision': float(m.mean()),
                      'cobertura': float((ok & en_voc).sum() / en_voc.sum()) if en_voc.any() else None,
                      'riesgo': float(1 - ok.sum() / m.sum()) if m.any() else None,
                      'acepta_desconocidos': float((m & desconocido).sum() / desconocido.sum()) if desconocido.any() else None})
    # Área bajo riesgo-cobertura selectiva (ordenando por puntuación descendente): menor es mejor.
    orden = np.argsort(-punt, kind='stable')
    riesgos = np.cumsum(~acierto_mejor[orden]) / np.arange(1, n + 1)
    aurc = float(riesgos.mean()) if n else None

    # Abstención y precisión por clase del vocabulario.
    por_clase = {}
    for c in sorted(voc | ({DESCONOCIDO} if desconocido.any() else set())):
        sel = e == c
        if not sel.any():
            continue
        r = _resumen(sel, en_voc, desconocido, mostrado, correcto)
        r['grupos'] = len(set(g[sel]))
        r['abstencion'] = float((~mostrado[sel]).mean())
        r['mostrado_como_esta'] = int((sug == c).sum())
        r['precision_como_esta'] = float((correcto & (sug == c)).sum() / (sug == c).sum()) if (sug == c).any() else None
        r['evaluable'] = bool(c == DESCONOCIDO or (sel.sum() >= N_MIN and r['grupos'] >= G_MIN))
        por_clase[c] = r

    glob = _resumen(np.ones(n, bool), en_voc, desconocido, mostrado, correcto)
    por_estrato = {}
    for nombre, valores in (estratos or {}).items():
        if len(valores) != n:
            raise ValueError(f'el estrato {nombre} no tiene {n} valores')
        v = np.array(valores, dtype=object)
        por_estrato[nombre] = {str(x): _resumen(v == x, en_voc, desconocido, mostrado, correcto) for x in sorted(set(valores))}

    # Fiabilidad (contenedores de ancho fijo, como el ECE de t1.py).
    bordes = np.linspace(0, 1, contenedores + 1)
    fiabilidad = []
    for i in range(contenedores):
        m = (conf >= bordes[i]) & ((conf < bordes[i + 1]) if i < contenedores - 1 else (conf <= 1))
        if m.any():
            fiabilidad.append({'intervalo': [float(bordes[i]), float(bordes[i + 1])], 'n': int(m.sum()),
                               'confianza_media': float(conf[m].mean()), 'acierto': float(acierto_mejor[m].mean())})

    alertas = []
    for c, r in por_clase.items():
        if c == DESCONOCIDO:
            continue
        if r['mostrado_como_esta'] >= ALERTA_MIN_MOSTRADOS and r['precision_como_esta'] < ALERTA_PRECISION:
            alertas.append(f'«{c}» se muestra {r["mostrado_como_esta"]} veces con precisión {r["precision_como_esta"]:.2f}')
        if not r['evaluable']:
            alertas.append(f'«{c}»: {r["n"]} recortes en {r["grupos"]} grupos; no evaluable por separado')
    for nombre, valores in por_estrato.items():
        for x, r in valores.items():
            if r['n_vocabulario'] >= N_MIN and r['cobertura'] is not None and glob['cobertura'] is not None \
                    and glob['cobertura'] - r['cobertura'] > ALERTA_CAIDA:
                alertas.append(f'{nombre}={x}: cobertura {r["cobertura"]:.2f} frente a {glob["cobertura"]:.2f} global')
    estabilidad = {}
    for nombre, valores in por_estrato.items():
        cob = [r['cobertura'] for r in valores.values() if r['n_vocabulario'] >= N_MIN and r['cobertura'] is not None]
        estabilidad[nombre] = {'estratos_con_n_suficiente': len(cob),
                               'diferencia_maxima_cobertura': float(max(cob) - min(cob)) if len(cob) >= 2 else None}

    salida = {'global': glob, 'confusiones_principales': [{'n': c, 'real': r, 'sugerida': s} for c, r, s in confusiones[:15]],
              'matriz': {r: dict(f) for r, f in sorted(matriz.items())}, 'riesgo_cobertura': curva, 'aurc': aurc,
              'umbral_congelado': umbral, 'por_clase': por_clase, 'por_estrato': por_estrato,
              'estabilidad': estabilidad, 'fiabilidad': fiabilidad, 'alertas': alertas,
              'umbrales_diagnostico': {'n_min': N_MIN, 'g_min': G_MIN, 'alerta_precision': ALERTA_PRECISION,
                                       'alerta_min_mostrados': ALERTA_MIN_MOSTRADOS, 'alerta_caida': ALERTA_CAIDA,
                                       'tramos_escala': [t[0] for t in TRAMOS_ESCALA[:-1]]}}
    if vectores is not None:
        salida['representacion'] = representacion(vectores, etiquetas, grupos, vocabulario)
    return salida
