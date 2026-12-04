"""Vectoriza imágenes con un extractor del registro, siguiendo EXACTAMENTE la interfaz de su ficha.

El evaluador no confía en vectores ajenos: los recalcula a partir del artefacto, cuyo SHA-256 debe coincidir con
la ficha. Escribe dos paquetes (contrato vectores.schema.json): la imagen original y su espejo horizontal, que es
el aumento con el que enseña la app.

Uso: python3 -I fabrica/evaluacion/vectorizar.py <id@version> <artefacto.onnx> <dir_imagenes> <salida_dir> [--limite N]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'comun'))
import axiom3  # noqa: E402

INTERPOLACION = {'bicubica': 3, 'bilineal': 2}  # códigos de PIL.Image.Resampling


def ficha(clave: str) -> dict:
    """Ficha del registro para 'id@version'."""
    ident, version = clave.split('@')
    for ruta in sorted((axiom3.COORD / 'registro' / 'modelos').glob('*.json')):
        d = json.loads(ruta.read_text(encoding='utf-8'))
        if d['id'] == ident and d['version'] == version:
            return d
    raise KeyError(f'«{clave}» no está en coordinacion/registro/modelos/.')


def comprobar_artefacto(f: dict, ruta: Path) -> None:
    sha = axiom3.sha256_archivo(ruta)
    if not any(a['sha256'] == sha for a in f['artefactos']):
        raise ValueError(f'{ruta}: su SHA-256 ({sha[:12]}…) no coincide con ningún artefacto de la ficha {f["id"]}@{f["version"]}.')


def preprocesador(f: dict, interpolacion: str):
    from PIL import Image
    pre = f['interfaz']['entrada'].get('preprocesado', {})
    forma = f['interfaz']['entrada']['forma']
    tamano = int(pre.get('tamano', forma[-1]))
    media = np.array(pre['media'], np.float32)
    desv = np.array(pre['desviacion'], np.float32)
    escala = 1 / 255 if pre.get('escala', '1/255') == '1/255' else 1.0

    def cargar(ruta: Path):
        im = Image.open(ruta).convert('RGB').resize((tamano, tamano), INTERPOLACION[interpolacion])
        a = np.asarray(im, dtype=np.float32) * escala
        return [((v - media) / desv).transpose(2, 0, 1) for v in (a, a[:, ::-1, :])]
    return cargar


def extraer(f: dict, salidas: list[np.ndarray]) -> np.ndarray:
    modo = f['interfaz']['salida'].get('extraccion', 'cls')
    if modo == 'cls':
        return salidas[0][:, 0]
    if modo == 'pooler':
        return salidas[1]
    if modo == 'media_parches':
        return salidas[0][:, 1:].mean(1)
    if modo == 'salida_directa':
        return salidas[0]
    raise ValueError(f'Extracción desconocida: {modo}')


def vectorizar(clave: str, artefacto: Path, imagenes: Path, salida: Path, interpolacion: str = 'bicubica',
               limite: int | None = None, hilos: int = 4, lote: int = 16, individual: bool = False,
               conjunto: str = 'core50', id_sin_extension: bool = False) -> dict:
    """Con individual=True cada vista se infiere sola (lote 1), como el reconocimiento en vivo de la app
    (src/perception/live.ts). El extractor q8 cuantiza dinámicamente por tensor: el vector depende de las
    imágenes con las que comparte lote, de la versión de ORT y de la CPU (auditoría A0, 2026-12-03)."""
    import onnxruntime as ort
    f = ficha(clave)
    comprobar_artefacto(f, artefacto)
    nombres = json.loads((imagenes / 'manifest.json').read_text())
    rel = ['/'.join(n.split('/')[-3:]) for n in nombres][:limite]
    opciones = ort.SessionOptions()
    opciones.intra_op_num_threads = hilos
    sesion = ort.InferenceSession(str(artefacto), opciones, providers=['CPUExecutionProvider'])
    entrada = f['interfaz']['entrada']['nombre']
    cargar = preprocesador(f, interpolacion)
    original, espejo, t0 = [], [], time.time()
    for i in range(0, len(rel), lote):
        par = [cargar(imagenes / r) for r in rel[i:i + lote]]
        x = np.stack([v for p in par for v in p]).astype(np.float32)
        if individual:
            y = np.concatenate([extraer(f, sesion.run(None, {entrada: x[j:j + 1]})) for j in range(len(x))])
        else:
            y = extraer(f, sesion.run(None, {entrada: x}))
        y = y.reshape(len(par), 2, -1)
        original.append(y[:, 0]); espejo.append(y[:, 1])
    ms = (time.time() - t0) / max(1, len(rel)) / 2 * 1000
    salida.mkdir(parents=True, exist_ok=True)
    espacio = f['interfaz']['espacio']
    comun = dict(espacio=espacio, modelo=clave, normalizada_l2=False, conjuntos=[conjunto])
    ids = [r.rsplit('.', 1)[0] for r in rel] if id_sin_extension else rel
    cab = axiom3.escribir_vectores(salida / 'original', np.concatenate(original), ids, aumento='ninguno', **comun)
    axiom3.escribir_vectores(salida / 'espejo', np.concatenate(espejo), ids, aumento='espejo', **comun)
    return {'filas': cab['filas'], 'dimension': cab['dimension'], 'ms_por_imagen': round(ms, 1), 'espacio': espacio}


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('modelo'); p.add_argument('artefacto', type=Path); p.add_argument('imagenes', type=Path); p.add_argument('salida', type=Path)
    p.add_argument('--limite', type=int); p.add_argument('--interpolacion', default='bicubica', choices=list(INTERPOLACION))
    p.add_argument('--conjunto', default='core50'); p.add_argument('--id-sin-extension', action='store_true', help='S2: ids «s2-00000»')
    p.add_argument('--individual', action='store_true', help='una inferencia por vista (lote 1), como el reconocimiento en vivo')
    a = p.parse_args()
    print(json.dumps(vectorizar(a.modelo, a.artefacto, a.imagenes, a.salida, a.interpolacion, a.limite,
                                individual=a.individual, conjunto=a.conjunto, id_sin_extension=a.id_sin_extension), ensure_ascii=False))
