"""Protocolo S1 (regresión) sobre CORe50: K=5 v1.2 y bucle de uso 2.0.

S1-K5 reutiliza el código del benchmark (experiments/core50_eval.py) para que las cifras sean las mismas que
las publicadas, pero conserva el resultado de CADA elemento y semilla para poder comparar modelos de forma
emparejada. S1-bucle ejecuta el simulador de uso con el código de producción (experiments/core50_loop.ts).
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[2]


def _benchmark():
    spec = importlib.util.spec_from_file_location('core50_eval', RAIZ / 'experiments' / 'core50_eval.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _metadatos(ce, nombres: list[str]) -> None:
    meta = []
    for n in nombres:
        s, o = n.split('/')[:2]
        s, o = int(s[1:]), int(o[1:])
        meta.append((s, o, (o - 1) // 5, (o - 1) % 5))
    ce.SESS, ce.OBJ, ce.CAT, ce.INST = np.array(meta).T


def k5(original: np.ndarray, espejo: np.ndarray, nombres: list[str], protocolo: dict) -> dict:
    """Devuelve, por tarea, matrices (semillas × elementos) de aciertos y rechazos, y los grupos objeto×sesión."""
    ce = _benchmark()
    _metadatos(ce, nombres)
    salida = {}
    for tarea in ce.tasks():
        conf = protocolo['tareas'][tarea['name']]
        metodo = ce.METHODS[conf['metodo']]
        kq, uq = np.where(tarea['test_known'])[0], np.where(tarea['test_unknown'])[0]
        bg = original[np.where(tarea['background'])[0]]
        aciertos, rechazos, cerrada, auroc, sk_all, su_all = [], [], [], [], [], []
        for semilla in protocolo['semillas']:
            tr = ce.sample(tarea, protocolo['vistas'], semilla)
            y = tarea['label'][tr]
            Xtr = np.concatenate([original[tr], espejo[tr]])
            ytr = np.concatenate([y, y]); gtr = np.concatenate([ce.SESS[tr], ce.SESS[tr]])
            m = metodo(Xtr, ytr, gtr, bg)
            pk, sk = m.decide(original[kq]); pu, su = m.decide(original[uq])
            aciertos.append(pk == tarea['label'][kq]); rechazos.append(pu == -1)
            cerrada.append((m.classes[m.score(original[kq]).argmax(1)] == tarea['label'][kq]).mean())
            auroc.append(ce.auroc(sk, su)); sk_all.append(sk); su_all.append(su)
        grupo = lambda idx: ce.OBJ[idx] * 100 + ce.SESS[idx]
        salida[tarea['name']] = {
            'aciertos': np.array(aciertos, np.int8), 'rechazos': np.array(rechazos, np.int8),
            'grupos_k': grupo(kq), 'grupos_u': grupo(uq), 'clase_k': tarea['label'][kq],
            'cerrada': np.array(cerrada), 'auroc': np.array(auroc),
            'puntuacion_k': np.array(sk_all), 'puntuacion_u': np.array(su_all)}
    return salida


def metricas_k5(r: dict) -> dict:
    """Métricas agregadas con los mismos nombres que coordinacion/registro/resultados/base-*.json."""
    out = {}
    for t, d in r.items():
        conocidos, rechazo = d['aciertos'].mean(1), d['rechazos'].mean(1)
        bal = (conocidos + rechazo) / 2
        por_clase = {int(c): float(d['aciertos'][:, d['clase_k'] == c].mean()) for c in np.unique(d['clase_k'])}
        out[f'k5_{t}_exactitud_equilibrada'] = {'valor': float(bal.mean()), 'desviacion': float(bal.std()), 'n': int(d['aciertos'].shape[1] + d['rechazos'].shape[1])}
        out[f'k5_{t}_auroc'] = {'valor': float(d['auroc'].mean()), 'desviacion': float(d['auroc'].std())}
        out[f'k5_{t}_aciertos_conocidos'] = {'valor': float(conocidos.mean())}
        out[f'k5_{t}_rechazo_desconocidos'] = {'valor': float(rechazo.mean())}
        out[f'k5_{t}_cerrada'] = {'valor': float(d['cerrada'].mean())}
        out[f'k5_{t}_peor_clase'] = {'valor': min(por_clase.values())}
    return out


def guardar(r: dict, ruta: Path) -> None:
    np.savez_compressed(ruta, **{f'{t}__{k}': v for t, d in r.items() for k, v in d.items()})


def cargar(ruta: Path) -> dict:
    z = np.load(ruta)
    r: dict = {}
    for clave in z.files:
        t, k = clave.split('__')
        r.setdefault(t, {})[k] = z[clave]
    return r


def bucle(original: np.ndarray, espejo: np.ndarray, nombres: list[str], protocolo: dict) -> dict:
    """Ejecuta el simulador de uso 2.0 (código de producción) y devuelve la equilibrada final por semilla."""
    with tempfile.TemporaryDirectory() as d:
        np.save(Path(d) / 'emb.npy', np.stack([original, espejo], 1).astype(np.float32))
        (Path(d) / 'names.json').write_text(json.dumps(nombres))
        entorno = {**os.environ, 'AXIOM_DIM': str(original.shape[1])}
        subprocess.run(['node', '--experimental-strip-types', '--no-warnings', str(RAIZ / 'experiments' / 'core50_loop.ts'),
                        str(Path(d) / 'emb.npy'), str(Path(d) / 'names.json'), str(Path(d) / 'out.json'),
                        protocolo['fase'], ','.join(protocolo['estrategias'])],
                       check=True, cwd=RAIZ, env=entorno, stdout=subprocess.DEVNULL, timeout=protocolo.get('tiempo_max_s', 1800))
        res = json.loads((Path(d) / 'out.json').read_text())['results']
    salida = {}
    for tarea, por_estrategia in res.items():
        for estrategia, corridas in por_estrategia.items():
            fin = [c['log'][-1] for c in sorted(corridas, key=lambda c: c['seed'])]
            salida[f'{tarea}/{estrategia}'] = {
                'semillas': [c['seed'] for c in sorted(corridas, key=lambda c: c['seed'])],
                'equilibrada': [f['balanced'] for f in fin], 'rechazo': [f['unknownRej'] for f in fin],
                'conocidos': [f['known'] for f in fin]}
    return salida


def metricas_bucle(r: dict) -> dict:
    out = {}
    for clave, d in r.items():
        tarea, estrategia = clave.split('/')
        out[f'bucle_{tarea}_{estrategia}_equilibrada'] = {'valor': float(np.mean(d['equilibrada'])), 'desviacion': float(np.std(d['equilibrada'])), 'n': len(d['semillas'])}
        out[f'bucle_{tarea}_{estrategia}_rechazo'] = {'valor': float(np.mean(d['rechazo']))}
    return out
