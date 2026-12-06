"""Vectores del lote T2-X: CLS y media de parches de un extractor (ficha del registro), lote 1, un hilo por proceso.

Cada PNG se verifica por SHA-256 antes de entrar al extractor. Es la misma entrada que la regeneración. La salida es
local (`fabrica/entrenamiento/local/t2x-vec/<modelo>/`): `ids.json`, `cls.npy` y `media.npy`, en el orden del
manifiesto.

    python vectorizar_t2x.py dinov2s-q8@1.0.0 public/models/dinov2s-q8.onnx [--procesos 4]
"""
import argparse
import gzip
import hashlib
import json
from io import BytesIO
from multiprocessing import Pool
from pathlib import Path

import numpy as np

import paquetes  # noqa: F401  (sys.path)
from receta import LOCAL, RAIZ
from regenerar import ruta_recorte

_s = _c = None


def _inicio(clave, artefacto):
    global _s, _c
    import onnxruntime as ort
    import vectorizar
    f = vectorizar.ficha(clave)
    vectorizar.comprobar_artefacto(f, Path(artefacto))
    o = ort.SessionOptions(); o.intra_op_num_threads = 1; o.inter_op_num_threads = 1
    _s = ort.InferenceSession(str(artefacto), o, providers=["CPUExecutionProvider"])
    _c = (f["interfaz"]["entrada"]["nombre"], vectorizar.preprocesador(f, "bicubica"))


def _uno(tarea):
    ruta, sha = tarea
    datos = Path(ruta).read_bytes()
    if hashlib.sha256(datos).hexdigest() != sha:
        raise ValueError(f"SHA-256 distinto: {ruta}")
    nombre, cargar = _c
    with BytesIO(datos) as e:
        h = _s.run(None, {nombre: cargar(e)[0][None].astype(np.float32)})[0][0]
    return h[0], h[1:].mean(0)


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("clave"); p.add_argument("artefacto"); p.add_argument("--procesos", type=int, default=4)
    a = p.parse_args()
    filas = []
    for r in sorted((LOCAL / "t2x" / "lote").glob("manifiesto-*.jsonl.gz")):
        with gzip.open(r, "rt", encoding="utf-8") as f:
            filas += [json.loads(l) for l in f if l.strip()]
    base = LOCAL / "recortes-t2x"
    tareas = [(str(ruta_recorte(base, f)), f["sha256"]) for f in filas]
    with Pool(a.procesos, initializer=_inicio, initargs=(a.clave, str(RAIZ / a.artefacto))) as pool:
        r = pool.map(_uno, tareas, chunksize=16)
    out = LOCAL / "t2x-vec" / a.clave.split("@")[0]
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "cls.npy", np.stack([x for x, _ in r]).astype("<f4"))
    np.save(out / "media.npy", np.stack([y for _, y in r]).astype("<f4"))
    (out / "ids.json").write_text(json.dumps([f["id"] for f in filas]))
    print(a.clave, len(filas))


if __name__ == "__main__":
    principal()
