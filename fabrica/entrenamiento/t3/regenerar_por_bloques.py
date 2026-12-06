"""Regeneración reanudable por bloques de tiempo de los recortes Open Images del lote T2-X.

Reutiliza exactamente `reconstruir_imagen`, `guardar`, `reintentar`, `S3` y `Cliente` de
`fabrica/entrenamiento/laboratorio/reconstruir_recortes.py` (verificación SHA-256 bit a bit de cada
original y cada PNG). Permite acotar cada invocación con `--max-segundos` para evitar cortes por
límite de tiempo del entorno. Al finalizar todas las filas, debe ejecutarse `regenerar_t2x.py`
para la verificación global final y la generación de `regeneracion-t2x.json`.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path

from datos_t3 import ENTRENAMIENTO, LOCAL

sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
import paquetes  # noqa: E402,F401
from reconstruir_recortes import guardar, reconstruir_imagen, reintentar  # noqa: E402
from red_segura import Cliente  # noqa: E402
from regenerar import ruta_recorte  # noqa: E402
from regenerar_t2x import filas_lote  # noqa: E402
from reproducir_f1 import S3, subconjunto  # noqa: E402


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lote", default=str(LOCAL / "t2x" / "lote"))
    p.add_argument("--salida", default=str(LOCAL / "recortes-t2x"))
    p.add_argument("--max-segundos", type=int, default=480)
    p.add_argument("--hilos", type=int, default=16)
    p.add_argument("--excluir-particion", default="", help="Partición opcional a posponer (p. ej. desarrollo)")
    a = p.parse_args()

    t0 = time.monotonic()
    lote = Path(a.lote)
    salida = Path(a.salida)
    salida.mkdir(parents=True, exist_ok=True)
    filas = [
        f
        for f in filas_lote(lote)
        if f["conjunto"] == "openimages-v7" and f["particion"] != a.excluir_particion
    ]

    por_imagen = defaultdict(list)
    existentes = 0
    for f in filas:
        destino = ruta_recorte(salida, f)
        if destino.is_file() and destino.stat().st_size > 0:
            existentes += 1
        else:
            por_imagen[f["imagen"]].append((f, destino))

    total_pend = len(por_imagen)
    print(
        f"[regenerar_bloques] Existentes={existentes}/{len(filas)}, imagenes_pendientes={total_pend}",
        flush=True,
    )
    if total_pend == 0:
        print(json.dumps({"completo": True, "existentes": existentes, "pendientes_imagenes": 0}), flush=True)
        return

    cliente = Cliente({"open-images-dataset.s3.amazonaws.com"}, 30 * 10**9, 32 * 1024**2)

    def obtener(tarea):
        imagen, filas_img = tarea
        subset = subconjunto(filas_img[0][0])
        if subset not in {"train", "validation"}:
            raise ValueError("Solo se admite train o validation de Open Images")
        datos = reintentar(lambda: cliente.obtener(f"{S3}/{subset}/{imagen}.jpg"))
        for destino, png, f in reconstruir_imagen(datos, imagen, filas_img):
            guardar(destino, png, f)
        return len(filas_img)

    hechas_img = 0
    nuevos_recortes = 0
    errores = 0
    tareas = iter(por_imagen.items())
    cola = deque()
    with ThreadPoolExecutor(max_workers=a.hilos) as pool:
        for t in islice(tareas, a.hilos * 2):
            cola.append((t[0], pool.submit(obtener, t)))
        while cola:
            img_id, fut = cola.popleft()
            try:
                nuevos_recortes += fut.result()
                hechas_img += 1
            except Exception as e:
                errores += 1
                print(f"[aviso] Error en imagen {img_id}: {type(e).__name__}: {e}", flush=True)
            if hechas_img > 0 and hechas_img % 1000 == 0:
                dt = time.monotonic() - t0
                print(
                    f"[regenerar_bloques] {hechas_img}/{total_pend} imgs ({nuevos_recortes} recortes) "
                    f"en {dt:.0f}s ({hechas_img/max(1,dt):.1f} img/s), errores={errores}",
                    flush=True,
                )
            if time.monotonic() - t0 < a.max_segundos:
                sig = next(tareas, None)
                if sig is not None:
                    cola.append((sig[0], pool.submit(obtener, sig)))

    pendientes_rest = total_pend - hechas_img
    res = {
        "completo": pendientes_rest == 0 and errores == 0,
        "hechas_imagenes": hechas_img,
        "nuevos_recortes": nuevos_recortes,
        "pendientes_imagenes": pendientes_rest,
        "errores": errores,
        "bytes_red": cliente.total,
        "segundos": round(time.monotonic() - t0, 1),
    }
    print(json.dumps(res), flush=True)


if __name__ == "__main__":
    principal()
