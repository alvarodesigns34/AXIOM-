"""F1-K1: imágenes de S2 solo en el entorno del evaluador, recortes y huellas privadas.

Entrada: `s2/recortes-v1.1.jsonl` (en git) y el CSV oficial de imágenes de Open Images V7 test (metadatos, local).
Salida, toda en `fabrica/evaluacion/local/s2/` y fuera de git:

- `recortes/s2-<línea>.png` y su `manifest.json`, para `vectorizar.py --individual`;
- `imagenes.jsonl` (privado): SHA-256 del original, coincidencia con `OriginalMD5`, `Rotation`, orientación EXIF,
  licencia, tamaño y dHash; es también el registro de reanudación;
- `huellas.json` (privado): dHash de cada original, reconstruido de `imagenes.jsonl`, para F1-K2 y K5. Solo se publica su compromiso (`huellas.compromiso`).

Reglas:

- Red: `red_segura.Cliente` con los hosts de D2 del evaluador, sin redirecciones, 32 MB por imagen y tope total.
- Licencia: cada imagen debe tener una URL de CC BY 2.0 en el CSV. Si no, no se descarga y se cuenta.
- Original: no se conserva (minimización); solo sus recortes, en el entorno del evaluador.
- `OriginalMD5` y `OriginalSize` describen el archivo original de Flickr. La copia del bucket puede estar
  reescalada. Regla fijada antes de ver ningún dato (2026-12-04): el MD5 solo se comprueba cuando el tamaño
  descargado es igual a `OriginalSize`. En otro caso se registra `md5_aplicable: false`. Un MD5 aplicable que no
  coincide aborta la imagen.
- Rotación: se registra `Rotation` y la orientación EXIF, sin girar nada. Qué hacer con los recortes de imágenes
  rotadas se decide y se registra antes de evaluar ningún candidato en S2, nunca a la vista de un resultado.
- Escrituras: los recortes de una imagen van a un directorio temporal y se mueven al final; un fallo no deja
  recortes huérfanos.
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import io
import json
import shutil
import sys
from collections import Counter, defaultdict
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import huellas  # noqa: E402
import red_segura as red  # noqa: E402

URL = 'https://open-images-dataset.s3.amazonaws.com/test/{}.jpg'
LICENCIA_CC_BY = ('creativecommons.org/licenses/by/2.0',)
MAX_IMAGEN = 32 * 1024 * 1024
ORIENTACION_EXIF = 0x0112


def recortes(ruta: Path) -> list[dict]:
    return [json.loads(l) for l in ruta.read_text(encoding='utf-8').splitlines() if l.strip()]


def metadatos(csv_ruta: Path, ids: set[str]) -> dict[str, dict]:
    out = {}
    with csv_ruta.open(newline='', encoding='utf-8') as f:
        for fila in csv.DictReader(f):
            if fila['ImageID'] in ids:
                out[fila['ImageID']] = fila
                if len(out) == len(ids):
                    break   # el CSV no está ordenado por ImageID: se para al tener todas, no antes
    return out


def caja_px(caja: list[float], w: int, h: int) -> tuple[int, int, int, int]:
    """Caja relativa (x0, x1, y0, y1) → píxeles (izq, arr, der, abajo), con al menos 1 px."""
    x0, x1, y0, y1 = caja
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError(f'caja inválida {caja}')
    izq, der = int(x0 * w), max(int(x0 * w) + 1, round(x1 * w))
    arr, aba = int(y0 * h), max(int(y0 * h) + 1, round(y1 * h))
    return izq, arr, min(der, w), min(aba, h)


def md5_b64(datos: bytes) -> str:
    return base64.b64encode(hashlib.md5(datos).digest()).decode()


def procesar_imagen(datos: bytes, meta: dict, lineas: list[tuple[int, dict]], destino: Path) -> dict:
    from PIL import Image
    img = Image.open(io.BytesIO(datos))
    img.load()
    exif = img.getexif().get(ORIENTACION_EXIF)
    rgb = img.convert('RGB')
    w, h = rgb.size
    tmp = destino / f'.tmp-{meta["ImageID"]}'
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True)
    try:
        for n, r in lineas:
            # Sin perfil ICC: PIL no lo aplica al decodificar (los píxeles no cambian) y algunos superan el límite
            # de lectura de PIL (MAX_TEXT_CHUNK), lo que impediría vectorizar el recorte.
            rgb.crop(caja_px(r['caja'], w, h)).save(tmp / f's2-{n:05d}.png', icc_profile=None)
        for p in sorted(tmp.iterdir()):
            p.replace(destino / p.name)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    md5 = meta.get('OriginalMD5') or None
    # OriginalMD5 y OriginalSize describen el archivo de Flickr. Solo si el descargado tiene ese mismo tamaño es el
    # mismo archivo y el MD5 es comprobable; si no (copia reescalada), no aplica y se registra.
    aplicable = bool(md5) and str(len(datos)) == (meta.get('OriginalSize') or '')
    info = {'imagen': meta['ImageID'], 'sha256_original': hashlib.sha256(datos).hexdigest(), 'bytes': len(datos),
            'original_size_csv': meta.get('OriginalSize') or None, 'md5_aplicable': aplicable,
            'md5_coincide': (md5_b64(datos) == md5) if aplicable else None,
            'rotation_csv': meta.get('Rotation', ''), 'orientacion_exif': exif, 'tamano': [w, h],
            'licencia': meta.get('License', ''), 'recortes': len(lineas), 'dhash': huellas.a_hex(huellas.dhash(rgb))}
    return info


def preparar(ruta_recortes: Path, csv_ruta: Path, salida: Path, cliente: red.Cliente, limite: int | None = None) -> dict:
    if 'local' not in salida.resolve().parts:
        raise ValueError('S2 solo se escribe bajo un directorio local/ (fuera de git)')
    filas = recortes(ruta_recortes)
    por_imagen: dict[str, list[tuple[int, dict]]] = defaultdict(list)
    for n, r in enumerate(filas):
        por_imagen[r['imagen']].append((n, r))
    ids = sorted(por_imagen)[:limite]
    meta = metadatos(csv_ruta, set(ids))
    dir_rec = salida / 'recortes'; dir_rec.mkdir(parents=True, exist_ok=True)
    privado = salida / 'imagenes.jsonl'
    hechas = {json.loads(l)['imagen'] for l in privado.read_text().splitlines()} if privado.exists() else set()
    cuenta = Counter()
    with privado.open('a', encoding='utf-8') as f:
        for i in ids:
            if i in hechas:
                cuenta['ya_preparada'] += 1; continue
            m = meta.get(i)
            if m is None:
                cuenta['sin_metadatos'] += 1; continue
            if not any(l in m.get('License', '') for l in LICENCIA_CC_BY):
                cuenta['licencia_no_cc_by'] += 1; continue
            datos = cliente.obtener(URL.format(i))
            if m.get('OriginalMD5') and str(len(datos)) == (m.get('OriginalSize') or '') and md5_b64(datos) != m['OriginalMD5']:
                cuenta['md5_no_coincide'] += 1; continue
            info = procesar_imagen(datos, m, por_imagen[i], dir_rec)
            f.write(json.dumps(info, ensure_ascii=False) + '\n'); f.flush()
            cuenta['preparada'] += 1
            cuenta['md5_comprobado' if info['md5_aplicable'] else 'md5_no_aplicable'] += 1
            cuenta[f'rotation_{info["rotation_csv"] or "vacia"}'] += 1
    # Las huellas se reconstruyen del registro privado: una ejecución interrumpida no deja imágenes sin huella.
    todas = {d['imagen']: int(d['dhash'], 16) for d in map(json.loads, privado.read_text().splitlines())}
    comp = huellas.guardar_privadas(todas, salida / 'huellas.json')
    nombres = sorted(p.name for p in dir_rec.glob('s2-*.png'))
    (dir_rec / 'manifest.json').write_text(json.dumps(nombres))
    return {'imagenes': len(ids), 'recortes': len(nombres), 'bytes_descargados': cliente.total,
            'recuento': dict(sorted(cuenta.items())), 'compromiso_huellas': comp}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--csv', type=Path, required=True, help='CSV oficial de imágenes de Open Images V7 test')
    p.add_argument('--recortes', type=Path, default=AQUI / 's2' / 'recortes-v1.1.jsonl')
    p.add_argument('--salida', type=Path, default=AQUI / 'local' / 's2')
    p.add_argument('--max-gb', type=float, default=1.0); p.add_argument('--limite', type=int)
    a = p.parse_args()
    c = red.Cliente.de_fase('F1', max_total=int(a.max_gb * 1024 ** 3), max_respuesta=MAX_IMAGEN)
    print(json.dumps(preparar(a.recortes, a.csv, a.salida, c, a.limite), ensure_ascii=False, indent=1))
