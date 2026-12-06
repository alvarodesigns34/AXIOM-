"""Regenera los recortes del lote T2-X (fabrica/entrenamiento/local/t2x/lote) con la receta oficial y verifica SHA-256.

Usa las mismas funciones que `reconstruir_recortes.py`: el original se verifica contra su SHA-256 y cada PNG se
reproduce bit a bit. Los fotogramas de CORe50 se copian de la caché verificada `t2x/core50`. Sin originales en
disco. Sirve también como reproducción independiente del lote antes de certificarlo.

    python regenerar_t2x.py [--lote ...] [--salida fabrica/entrenamiento/local/recortes-t2x]
"""
import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path

import paquetes  # noqa: F401  (configura sys.path: plantilla y evaluación)
from receta import LOCAL, escribir_json, exigir_ruta
from reconstruir_recortes import openimages
from red_segura import Cliente
from regenerar import ruta_recorte


def filas_lote(lote):
    filas = []
    for ruta in sorted(lote.glob("manifiesto-*.jsonl.gz")):
        with gzip.open(ruta, "rt", encoding="utf-8") as f:
            filas += [json.loads(l) for l in f if l.strip()]
    return filas


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lote", default=str(LOCAL / "t2x" / "lote"))
    p.add_argument("--salida", default=str(LOCAL / "recortes-t2x"))
    a = p.parse_args()
    lote, salida = exigir_ruta(a.lote, LOCAL), exigir_ruta(a.salida, LOCAL)
    filas = filas_lote(lote)
    salida.mkdir(parents=True, exist_ok=True)
    core = [f for f in filas if f["conjunto"] == "core50"]
    for f in core:
        origen = LOCAL / "t2x" / "core50" / f["id"]
        datos = origen.read_bytes()
        if hashlib.sha256(datos).hexdigest() != f["sha256"]:
            raise ValueError(f"CORe50 alterado: {f['id']}")
        destino = ruta_recorte(salida, f)
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(origen, destino)
    cliente = Cliente({"open-images-dataset.s3.amazonaws.com"}, 30 * 10**9, 32 * 1024**2)
    r = openimages(salida, [f for f in filas if f["conjunto"] == "openimages-v7"], cliente)
    escribir_json(salida / "regeneracion-t2x.json", {"filas": len(filas), "core50": len(core), "openimages": r,
                                                     "bytes_red": cliente.total})
    print(json.dumps(r), flush=True)


if __name__ == "__main__":
    principal()
