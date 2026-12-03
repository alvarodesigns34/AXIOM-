"""Conjuntos sellados y detección de fugas (carril claude).

Una línea de fabrica/evaluacion/sellado/<protocolo>.jsonl (contrato sellado.schema.json) identifica lo que ningún
carril puede usar para entrenar, calibrar o elegir: un elemento concreto ({conjunto, id, sha256?}) o un prefijo
de ids ({conjunto, prefijo}), por ejemplo todas las sesiones 10 y 11 de CORe50.

    python3 -I fabrica/evaluacion/sellado.py sellar <protocolo> <conjunto> <candidatos.txt> <n> <semilla>
    python3 -I fabrica/evaluacion/sellado.py fugas <manifiesto.jsonl> [--vectores-entrenamiento a.json --vectores-sellados b.json]

«sellar» elige n ids de una lista oficial con una semilla publicada y deja constancia del SHA-256 de la lista de
origen, así cualquiera puede reproducir la selección. «fugas» comprueba un manifiesto de entrenamiento (una línea
JSON por imagen: conjunto, id, sha256) contra todo lo sellado y, con vectores, busca casi duplicados (coseno ≥ 0,97).
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
DIR = AQUI / 'sellado'
sys.path.insert(0, str(AQUI.parent / 'comun'))
import axiom3  # noqa: E402

UMBRAL_DUPLICADO = 0.97


def entradas(directorio: Path = DIR) -> list[dict]:
    out = []
    for ruta in sorted(directorio.glob('*.jsonl')):
        for n, linea in enumerate(ruta.read_text(encoding='utf-8').splitlines(), 1):
            if linea.strip():
                d = json.loads(linea)
                if 'conjunto' not in d or not ('id' in d or 'prefijo' in d):
                    raise ValueError(f'{ruta.name}:{n}: cada línea necesita conjunto e id o prefijo.')
                out.append(d)
    return out


def sellar(protocolo: str, conjunto: str, candidatos: list[str], n: int, semilla: int, criterio: str,
           directorio: Path = DIR) -> dict:
    """Selección reproducible: permutación con semilla publicada sobre la lista ordenada y sin duplicados."""
    lista = sorted(set(candidatos))
    huella = hashlib.sha256('\n'.join(lista).encode()).hexdigest()
    elegidos = sorted(np.random.default_rng(semilla).permutation(len(lista))[:n].tolist())
    directorio.mkdir(parents=True, exist_ok=True)
    lineas = [json.dumps({'conjunto': conjunto, 'id': lista[i]}, ensure_ascii=False) for i in elegidos]
    (directorio / f'{protocolo}.jsonl').write_text('\n'.join(lineas) + '\n', encoding='utf-8')
    cab = {'protocolo': protocolo, 'conjunto': conjunto, 'fecha': dt.date.today().isoformat(), 'semilla': semilla,
           'elegidos': len(elegidos), 'candidatos': len(lista), 'sha256_candidatos': huella,
           'sha256_sellado': axiom3.sha256_archivo(directorio / f'{protocolo}.jsonl'), 'criterio': criterio}
    (directorio / f'{protocolo}.json').write_text(json.dumps(cab, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return cab


def fugas(manifiesto: list[dict], sellados: list[dict] | None = None) -> list[str]:
    """Elementos del manifiesto que coinciden con lo sellado por id, por prefijo o por SHA-256."""
    sellados = entradas() if sellados is None else sellados
    ids = {(s['conjunto'], s['id']) for s in sellados if 'id' in s}
    prefijos = [(s['conjunto'], s['prefijo']) for s in sellados if 'prefijo' in s]
    hashes = {s['sha256'] for s in sellados if s.get('sha256')}
    out = []
    for m in manifiesto:
        c, i = m['conjunto'], m['id']
        if (c, i) in ids:
            out.append(f'{c}:{i} está sellado')
        elif any(c == pc and i.startswith(p) for pc, p in prefijos):
            out.append(f'{c}:{i} cae en un prefijo sellado')
        elif m.get('sha256') and m['sha256'] in hashes:
            out.append(f'{c}:{i} es idéntico (SHA-256) a una imagen sellada')
    return out


def casi_duplicados(entrenamiento: np.ndarray, sellados: np.ndarray, umbral: float = UMBRAL_DUPLICADO, bloque: int = 4096) -> list[tuple[int, int, float]]:
    """Pares (i_entrenamiento, j_sellado, coseno) por encima del umbral, en bloques para no agotar memoria."""
    a = entrenamiento / (np.linalg.norm(entrenamiento, axis=1, keepdims=True) + 1e-9)
    b = sellados / (np.linalg.norm(sellados, axis=1, keepdims=True) + 1e-9)
    out = []
    for i in range(0, len(a), bloque):
        s = a[i:i + bloque] @ b.T
        j = s.argmax(1); m = s[np.arange(len(s)), j]
        for k in np.where(m >= umbral)[0]:
            out.append((i + int(k), int(j[k]), float(m[k])))
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='orden', required=True)
    s = sub.add_parser('sellar'); s.add_argument('protocolo'); s.add_argument('conjunto'); s.add_argument('candidatos', type=Path)
    s.add_argument('n', type=int); s.add_argument('semilla', type=int); s.add_argument('--criterio', default='')
    f = sub.add_parser('fugas'); f.add_argument('manifiesto', type=Path)
    f.add_argument('--vectores-entrenamiento', type=Path); f.add_argument('--vectores-sellados', type=Path)
    a = p.parse_args()
    if a.orden == 'sellar':
        print(json.dumps(sellar(a.protocolo, a.conjunto, a.candidatos.read_text(encoding='utf-8').split(), a.n, a.semilla, a.criterio), ensure_ascii=False, indent=2))
    else:
        man = [json.loads(l) for l in a.manifiesto.read_text(encoding='utf-8').splitlines() if l.strip()]
        problemas = fugas(man)
        if a.vectores_entrenamiento and a.vectores_sellados:
            va, ia, ca = axiom3.leer_vectores(a.vectores_entrenamiento)
            vb, ib, _ = axiom3.leer_vectores(a.vectores_sellados, ca['espacio'])
            problemas += [f'{ia[i]} es casi duplicado de {ib[j]} (coseno {c:.3f})' for i, j, c in casi_duplicados(va, vb)]
        print('\n'.join(problemas) or 'Sin fugas.')
        sys.exit(1 if problemas else 0)
