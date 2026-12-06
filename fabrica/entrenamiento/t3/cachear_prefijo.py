"""Precalcula en fp16 la salida del bloque intermedio congelado de DINOv2-S para T2-X.

Guarda únicamente las particiones permitidas durante la búsqueda libre:
  - entrenamiento (vista original + vistas aumentadas: espejo, aumento1)
  - calibracion (solo original)
  - piloto_maestros / búsqueda (solo original)

NUNCA lee ni cachea la partición `desarrollo` (desarrollo final).
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import torch

from datos_t3 import (
    LOCAL,
    cargar_lote_t2x,
    cargar_tensor_recorte,
    escribir_json,
)
from modelo_t3 import PrefijoDINOv2S, cargar_dinov2s_oficial


def cachear_vista(
    prefijo: PrefijoDINOv2S,
    base_recortes: Path,
    filas: list[dict],
    ruta_salida: Path,
    *,
    modo: str,
    lote: int = 32,
    hilos_io: int = 4,
    verificar_sha: bool = True,
    semilla: int = 17,
    t_inicio_global: float | None = None,
    max_segundos: int = 0,
) -> tuple[dict, bool]:
    """Calcula y guarda en memmap fp16 [N, 257, 384] con reanudación segura por bloques."""
    ruta_npy = ruta_salida.with_suffix(".npy")
    ruta_meta = ruta_salida.with_suffix(".meta.json")
    n = len(filas)
    ids = [f["id"] for f in filas]

    hechos = 0
    if ruta_npy.is_file() and ruta_meta.is_file():
        meta = json.loads(ruta_meta.read_text(encoding="utf-8"))
        if meta.get("n") == n and meta.get("modo") == modo and meta.get("ids_hash") == hash_lista(ids):
            hechos = int(meta.get("completados", 0))
            if hechos >= n:
                print(f"[cache] {ruta_npy.name} ya completo ({n} filas), reutilizado.", flush=True)
                return meta, True

    ruta_npy.parent.mkdir(parents=True, exist_ok=True)
    if hechos == 0:
        mm = np.lib.format.open_memmap(ruta_npy, mode="w+", dtype=np.float16, shape=(n, 257, 384))
    else:
        mm = np.lib.format.open_memmap(ruta_npy, mode="r+", dtype=np.float16, shape=(n, 257, 384))
        print(f"[cache] Reanudando {ruta_npy.name} desde {hechos}/{n}...", flush=True)

    t0 = time.monotonic()
    t_glob = t0 if t_inicio_global is None else t_inicio_global
    hechos_inicio = hechos

    def cargar_uno(fila):
        return cargar_tensor_recorte(
            base_recortes,
            fila,
            modo=modo,
            verificar_sha=verificar_sha,
            semilla_aumento=semilla,
        )

    pausado = False
    with ThreadPoolExecutor(max_workers=hilos_io) as pool, torch.no_grad():
        for inicio in range(hechos, n, lote):
            fin = min(n, inicio + lote)
            sub = filas[inicio:fin]
            tensores = list(pool.map(cargar_uno, sub))
            x = torch.from_numpy(np.stack(tensores, axis=0))
            h = prefijo(x).numpy().astype(np.float16, copy=False)
            mm[inicio:fin] = h
            hechos = fin
            limite_alcanzado = max_segundos > 0 and (time.monotonic() - t_glob) >= max_segundos
            if (fin % (lote * 8) == 0) or fin == n or limite_alcanzado:
                mm.flush()
                dt = time.monotonic() - t0
                nuevas = max(1, hechos - hechos_inicio)
                meta = {
                    "n": n,
                    "completados": hechos,
                    "modo": modo,
                    "ids_hash": hash_lista(ids),
                    "forma": [n, 257, 384],
                    "dtype": "float16",
                    "s_reloj_bloque": round(dt, 1),
                }
                escribir_json(ruta_meta, meta)
                ms = (dt / nuevas) * 1000.0
                print(
                    f"[cache] {ruta_npy.name}: {fin}/{n} ({100*fin/n:.1f}%) · {ms:.1f} ms/img · {dt/60:.1f} min",
                    flush=True,
                )
                if limite_alcanzado and hechos < n:
                    pausado = True
                    break

    del mm
    return json.loads(ruta_meta.read_text(encoding="utf-8")), (not pausado and hechos >= n)


def hash_lista(ids: list[str]) -> str:
    import hashlib

    h = hashlib.sha256()
    for item in ids:
        h.update(item.encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--n-congelados", type=int, default=8, help="Número de bloques iniciales congelados (p. ej. 8 o 9)")
    p.add_argument("--vistas-entrenamiento", default="original,espejo", help="Vistas a cachear para entrenamiento")
    p.add_argument("--recortes", default=str(LOCAL / "recortes-t2x"))
    p.add_argument("--destino", default="")
    p.add_argument("--lote", type=int, default=32)
    p.add_argument("--hilos", type=int, default=2)
    p.add_argument("--max-segundos", type=int, default=480, help="Límite de tiempo por bloque (0 = sin límite)")
    p.add_argument("--sin-verificar-sha", action="store_true")
    p.add_argument("--semilla", type=int, default=17)
    a = p.parse_args()

    t_glob = time.monotonic()
    torch.set_num_threads(a.hilos)
    destino = Path(a.destino) if a.destino else (LOCAL / f"t3-cache-b{a.n_congelados}")
    destino.mkdir(parents=True, exist_ok=True)

    filas, vocabulario, excluir = cargar_lote_t2x(permitir_desarrollo_final=False)
    por_part = {
        "entrenamiento": [f for f in filas if f["particion"] == "entrenamiento"],
        "calibracion": [f for f in filas if f["particion"] == "calibracion"],
        "piloto_maestros": [f for f in filas if f["particion"] == "piloto_maestros"],
    }
    print(
        f"Lote T2-X (sin desarrollo_final): train={len(por_part['entrenamiento'])}, "
        f"cal={len(por_part['calibracion'])}, busqueda={len(por_part['piloto_maestros'])}, "
        f"excluidas_k3={len(excluir)}, vocab={len(vocabulario)}",
        flush=True,
    )

    backbone, posiciones = cargar_dinov2s_oficial(con_pesos=True, usar_sdpa=True)
    prefijo = PrefijoDINOv2S(backbone, posiciones, a.n_congelados).eval()

    base_recortes = Path(a.recortes)
    resumen = {
        "n_congelados": a.n_congelados,
        "vocabulario": vocabulario,
        "excluidas_k3": len(excluir),
        "vistas": {},
        "completo": True,
    }

    tareas = [("calibracion", "original"), ("piloto_maestros", "original")]
    for vista in [v.strip() for v in a.vistas_entrenamiento.split(",") if v.strip()]:
        tareas.append(("entrenamiento", vista))

    for part, modo in tareas:
        meta, ok = cachear_vista(
            prefijo,
            base_recortes,
            por_part[part],
            destino / f"{part}_{modo}",
            modo=modo,
            lote=a.lote,
            verificar_sha=not a.sin_verificar_sha,
            semilla=a.semilla,
            t_inicio_global=t_glob,
            max_segundos=a.max_segundos,
        )
        resumen["vistas"][f"{part}_{modo}"] = meta
        if not ok:
            resumen["completo"] = False
            escribir_json(destino / "indice.json", resumen)
            print(json.dumps({"completo": False, "en_curso": f"{part}_{modo}", "completados": meta["completados"], "n": meta["n"]}), flush=True)
            return

    escribir_json(destino / "indice.json", resumen)
    print(json.dumps({"completo": True, "destino": str(destino)}), flush=True)


if __name__ == "__main__":
    principal()
