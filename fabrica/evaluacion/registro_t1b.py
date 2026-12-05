"""Registro certificado de T1b (F2-T1b): registro T1 + negativos fuera del vocabulario, K3 con huellas.

Entradas integradas:

- Registro T1 certificado: `fabrica/evaluacion/registro-t1/` (manifiesto 0101e835…, atribuciones 01bbcef0…).
- Negativos T1b de antigravity (`0fe3f2c`): `fabrica/datos/t1b-negativos/manifiesto-t1b-negativos.jsonl`
  (ebcd7684…, 5335 filas) y `atribuciones-t1b-negativos.jsonl` (532e2249…).

El contrato de recepción admite un solo archivo de atribuciones, así que se unen en `atribuciones-t1b.jsonl` y el
campo `atribucion` de cada fila de Open Images pasa a nombrarlo. No cambia ningún otro campo. Hacen falta las huellas
privadas del evaluador (K5); el informe publicado solo contiene recuentos.

    python3 -I fabrica/evaluacion/registro_t1b.py
"""
from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI))
import auditar_f1  # noqa: E402

T1 = AQUI / 'registro-t1'
NEG = RAIZ / 'fabrica/datos/t1b-negativos'
ESPERADO = {T1 / 'manifiesto.jsonl': '0101e83596a8f8c2', T1 / 'atribuciones-t1-36clases.jsonl': '01bbcef09e77c661',
            NEG / 'manifiesto-t1b-negativos.jsonl': 'ebcd76845131b41d', NEG / 'atribuciones-t1b-negativos.jsonl': '532e22493fe75896'}
SALIDA = AQUI / 'registro-t1b'
# K3 con huellas (2026-12-05): 11 negativos coinciden por dHash con material sellado (0 exactos). Se excluyen sus ids
# del carril; nunca se publica qué elemento sellado coincidió ni a qué distancia.
EXCLUIR = AQUI / 'registro-t1b' / 'exclusiones-k3.json'
ATRIB = 'atribuciones-t1b.jsonl'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]


def main() -> None:
    for p, pref in ESPERADO.items():
        if not sha(p).startswith(pref):
            sys.exit(f'{p.name}: no es la entrada certificada')
    excluir = set(json.loads(EXCLUIR.read_text(encoding='utf-8'))['ids']) if EXCLUIR.exists() else set()
    negativos = [f for f in jsonl(NEG / 'manifiesto-t1b-negativos.jsonl') if f['id'] not in excluir]
    filas = jsonl(T1 / 'manifiesto.jsonl') + negativos
    ids = Counter(f['id'] for f in filas)
    if max(ids.values()) > 1:
        sys.exit('ids repetidos entre T1 y los negativos')
    for f in filas:
        if f['conjunto'] == 'openimages-v7':
            f['atribucion'] = ATRIB
    imagenes = {f['imagen'] for f in filas if f['conjunto'] == 'openimages-v7'}
    atrib = [a for a in jsonl(T1 / 'atribuciones-t1-36clases.jsonl') + jsonl(NEG / 'atribuciones-t1b-negativos.jsonl')
             if a['imagen'] in imagenes]
    if len({a['imagen'] for a in atrib}) != len(atrib) or {a['imagen'] for a in atrib} != imagenes:
        sys.exit('las atribuciones no cubren exactamente las imágenes del registro')
    SALIDA.mkdir(exist_ok=True)
    man = SALIDA / 'manifiesto.jsonl'
    man.write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas), encoding='utf-8')
    informe = auditar_f1.auditar(filas, con_huellas=True)
    informe['manifiesto_sha256'] = sha(man)
    if not informe['ok'] or informe['exclusiones']['excluir']:
        sys.exit('K3 con huellas no está en verde: ' + json.dumps(informe['errores'], ensure_ascii=False))
    (SALIDA / 'auditoria.json').write_text(json.dumps(informe, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    (SALIDA / ATRIB).write_text(''.join(json.dumps(a, ensure_ascii=False) + '\n' for a in atrib), encoding='utf-8')
    print(json.dumps({'filas': len(filas), 'por_conjunto': dict(Counter(f['conjunto'] for f in filas)),
                      'por_rol': informe['por_rol'], 'imagenes_openimages': len(imagenes),
                      'digests': {n: sha(SALIDA / n) for n in ('manifiesto.jsonl', 'auditoria.json', ATRIB)}},
                     ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
