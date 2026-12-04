"""S3 (ObjectNet): submuestra estratificada sin descargar el zip de 184 GB (F1-K4, solo en el entorno del evaluador).

Licencia (coordinacion/registro/datos/antigravity-objectnet.json):

- ObjectNet solo se usa para evaluar. Nunca para ajustar parámetros, umbrales ni calibración.
- No se publica ni se redistribuye ninguna imagen. Todo queda en `fabrica/evaluacion/local/s3/`, fuera de git.
- El borde rojo de 1 px se retira solo en memoria, antes de la inferencia (ver `quitar_borde`).

Cómo se lee: `zipfile` sobre `red_segura.ArchivoRemoto`, que pide rangos HTTP con la lista de hosts de D2, sin
redirecciones y con topes. Así se lee el directorio central (≈ 6,7 MB, 50 595 entradas) y, después, cada entrada
elegida (cabecera local y datos). El cifrado ZipCrypto lo descifra `zipfile` con la contraseña pública de la
página de descarga, que se pasa por parámetro y no se guarda.

Dos pasos, con una decisión del integrador entre ellos:

    python3 -I objectnet_rangos.py listar  --url <zip> --pwd <contraseña>  > local/s3/clases.json
    (el integrador escribe y congela s3/correspondencia.json: carpeta de ObjectNet → clase de la taxonomía)
    python3 -I objectnet_rangos.py extraer --url <zip> --pwd <contraseña> --correspondencia s3/correspondencia.json \\
        --por-clase 5 --semilla 2026 --salida local/s3/
    python3 -I objectnet_rangos.py sin-borde --url - --pwd - --salida local/s3/      # vista para vectorizar.py

La selección es reproducible: por clase de la taxonomía, una permutación con semilla publicada de las entradas
ordenadas por nombre. Se registra el SHA-256 de cada imagen y el de la lista de nombres del zip.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
import red_segura as red  # noqa: E402

EXTENSIONES = ('.png', '.jpg', '.jpeg')
MAX_IMAGEN = 64 * 1024 * 1024   # una imagen de ObjectNet ronda 3,9 MB; 64 MB detecta entradas anómalas


def carpeta(nombre: str) -> str | None:
    """Clase de ObjectNet de una entrada «…/images/<clase>/<archivo>»."""
    partes = nombre.split('/')
    if len(partes) >= 3 and partes[-3] == 'images' and nombre.lower().endswith(EXTENSIONES):
        return partes[-2]
    return None


def listar(zf: zipfile.ZipFile) -> dict:
    nombres = sorted(i.filename for i in zf.infolist() if not i.is_dir())
    clases = defaultdict(int)
    for n in nombres:
        c = carpeta(n)
        if c:
            clases[c] += 1
    return {'entradas': len(nombres), 'sha256_nombres': hashlib.sha256('\n'.join(nombres).encode()).hexdigest(),
            'cifradas': sum(1 for i in zf.infolist() if i.flag_bits & 0x1), 'clases': dict(sorted(clases.items()))}


def seleccionar(nombres: list[str], correspondencia: dict[str, str], por_clase: int, semilla: int) -> dict[str, list[str]]:
    """Clase de la taxonomía → entradas elegidas. Varias carpetas pueden ir a la misma clase."""
    grupos = defaultdict(list)
    for n in sorted(nombres):
        c = carpeta(n)
        if c in correspondencia:
            grupos[correspondencia[c]].append(n)
    out = {}
    for k, clase in enumerate(sorted(grupos)):
        lista = grupos[clase]
        orden = np.random.default_rng([semilla, k]).permutation(len(lista))[:por_clase]
        out[clase] = [lista[i] for i in sorted(orden)]
    return out


def quitar_borde(imagen, px: int = 1):
    """Retira el borde de px píxeles por cada lado (solo en memoria; la imagen guardada conserva el borde)."""
    w, h = imagen.size
    return imagen.crop((px, px, w - px, h - px))


def _fila(n: str, clase: str, datos: bytes, salida: Path) -> dict:
    sha = hashlib.sha256(datos).hexdigest()
    destino = salida / 'imagenes' / f'{sha[:16]}{Path(n).suffix.lower()}'
    destino.parent.mkdir(parents=True, exist_ok=True)
    if not destino.exists():
        tmp = destino.with_suffix(destino.suffix + '.tmp')
        tmp.write_bytes(datos); tmp.replace(destino)
    return {'conjunto': 'objectnet', 'id': n, 'sha256': sha, 'clase': clase,
            'ruta': str(destino.relative_to(salida)), 'bytes': len(datos)}


def _comprobar_salida(salida: Path) -> None:
    if 'local' not in salida.resolve().parts:
        raise ValueError('S3 solo se escribe bajo un directorio local/ (fuera de git)')


def extraer(zf: zipfile.ZipFile, seleccion: dict[str, list[str]], salida: Path, pwd: bytes) -> list[dict]:
    """Reanudable: cada fila se añade a manifiesto.jsonl al terminar su imagen y las ya presentes se saltan."""
    _comprobar_salida(salida)
    salida.mkdir(parents=True, exist_ok=True)
    man = salida / 'manifiesto.jsonl'
    filas = [json.loads(l) for l in man.read_text().splitlines() if l] if man.exists() else []
    hechos = {f['id'] for f in filas}
    for clase, nombres in sorted(seleccion.items()):
        for n in nombres:
            if n in hechos:
                continue
            info = zf.getinfo(n)
            if info.file_size > MAX_IMAGEN:
                raise red.RedNoAutorizada(f'{n}: {info.file_size} bytes supera el tope por imagen')
            datos = zf.read(n, pwd=pwd)        # zipfile comprueba el CRC-32 tras descifrar
            fila = _fila(n, clase, datos, salida)
            with man.open('a') as f:
                f.write(json.dumps(fila, ensure_ascii=False) + '\n')
            filas.append(fila); hechos.add(n)
    return filas


def reconstruir(zf: zipfile.ZipFile, seleccion: dict[str, list[str]], salida: Path) -> list[dict]:
    """Rehace manifiesto.jsonl a partir de las imágenes ya descargadas, sin red: empareja el CRC-32 y el tamaño de
    cada archivo local con los de las entradas seleccionadas (directorio central). Un emparejamiento ambiguo detiene."""
    import zlib
    _comprobar_salida(salida)
    locales = {}
    for p in sorted((salida / 'imagenes').glob('*')):
        if p.suffix == '.tmp':
            continue
        d = p.read_bytes()
        locales.setdefault((zlib.crc32(d), len(d)), []).append((p, d))
    filas = []
    for clase, nombres in sorted(seleccion.items()):
        for n in nombres:
            i = zf.getinfo(n)
            cand = locales.get((i.CRC, i.file_size), [])
            if len(cand) > 1:
                raise ValueError(f'{n}: emparejamiento ambiguo')
            if cand:
                filas.append(_fila(n, clase, cand[0][1], salida))
    (salida / 'manifiesto.jsonl').write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas))
    return filas


def vista_sin_borde(salida: Path) -> list[str]:
    """Para vectorizar.py: cada imagen del manifiesto sin el borde rojo de 1 px, en `sin-borde/<id>.png` (sin perfil
    ICC), y su manifest.json. El id es el nombre del archivo original sin extensión (16 cifras del SHA-256)."""
    from PIL import Image
    _comprobar_salida(salida)
    filas = [json.loads(l) for l in (salida / 'manifiesto.jsonl').read_text().splitlines() if l]
    d = salida / 'sin-borde'
    d.mkdir(parents=True, exist_ok=True)
    nombres = []
    for f in filas:
        nombre = Path(f['ruta']).stem + '.png'
        if not (d / nombre).exists():
            with Image.open(salida / f['ruta']) as im:
                tmp = d / (nombre + '.tmp')
                quitar_borde(im.convert('RGB')).save(tmp, 'PNG', icc_profile=None)
                tmp.replace(d / nombre)
        nombres.append(nombre)
    (d / 'manifest.json').write_text(json.dumps(nombres))
    return nombres


def abrir(url: str, max_total: int, fase: str = 'F1', cliente: red.Cliente | None = None,
          bloque: int = 256 * 1024) -> zipfile.ZipFile:
    # Bloques de 256 KB: con 1 MB, los bloques parciales de cada imagen desperdiciaban ≈ 1 MB por imagen.
    c = cliente or red.Cliente.de_fase(fase, max_total=max_total, max_respuesta=4 * 1024 * 1024)
    return zipfile.ZipFile(red.ArchivoRemoto(c, url, bloque=bloque))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('orden', choices=['listar', 'extraer', 'reconstruir', 'sin-borde']); p.add_argument('--url', required=True)
    p.add_argument('--pwd', required=True); p.add_argument('--max-gb', type=float, default=2.0)
    p.add_argument('--correspondencia', type=Path); p.add_argument('--por-clase', type=int, default=15)
    p.add_argument('--semilla', type=int, default=2026); p.add_argument('--salida', type=Path)
    a = p.parse_args()
    if a.orden == 'sin-borde':
        print(json.dumps({'imagenes': len(vista_sin_borde(a.salida))}))
        raise SystemExit(0)
    zf = abrir(a.url, int(a.max_gb * 1024 ** 3))
    if a.orden == 'listar':
        print(json.dumps(listar(zf), ensure_ascii=False, indent=1))
    else:
        if not (a.correspondencia and a.salida):
            p.error('extraer y reconstruir necesitan --correspondencia y --salida')
        corr = json.loads(a.correspondencia.read_text(encoding='utf-8'))['carpetas']
        sel = seleccionar([i.filename for i in zf.infolist()], corr, a.por_clase, a.semilla)
        if a.orden == 'reconstruir':
            filas = reconstruir(zf, sel, a.salida)
        else:
            filas = extraer(zf, sel, a.salida, a.pwd.encode())
        print(json.dumps({'imagenes': len(filas), 'seleccionadas': sum(map(len, sel.values())), 'clases': len(sel),
                          'bytes_imagenes': sum(f['bytes'] for f in filas), 'bytes_red_ejecucion': zf.fp.c.total}))
