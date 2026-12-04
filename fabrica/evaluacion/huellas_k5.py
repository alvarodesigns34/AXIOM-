"""F1-K5: huellas dHash privadas de S1, S2 y S3, y su compromiso publicable.

Solo en el entorno del evaluador. Las huellas se guardan en `local/huellas/<conjunto>.json` (fuera de git).
Lo único que se publica es el compromiso: SHA-256 de las huellas ordenadas y su número
(`huellas.compromiso`).

- **S1 (CORe50, 4400 fotogramas de `fabrica/comun/core50/fotogramas.jsonl`).** Se leen del zip oficial por
  rangos. El host solo sirve HTTP: su certificado HTTPS no corresponde al nombre, y la verificación TLS no se
  desactiva. Por eso el esquema `http` se admite **solo** para este host y **solo** porque cada fotograma se
  compara con su SHA-256 fijado en el repositorio; uno distinto detiene la ejecución. Los PNG no se guardan.
- **S2.** El dHash de cada original ya está en `local/s2/imagenes.jsonl` (F1-K1).
- **S3.** El dHash de cada imagen de `local/s3/manifiesto.jsonl` (F1-K4), calculado sin el borde rojo de 1 px.

    python3 -I huellas_k5.py s1|s2|s3
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
sys.path.insert(0, str(AQUI))
import huellas  # noqa: E402
import red_segura as red  # noqa: E402

URL_CORE50 = 'http://bias.csr.unibo.it/maltoni/download/core50/core50_128x128.zip'
LOCAL = AQUI / 'local'


def s1(max_bytes: int = 400 * 1024 * 1024) -> dict[str, int]:
    from PIL import Image
    filas = [json.loads(l) for l in (RAIZ / 'fabrica/comun/core50/fotogramas.jsonl').read_text().splitlines() if l]
    hosts, tope = red.limites_fase('F1')
    if 'bias.csr.unibo.it' not in hosts:
        raise red.RedNoAutorizada('bias.csr.unibo.it no está en los hosts de F1')
    cliente = red.Cliente({'bias.csr.unibo.it'}, max_total=max_bytes, max_respuesta=1024 * 1024, tope_fase=tope,
                          esquemas=('http',))
    zf = zipfile.ZipFile(red.ArchivoRemoto(cliente, URL_CORE50, bloque=32 * 1024))   # bloques pequeños: los fotogramas están dispersos
    infos = {i.filename.split('core50_128x128/', 1)[-1]: i for i in zf.infolist()}
    out = {}
    for f in sorted(filas, key=lambda f: infos[f['id']].header_offset):   # orden del zip: aprovecha la caché
        datos = zf.read(infos[f['id']])
        if hashlib.sha256(datos).hexdigest() != f['sha256']:
            raise ValueError(f'{f["id"]}: SHA-256 distinto del fijado')
        out[f'core50:{f["id"]}'] = huellas.dhash(Image.open(io.BytesIO(datos)))
    print(json.dumps({'bytes_red': cliente.total}), file=sys.stderr)
    return out


def s2() -> dict[str, int]:
    filas = [json.loads(l) for l in (LOCAL / 's2/imagenes.jsonl').read_text().splitlines() if l]
    return {f'openimages:{f["imagen"]}': int(f['dhash'], 16) for f in filas}


def s3() -> dict[str, int]:
    from PIL import Image
    import objectnet_rangos as on
    out = {}
    for l in (LOCAL / 's3/manifiesto.jsonl').read_text().splitlines():
        if l:
            f = json.loads(l)
            with Image.open(LOCAL / 's3' / f['ruta']) as im:
                out[f'objectnet:{f["id"]}'] = huellas.dhash(on.quitar_borde(im))
    return out


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('conjunto', choices=['s1', 's2', 's3'])
    a = p.parse_args()
    h = {'s1': s1, 's2': s2, 's3': s3}[a.conjunto]()
    print(json.dumps({a.conjunto: huellas.guardar_privadas(h, LOCAL / 'huellas' / f'{a.conjunto}.json')}))
