"""Registro certificado de T1 (F2-T1): manifiesto combinado, informe K3 con huellas y atribuciones.

Entradas certificadas e integradas:

- Open Images: `fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl` (antigravity `b4756bd`, SHA-256
  8cdb2eaf…, 13 716 filas, K3 en verde y K2 vectorial 0).
- CORe50: `fabrica/datos/core50/manifiesto-f1-d2-entrenamiento-v2.jsonl` (F1-D2 certificado, ad9486b7…, 718 filas
  de ajuste).
- Atribuciones: `fabrica/datos/openimages-v7/atribuciones-t1-36clases.jsonl`, filtradas a las imágenes del registro.

Salida en `fabrica/evaluacion/registro-t1/`: `manifiesto.jsonl`, `auditoria.json` y `atribuciones-t1-36clases.jsonl`.
El formato es el que consume `fabrica/entrenamiento/laboratorio/paquetes.py` (`axiom-codex-registro-f2-v1`). Hace
falta tener las huellas privadas del evaluador (K5); el informe publicado solo contiene recuentos.

    python3 -I fabrica/evaluacion/registro_t1.py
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

OI = RAIZ / 'fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl'
CORE50 = RAIZ / 'fabrica/datos/core50/manifiesto-f1-d2-entrenamiento-v2.jsonl'
ATRIB = RAIZ / 'fabrica/datos/openimages-v7/atribuciones-t1-36clases.jsonl'
ESPERADO = {OI: '8cdb2eaf644c1065', CORE50: 'ad9486b711c956b0'}
SALIDA = AQUI / 'registro-t1'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()]


def main() -> None:
    for p, pref in ESPERADO.items():
        if not sha(p).startswith(pref):
            sys.exit(f'{p.name}: no es el manifiesto certificado')
    filas = jsonl(OI) + jsonl(CORE50)
    SALIDA.mkdir(exist_ok=True)
    man = SALIDA / 'manifiesto.jsonl'
    man.write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas), encoding='utf-8')
    informe = auditar_f1.auditar(filas, con_huellas=True)
    informe['manifiesto_sha256'] = sha(man)
    if not informe['ok'] or informe['exclusiones']['excluir']:
        sys.exit('K3 con huellas no está en verde: ' + json.dumps(informe['errores'], ensure_ascii=False))
    (SALIDA / 'auditoria.json').write_text(json.dumps(informe, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    imagenes = {f['imagen'] for f in filas if f['conjunto'] == 'openimages-v7'}
    nombres = {f['atribucion'] for f in filas if f['conjunto'] == 'openimages-v7'}
    if nombres != {ATRIB.name}:
        sys.exit(f'atribuciones referenciadas inesperadas: {nombres}')
    atrib = [a for a in jsonl(ATRIB) if a['imagen'] in imagenes]
    if {a['imagen'] for a in atrib} != imagenes or len(atrib) != len(imagenes):
        sys.exit('las atribuciones no cubren exactamente las imágenes del registro')
    (SALIDA / ATRIB.name).write_text(''.join(json.dumps(a, ensure_ascii=False) + '\n' for a in atrib), encoding='utf-8')
    resumen = {'filas': len(filas), 'por_conjunto': dict(Counter(f['conjunto'] for f in filas)),
               'por_rol': informe['por_rol'], 'imagenes_openimages': len(imagenes),
               'digests': {n: sha(SALIDA / n) for n in ('manifiesto.jsonl', 'auditoria.json', ATRIB.name)}}
    print(json.dumps(resumen, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
