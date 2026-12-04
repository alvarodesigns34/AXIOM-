"""F1-K2 y A-F1-6 con vectores regenerados por el evaluador (nunca publicados).

- `k2`: casi duplicados (coseno ≥ 0,97, `sellado.casi_duplicados`) entre un paquete y lo sellado: S1 (solo sesiones
  3, 7, 10 y 11 de CORe50), S2 y S3. Publica solo ids del paquete y recuentos por conjunto sellado; nunca qué
  elemento sellado coincidió ni el coseno.
- `referencia`: decisiones de la referencia de centroides fijada en
  `coordinacion/solicitudes/claude-20261204-k3-paquete-t1-36.md` §3 (centroides de entrenamiento, argmax del coseno en
  calibración y desarrollo).
- `comparar`: decisiones de dos entornos (≤ 10 % distintas, |Δ aciertos| ≤ 1 punto en clases conocidas; plan §6.2).
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import sellado  # noqa: E402

LOCAL = AQUI / 'local'
SELLADOS = {
    'S1': LOCAL / 'dinov2s-q8_1.0.0/vectores',
    'S2': LOCAL / 's2/vectores',
    'S3': LOCAL / 's3/vectores',
}
SESIONES_S1 = {3, 7, 10, 11}


def jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text().splitlines() if l.strip()]


def cargar_sellado(nombre: str) -> np.ndarray:
    d = SELLADOS[nombre]
    v = np.load(d / 'original.npy')
    if nombre == 'S1':
        ids = [r['id'] for r in jsonl(d / 'original.jsonl')]
        v = v[[int(i.split('/')[0][1:]) in SESIONES_S1 for i in ids]]
    return v


def k2(vectores: Path, manifiesto: Path, excluir: set[str]) -> dict:
    ids = json.loads((vectores / 'ids.json').read_text())
    filas = {f['id']: f for f in jsonl(manifiesto)}
    if set(ids) != set(filas):
        sys.exit('ids de los vectores y del manifiesto distintos')
    v = np.load(vectores / 'lote1.npy')
    quedan = [i for i, x in enumerate(ids) if x not in excluir]
    out = {'filas_comprobadas': len(quedan), 'umbral_coseno': sellado.UMBRAL_DUPLICADO, 'por_sellado': {}, 'excluir': []}
    for nombre in SELLADOS:
        s = cargar_sellado(nombre)
        pares = sellado.casi_duplicados(v[quedan], s)
        afectados = sorted({ids[quedan[i]] for i, _, _ in pares})
        out['por_sellado'][nombre] = {'vectores_sellados': int(len(s)), 'filas_afectadas': len(afectados)}
        out['excluir'] += afectados
    out['excluir'] = sorted(set(out['excluir']))
    out['por_rol'] = dict(Counter(filas[i]['particion'] for i in out['excluir']))
    out['nota'] = 'Solo ids del paquete; no se revela qué elemento sellado coincidió ni el coseno.'
    return out


def referencia(vectores: Path, manifiesto: Path, excluir: set[str]) -> list[dict]:
    ids = json.loads((vectores / 'ids.json').read_text())
    filas = {f['id']: f for f in jsonl(manifiesto)}
    v = np.load(vectores / 'lote1.npy').astype(np.float64)
    v /= np.linalg.norm(v, axis=1, keepdims=True)
    pos = {x: i for i, x in enumerate(ids) if x not in excluir}
    clases = sorted({f['clase'] for x, f in filas.items() if x in pos and f['particion'] == 'entrenamiento'})
    cen = np.stack([v[[pos[x] for x, f in filas.items() if x in pos and f['particion'] == 'entrenamiento'
                       and f['clase'] == c]].mean(0) for c in clases])
    cen /= np.linalg.norm(cen, axis=1, keepdims=True)
    ev = [x for x in ids if x in pos and filas[x]['particion'] in ('calibracion', 'desarrollo')]
    pred = (v[[pos[x] for x in ev]] @ cen.T).argmax(1)
    return [{'id': x, 'prediccion': clases[k]} for x, k in zip(ev, pred)]


def comparar(a: Path, b: Path, manifiesto: Path) -> dict:
    da = {r['id']: r['prediccion'] for r in jsonl(a)}
    db = {r['id']: r['prediccion'] for r in jsonl(b)}
    if set(da) != set(db):
        sys.exit('los dos entornos no decidieron sobre las mismas filas')
    filas = {f['id']: f for f in jsonl(manifiesto)}
    ids = sorted(da)
    distintas = [x for x in ids if da[x] != db[x]]
    conocidas = [x for x in ids if filas[x]['clase'] != 'desconocido']
    acc = lambda d: sum(d[x] == filas[x]['clase'] for x in conocidas) / len(conocidas)  # noqa: E731
    fa, fb = len(distintas) / len(ids), (acc(da), acc(db))
    por_rol = {r: {'n': sum(filas[x]['particion'] == r for x in ids),
                   'distintas': sum(filas[x]['particion'] == r for x in distintas)} for r in ('calibracion', 'desarrollo')}
    return {'filas': len(ids), 'decisiones_distintas': len(distintas), 'fraccion_distintas': round(fa, 6),
            'aciertos_conocidas': [round(x, 6) for x in fb], 'delta_aciertos_puntos': round(100 * abs(fb[0] - fb[1]), 4),
            'por_rol': por_rol, 'cumple_10pct': fa <= 0.10, 'cumple_1punto': abs(fb[0] - fb[1]) <= 0.01,
            'tolerancia': 'plan §6.2 (experimental, no apta por sí sola para producción)'}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('orden', choices=['k2', 'referencia', 'comparar'])
    p.add_argument('--vectores', type=Path); p.add_argument('--manifiesto', type=Path, required=True)
    p.add_argument('--excluir', type=Path, help='JSON con la lista de ids de K5 a excluir')
    p.add_argument('--a', type=Path); p.add_argument('--b', type=Path)
    p.add_argument('--salida', type=Path, required=True)
    a = p.parse_args()
    ex = set(json.loads(a.excluir.read_text())) if a.excluir else set()
    if a.orden == 'k2':
        r = k2(a.vectores, a.manifiesto, ex)
        a.salida.write_text(json.dumps(r, ensure_ascii=False, indent=1) + '\n')
    elif a.orden == 'referencia':
        a.salida.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in referencia(a.vectores, a.manifiesto, ex)))
    else:
        r = comparar(a.a, a.b, a.manifiesto)
        a.salida.write_text(json.dumps(r, ensure_ascii=False, indent=1) + '\n')
    print(a.salida)
