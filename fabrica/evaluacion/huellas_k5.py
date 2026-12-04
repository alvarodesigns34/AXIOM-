"""F1-K5: huellas dHash privadas de S1, S2 y S3, y su compromiso publicable.

Solo en el entorno del evaluador. Las huellas se guardan en `local/huellas/<conjunto>.json` (fuera de git).
Lo único que se publica es el compromiso: SHA-256 de las huellas ordenadas y su número
(`huellas.compromiso`).

- **S1 (CORe50, 4400 fotogramas de `fabrica/comun/core50/fotogramas.jsonl`).** Se leen del zip oficial por
  rangos. El host solo sirve HTTP: su certificado HTTPS no corresponde al nombre, y la verificación TLS no se
  desactiva. Por eso el esquema `http` se admite **solo** para este host y **solo** porque cada fotograma se
  compara con su SHA-256 fijado en el repositorio; uno distinto detiene la ejecución. Los PNG no se guardan.
  Cada fotograma se pide con un rango exacto y en paralelo: con ≈ 0,4 s por petición, la lectura por bloques no
  terminaba. Se guardan por separado los **sellados** (sesiones 3, 7, 10 y 11), los únicos que excluyen datos de
  los carriles, y los **permitidos**, que solo sirven para medir cuántos fotogramas legítimos tocaría el dHash.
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


def leer_entrada(cliente: 'red.Cliente', url: str, info: zipfile.ZipInfo, tam: int) -> bytes:
    """Una entrada de un zip remoto con un rango exacto (cabecera local + datos), sin caché de bloques."""
    import struct
    import zlib
    a = info.header_offset
    margen = 30 + len(info.orig_filename.encode()) + 256
    b = cliente.obtener(url, (a, min(a + margen + info.compress_size, tam) - 1))   # sin pasar del final
    if b[:4] != b'PK\x03\x04':
        raise ValueError(f'{info.filename}: cabecera local inválida')
    n, m = struct.unpack('<HH', b[26:30])
    ini = 30 + n + m
    if ini + info.compress_size > len(b):
        b += cliente.obtener(url, (a + len(b), a + ini + info.compress_size - 1))
    comp = b[ini:ini + info.compress_size]
    if info.compress_type == zipfile.ZIP_STORED:
        datos = comp
    elif info.compress_type == zipfile.ZIP_DEFLATED:
        datos = zlib.decompressobj(-15).decompress(comp)
    else:
        raise ValueError(f'{info.filename}: compresión {info.compress_type} no admitida')
    if zlib.crc32(datos) != info.CRC or len(datos) != info.file_size:
        raise ValueError(f'{info.filename}: CRC-32 o tamaño distintos')
    return datos


def s1(max_bytes: int = 200 * 1024 * 1024, hilos: int = 8) -> dict[str, dict[str, int]]:
    """Devuelve {'sellado': {...}, 'permitido': {...}}. Solo lo sellado (sesiones 3, 7, 10 y 11) excluye datos de los
    carriles; lo permitido se guarda para medir cuántos fotogramas legítimos caerían por error con el dHash."""
    from concurrent.futures import ThreadPoolExecutor
    from PIL import Image
    filas = [json.loads(l) for l in (RAIZ / 'fabrica/comun/core50/fotogramas.jsonl').read_text().splitlines() if l]
    hosts, tope = red.limites_fase('F1')
    if 'bias.csr.unibo.it' not in hosts:
        raise red.RedNoAutorizada('bias.csr.unibo.it no está en los hosts de F1')
    cliente = red.Cliente({'bias.csr.unibo.it'}, max_total=max_bytes, max_respuesta=2 * 1024 * 1024, tope_fase=tope,
                          esquemas=('http',))
    # Directorio central con bloques de 1 MB (≈ 18 peticiones); cada fotograma, con un rango exacto.
    remoto = red.ArchivoRemoto(cliente, URL_CORE50, bloque=1024 * 1024)
    zf = zipfile.ZipFile(remoto)
    infos = {i.filename.split('core50_128x128/', 1)[-1]: i for i in zf.infolist()}

    def uno(f):
        datos = leer_entrada(cliente, URL_CORE50, infos[f['id']], remoto.tam)
        if hashlib.sha256(datos).hexdigest() != f['sha256']:
            raise ValueError(f'{f["id"]}: SHA-256 distinto del fijado')
        return f, huellas.dhash(Image.open(io.BytesIO(datos)))

    out = {'sellado': {}, 'permitido': {}}
    with ThreadPoolExecutor(hilos) as ex:
        for f, h in ex.map(uno, filas):
            out['sellado' if f['sellado'] else 'permitido'][f'core50:{f["id"]}'] = h
    print(json.dumps({'bytes_red': cliente.total}), file=sys.stderr)
    return out


def cruce_s1(sellado: dict[str, int], permitido: dict[str, int]) -> dict:
    """Recuentos agregados: fotogramas permitidos a Hamming ≤ 6 de alguno sellado (todos y del mismo objeto)."""
    obj = lambda k: k.split('/')[1]
    sel = list(sellado.items())
    mascara = huellas.cercanos_dhash(list(permitido.values()), [h for _, h in sel])
    mismo = 0
    for (k, h), x in zip(permitido.items(), mascara):
        if x and huellas.cercanos_dhash([h], [hs for ks, hs in sel if obj(ks) == obj(k)])[0]:
            mismo += 1
    return {'permitidos': len(permitido), 'sellados': len(sellado), 'permitidos_cerca_de_sellado': int(mascara.sum()),
            'de_ellos_mismo_objeto': mismo, 'hamming_max': huellas.HAMMING_MAX}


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

# Únicas huellas que excluyen datos de los carriles. Las de S1 permitido (s1-permitido.json) nunca entran aquí.
SELLADAS = ('s1-sellado', 's2', 's3')


def huellas_selladas(directorio: Path = LOCAL / 'huellas') -> list[int]:
    out = []
    for n in SELLADAS:
        out += [int(h, 16) for h in json.loads((directorio / f'{n}.json').read_text()).values()]
    return out


def excluir(manifiesto: list[dict], directorio: Path = LOCAL / 'huellas') -> dict:
    """F1-K2, capas exacta y dHash: respuesta publicable para un carril (solo sus ids y recuentos por capa).
    La capa exacta compara SHA-256 con los sellados registrados (sellado.fugas); la de vectores se añade con
    `huellas.exclusiones` cuando el carril entrega sus vectores (F1-D3)."""
    return huellas.exclusiones(manifiesto, huellas_selladas(directorio))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('conjunto', choices=['s1', 's2', 's3', 'excluir'])
    p.add_argument('--manifiesto', type=Path, help='excluir: manifiesto JSONL del carril (id, conjunto, dhash, sha256)')
    a = p.parse_args()
    if a.conjunto == 'excluir':
        filas = [json.loads(l) for l in a.manifiesto.read_text().splitlines() if l.strip()]
        print(json.dumps(excluir(filas), ensure_ascii=False, indent=1))
        raise SystemExit(0)
    if a.conjunto == 's1':
        r = s1()
        print(json.dumps({'s1_sellado': huellas.guardar_privadas(r['sellado'], LOCAL / 'huellas' / 's1-sellado.json'),
                          's1_permitido': huellas.guardar_privadas(r['permitido'], LOCAL / 'huellas' / 's1-permitido.json'),
                          'cruce': cruce_s1(r['sellado'], r['permitido'])}))
    else:
        h = {'s2': s2, 's3': s3}[a.conjunto]()
        print(json.dumps({a.conjunto: huellas.guardar_privadas(h, LOCAL / 'huellas' / f'{a.conjunto}.json')}))
