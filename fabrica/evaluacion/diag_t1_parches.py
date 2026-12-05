"""Diagnóstico T1 (solo desarrollo, sin sellados): ¿mejora «CLS + media de parches» frente al CLS solo?

DINOv2 recomienda, para clasificar con una capa lineal, concatenar el token CLS y la media de los tokens de parche.
Aquí se comprueba con el mismo extractor de producción (dinov2s-q8, misma salida `last_hidden_state`), el registro
certificado T1b, el código de codex y el plan 0.5.0. Se compara solo la configuración «lineal» sobre tres
representaciones:

- `cls`: control; debe reproducir T1b-02;
- `media`: solo la media de los parches;
- `cls+media`: concatenación de ambos, cada uno normalizado L2.

Usa el filtro interno de calibración cruzada (5 semillas), sin desarrollo fresco ni consulta sellada. La regla de
lectura está fijada en `fabrica/evaluacion/t1-f2/README.md` antes de ejecutar.

    fabrica/entrenamiento/local/venv/bin/python fabrica/evaluacion/diag_t1_parches.py
"""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path
from time import process_time, time

import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
LAB = RAIZ / 'fabrica/entrenamiento/laboratorio'
sys.path[:0] = [str(LAB), str(AQUI), str(RAIZ / 'fabrica/comun')]

REGISTRO = RAIZ / 'fabrica/entrenamiento/local/registro-t1b'
RECORTES = RAIZ / 'fabrica/entrenamiento/local/recortes-t1b'
RECEPCION = 'coordinacion/solicitudes/claude-20261205-recepcion-t1b.json'
LOCAL = AQUI / 'local/diag-t1-parches'
SALIDA = AQUI / 't1-f2/diag-parches/resultado.json'

_s = _cargar = None


def _inicio():
    global _s, _cargar
    import onnxruntime as ort
    import vectorizar
    f = vectorizar.ficha('dinov2s-q8@1.0.0')
    art = RAIZ / 'public/models/dinov2s-q8.onnx'
    vectorizar.comprobar_artefacto(f, art)
    op = ort.SessionOptions(); op.intra_op_num_threads = 1; op.inter_op_num_threads = 1
    _s = ort.InferenceSession(str(art), op, providers=['CPUExecutionProvider'])
    _cargar = (f['interfaz']['entrada']['nombre'], vectorizar.preprocesador(f, 'bicubica'))


def _uno(ruta: str):
    nombre, cargar = _cargar
    h = _s.run(None, {nombre: cargar(Path(ruta))[0][None].astype(np.float32)})[0][0]
    return h[0], h[1:].mean(0)


def extraer(rutas: list[Path]) -> tuple[np.ndarray, np.ndarray]:
    with Pool(4, initializer=_inicio) as p:
        r = p.map(_uno, [str(x) for x in rutas], chunksize=64)
    return np.stack([a for a, _ in r]).astype('<f4'), np.stack([b for _, b in r]).astype('<f4')


def l2(x):
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-8)


def main() -> None:
    import ejecutar as ej
    from calibracion import cruzar
    from metodos import ajustar
    from metricas import elegible, medir
    from paquetes import DESCONOCIDO, cargar
    from receta import leer_json
    from regenerar import ruta_recorte

    plan = leer_json(LAB / 'plan-f2.json')
    if plan['version'] != '0.5.0':
        sys.exit('El diagnóstico usa el plan 0.5.0')
    paq = cargar(REGISTRO, pliegues=plan['pliegues'], recepcion=RECEPCION)
    LOCAL.mkdir(parents=True, exist_ok=True)
    if not (LOCAL / 'media.npy').exists():
        t0, r0 = process_time(), time()
        cls, media = extraer([ruta_recorte(RECORTES, f) for f in paq.filas])
        np.save(LOCAL / 'cls.npy', cls); np.save(LOCAL / 'media.npy', media)
        print(json.dumps({'extraccion_s': round(time() - r0, 1), 'cpu_proceso_padre_s': round(process_time() - t0, 1)}))
    cls, media = np.load(LOCAL / 'cls.npy'), np.load(LOCAL / 'media.npy')
    referencia = np.asarray(paq.vectores)
    coseno = np.sum(l2(cls) * l2(referencia), axis=1)
    representaciones = {'cls': cls, 'media': media, 'cls+media': np.hstack([l2(cls), l2(media)]).astype('<f4')}

    criterios = leer_json(ej.CRITERIOS)['T1']
    crit_umbral = dict(criterios, min_wilson_precision=max(criterios['min_wilson_precision'], criterios['min_precision']))
    mezcla = plan['mezcla_interna']
    regla = dict(plan['politica_base'])
    salida = {'plan': plan['version'], 'sellado': False, 'datos': 'calibración cruzada del registro T1b (sin desarrollo fresco)',
              'coseno_cls_frente_vectores_registro': {'min': float(coseno.min()), 'mediana': float(np.median(coseno))},
              'representaciones': {}}
    for nombre, matriz in representaciones.items():
        p = replace(paq, vectores=matriz)
        x, y, g = ej.separar(p, 'entrenamiento', campo_grupo='instancia_fisica')
        voc = p.identidad['vocabulario']
        sel = np.isin(y, voc)
        neg = ~sel & (y != DESCONOCIDO) & np.char.startswith(g, 'openimages-v7/')
        negativos = (x[neg], y[neg], g[neg])
        x, y, g = x[sel], y[sel], g[sel]
        xc, yc, gc = ej.separar(p, 'calibracion')
        desc = yc == DESCONOCIDO
        t0 = process_time()
        modelo = ajustar('lineal', x, y, g, plan['semillas'][0], plan['ajuste'], negativos=negativos,
                         regla_negativos=plan['negativos_lineal'])
        logits, dist = modelo.puntuar(xc)
        dom_c = np.isin(yc, modelo.clases)
        pesos_ajuste = lambda filas: ej.pesos_presentes(dom_c[filas], desc[filas], mezcla)  # noqa: E731
        semillas = []
        for s in plan['semillas']:
            pred = cruzar(logits, dist, yc, gc, modelo.clases, regla, crit_umbral, plan['pliegues'], s, desc, pesos_ajuste)
            m = medir(yc, gc, modelo.clases, pred, remuestreos=plan['remuestreos'], universo=None, mezcla=mezcla)
            semillas.append({'semilla': s, 'elegible': bool(elegible(m, criterios)), 'precision': m['precision'],
                             'precision_li_conservador': m['precision_li_conservador'],
                             'cobertura_correcta': m['cobertura_correcta'], 'ic95_cobertura_correcta': m['ic95_cobertura_correcta'],
                             'auroc': m['auroc'], 'ece_top1': m['ece_top1'],
                             'exactitud_equilibrada_top1_conocidas': m['exactitud_equilibrada_top1_conocidas']})
        salida['representaciones'][nombre] = {'dimension': int(matriz.shape[1]), 'cpu_s': round(process_time() - t0, 1),
                                              'semillas_elegibles': sum(q['elegible'] for q in semillas),
                                              'semillas': semillas}
        print(nombre, salida['representaciones'][nombre]['semillas_elegibles'],
              [round(q['precision'] or 0, 3) for q in semillas], [round(q['ic95_cobertura_correcta'][0], 3) for q in semillas],
              [round(q['ece_top1'], 3) for q in semillas], flush=True)
    SALIDA.parent.mkdir(parents=True, exist_ok=True)
    SALIDA.write_text(json.dumps(salida, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
