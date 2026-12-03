"""Utilidades compartidas por los carriles de la fábrica de AXIOM 3.0 (carril claude; solo lectura para los demás).

Sin dependencias salvo numpy, que solo se importa al leer o escribir vectores. Uso:

    import sys; sys.path.insert(0, 'fabrica/comun')
    import axiom3
    axiom3.exigir_uso('core50', 'entrenamiento')     # falla si la licencia no lo permite
    clase = axiom3.clase_de('coco', 'cup')           # 'taza'
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
COORD = RAIZ / 'coordinacion'


def _leer(ruta: Path):
    with open(ruta, encoding='utf-8') as f:
        return json.load(f)


def taxonomia() -> dict:
    return _leer(COORD / 'taxonomia' / 'objetos.json')


def clases_activas() -> list[dict]:
    return [c for c in taxonomia()['clases'] if not c.get('retirada')]


def clase_de(fuente: str, nombre: str) -> str | None:
    """Id de la taxonomía para una clase de un conjunto (p. ej. fuente='coco'), o None si no corresponde a ninguna."""
    for c in clases_activas():
        if c['fuentes'].get(fuente) == nombre:
            return c['id']
    return None


def excluida(fuente: str, nombre: str) -> bool:
    """True si la clase de origen está excluida a propósito (personas, vehículos, seres vivos…)."""
    return any(x.get(fuente) == nombre for x in taxonomia()['excluidas'])


def conjunto(id_: str) -> dict:
    for ruta in sorted((COORD / 'registro' / 'datos').glob('*.json')):
        datos = _leer(ruta)
        if datos['id'] == id_:
            return datos
    raise KeyError(f'El conjunto «{id_}» no está en coordinacion/registro/datos/.')


def exigir_uso(id_: str, uso: str) -> None:
    """Lanza PermissionError si el conjunto no tiene la licencia verificada o no permite ese uso."""
    c = conjunto(id_)
    if not c['licencia']['verificada']:
        raise PermissionError(f'«{id_}»: licencia sin verificar en la fuente primaria.')
    estado = c['usos'][uso]
    if estado != 'permitido':
        raise PermissionError(f'«{id_}»: el uso «{uso}» está {estado}. Condiciones: {c["usos"].get("condiciones", "—")}')


def sha256_archivo(ruta: str | Path, bloque: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        while chunk := f.read(bloque):
            h.update(chunk)
    return h.hexdigest()


def _entradas_selladas() -> list[dict]:
    entradas = []
    for ruta in sorted((RAIZ / 'fabrica' / 'evaluacion' / 'sellado').glob('*.jsonl')):
        with open(ruta, encoding='utf-8') as f:
            entradas.extend(json.loads(linea) for linea in f if linea.strip())
    return entradas


def sellados() -> set[tuple[str, str]]:
    """(conjunto, id) de las imágenes selladas por id. Los prefijos están en prefijos_sellados()."""
    return {(d['conjunto'], d['id']) for d in _entradas_selladas() if 'id' in d}


def prefijos_sellados() -> set[tuple[str, str]]:
    """(conjunto, prefijo) sellados en bloque, p. ej. una sesión entera de CORe50."""
    return {(d['conjunto'], d['prefijo']) for d in _entradas_selladas() if 'prefijo' in d}


def esta_sellado(conjunto: str, ident: str, sha256: str | None = None) -> bool:
    """True si la imagen está sellada por id, por prefijo de su id o por su SHA-256. Úsalo antes de entrenar."""
    for d in _entradas_selladas():
        if sha256 and d.get('sha256') == sha256:
            return True
        if d['conjunto'] == conjunto and (d.get('id') == ident or ident.startswith(d.get('prefijo') or '\0')):
            return True
    return False


def escribir_vectores(base: str | Path, vectores, ids: list[str], *, espacio: str, modelo: str,
                      normalizada_l2: bool, conjuntos: list[str] | None = None, aumento: str = 'ninguno') -> dict:
    """Escribe <base>.npy (float32, N×D), <base>.jsonl (un id por fila) y <base>.json (cabecera, contrato vectores)."""
    import numpy as np
    v = np.ascontiguousarray(vectores, dtype='<f4')
    if v.ndim != 2 or v.shape[0] != len(ids):
        raise ValueError('vectores debe ser N×D con un id por fila.')
    base = Path(base)
    np.save(base.with_suffix('.npy'), v)
    with open(base.with_suffix('.jsonl'), 'w', encoding='utf-8') as f:
        for i in ids:
            f.write(json.dumps({'id': i}, ensure_ascii=False) + '\n')
    cabecera = {
        'espacio': espacio, 'modelo': modelo, 'dimension': int(v.shape[1]), 'filas': int(v.shape[0]),
        'normalizada_l2': normalizada_l2, 'aumento': aumento, 'conjuntos': conjuntos or [],
        'npy': {'ruta': base.with_suffix('.npy').name, 'sha256': sha256_archivo(base.with_suffix('.npy'))},
        'ids': {'ruta': base.with_suffix('.jsonl').name, 'sha256': sha256_archivo(base.with_suffix('.jsonl'))},
    }
    with open(base.with_suffix('.json'), 'w', encoding='utf-8') as f:
        json.dump(cabecera, f, ensure_ascii=False, indent=2)
    return cabecera


def leer_vectores(cabecera: str | Path, espacio: str | None = None):
    """Devuelve (vectores, ids, cabecera) tras comprobar hashes y, si se indica, el espacio vectorial."""
    import numpy as np
    cabecera = Path(cabecera)
    c = _leer(cabecera)
    if espacio and c['espacio'] != espacio:
        raise ValueError(f'Espacio «{c["espacio"]}» distinto de «{espacio}»: los vectores de espacios distintos no se comparan.')
    for clave in ('npy', 'ids'):
        ruta = cabecera.parent / c[clave]['ruta']
        if sha256_archivo(ruta) != c[clave]['sha256']:
            raise ValueError(f'{ruta}: el SHA-256 no coincide con la cabecera.')
    v = np.load(cabecera.parent / c['npy']['ruta'])
    with open(cabecera.parent / c['ids']['ruta'], encoding='utf-8') as f:
        ids = [json.loads(l)['id'] for l in f if l.strip()]
    if v.shape != (c['filas'], c['dimension']) or len(ids) != c['filas']:
        raise ValueError('Las dimensiones no coinciden con la cabecera.')
    return v, ids, c
