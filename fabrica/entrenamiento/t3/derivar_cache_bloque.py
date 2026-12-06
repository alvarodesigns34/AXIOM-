"""Deriva una caché fp16 de un bloque más profundo (p. ej. b9 o b10) a partir de b8 en minutos.

Evita recalcular bloques congelados intermedios durante el entrenamiento y la evaluación en búsqueda.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np
import torch

from datos_t3 import LOCAL, escribir_json
from modelo_t3 import cargar_dinov2s_oficial


def propagar_archivo(bloques, origen_npy: Path, destino_npy: Path, *, lote: int = 64, max_segundos: int = 0, t_glob: float = 0.0) -> bool:
    src = np.load(origen_npy, mmap_mode="r")
    n = len(src)
    meta_ruta = destino_npy.with_suffix(".meta.json")
    hechos = 0
    if destino_npy.is_file() and meta_ruta.is_file():
        meta = json.loads(meta_ruta.read_text(encoding="utf-8"))
        if meta.get("n") == n:
            hechos = int(meta.get("completados", 0))
            if hechos >= n:
                print(f"[derivar] {destino_npy.name} ya completo ({n} filas).", flush=True)
                return True
    destino_npy.parent.mkdir(parents=True, exist_ok=True)
    mm = np.lib.format.open_memmap(destino_npy, mode="w+" if hechos == 0 else "r+", dtype=np.float16, shape=src.shape)
    t0 = time.monotonic()
    hechos_ini = hechos
    with torch.no_grad():
        for inicio in range(hechos, n, lote):
            fin = min(n, inicio + lote)
            x = torch.from_numpy(np.asarray(src[inicio:fin], dtype=np.float32))
            for b in bloques:
                x = b(x)
            mm[inicio:fin] = x.numpy().astype(np.float16, copy=False)
            hechos = fin
            limite = max_segundos > 0 and (time.monotonic() - t_glob) >= max_segundos
            if fin % (lote * 16) == 0 or fin == n or limite:
                mm.flush()
                dt = time.monotonic() - t0
                ms = dt / max(1, hechos - hechos_ini) * 1000.0
                escribir_json(meta_ruta, {"n": n, "completados": hechos, "ms_img": round(ms, 2)})
                print(f"[derivar] {destino_npy.name}: {fin}/{n} ({100*fin/n:.1f}%) · {ms:.1f} ms/img", flush=True)
                if limite and hechos < n:
                    del mm
                    return False
    del mm
    return True


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--desde", type=int, default=8)
    p.add_argument("--hasta", type=int, required=True)
    p.add_argument("--archivos", default="calibracion_original.npy,piloto_maestros_original.npy,entrenamiento_original.npy")
    p.add_argument("--lote", type=int, default=64)
    p.add_argument("--hilos", type=int, default=2)
    p.add_argument("--max-segundos", type=int, default=480)
    a = p.parse_args()

    t_glob = time.monotonic()
    torch.set_num_threads(a.hilos)
    backbone, _ = cargar_dinov2s_oficial(con_pesos=True, usar_sdpa=True)
    bloques = list(backbone.blocks[a.desde:a.hasta])
    dir_ori = LOCAL / f"t3-cache-b{a.desde}"
    dir_des = LOCAL / f"t3-cache-b{a.hasta}"
    for nombre in [s.strip() for s in a.archivos.split(",") if s.strip()]:
        ok = propagar_archivo(
            bloques, dir_ori / nombre, dir_des / nombre, lote=a.lote, max_segundos=a.max_segundos, t_glob=t_glob
        )
        if not ok:
            print(json.dumps({"completo": False, "en_curso": nombre}), flush=True)
            return
    print(json.dumps({"completo": True, "destino": str(dir_des)}), flush=True)


if __name__ == "__main__":
    principal()
