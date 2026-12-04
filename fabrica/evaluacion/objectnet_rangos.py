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
        --por-clase 15 --semilla 2026 --salida local/s3/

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


def extraer(zf: zipfile.ZipFile, seleccion: dict[str, list[str]], salida: Path, pwd: bytes) -> list[dict]:
    if 'local' not in salida.resolve().parts:
        raise ValueError('S3 solo se escribe bajo un directorio local/ (fuera de git)')
    salida.mkdir(parents=True, exist_ok=True)
    filas = []
    for clase, nombres in sorted(seleccion.items()):
        for n in nombres:
            info = zf.getinfo(n)
            if info.file_size > MAX_IMAGEN:
                raise red.RedNoAutorizada(f'{n}: {info.file_size} bytes supera el tope por imagen')
            datos = zf.read(n, pwd=pwd)        # zipfile comprueba el CRC-32 tras descifrar
            sha = hashlib.sha256(datos).hexdigest()
            destino = salida / 'imagenes' / f'{sha[:16]}{Path(n).suffix.lower()}'
            destino.parent.mkdir(parents=True, exist_ok=True)
            tmp = destino.with_suffix(destino.suffix + '.tmp')
            tmp.write_bytes(datos); tmp.replace(destino)
            filas.append({'conjunto': 'objectnet', 'id': n, 'sha256': sha, 'clase': clase,
                          'ruta': str(destino.relative_to(salida)), 'bytes': len(datos)})
    return filas


def abrir(url: str, max_total: int, fase: str = 'F1', cliente: red.Cliente | None = None) -> zipfile.ZipFile:
    c = cliente or red.Cliente.de_fase(fase, max_total=max_total, max_respuesta=4 * 1024 * 1024)
    return zipfile.ZipFile(red.ArchivoRemoto(c, url, bloque=1024 * 1024))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('orden', choices=['listar', 'extraer']); p.add_argument('--url', required=True)
    p.add_argument('--pwd', required=True); p.add_argument('--max-gb', type=float, default=2.0)
    p.add_argument('--correspondencia', type=Path); p.add_argument('--por-clase', type=int, default=15)
    p.add_argument('--semilla', type=int, default=2026); p.add_argument('--salida', type=Path)
    a = p.parse_args()
    zf = abrir(a.url, int(a.max_gb * 1024 ** 3))
    if a.orden == 'listar':
        print(json.dumps(listar(zf), ensure_ascii=False, indent=1))
    else:
        if not (a.correspondencia and a.salida):
            p.error('extraer necesita --correspondencia y --salida')
        corr = json.loads(a.correspondencia.read_text(encoding='utf-8'))['carpetas']
        sel = seleccionar([i.filename for i in zf.infolist()], corr, a.por_clase, a.semilla)
        filas = extraer(zf, sel, a.salida, a.pwd.encode())
        (a.salida / 'manifiesto.jsonl').write_text(''.join(json.dumps(f, ensure_ascii=False) + '\n' for f in filas))
        print(json.dumps({'imagenes': len(filas), 'clases': len(sel), 'bytes': sum(f['bytes'] for f in filas)}))
