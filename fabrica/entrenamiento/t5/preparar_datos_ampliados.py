"""Amplía los embeddings certificados de Open Images V7 T2-X (solo particiones permitidas, nunca sellado):
1) Para DINOv2-S T3 (`dinov2s-t3-q8.onnx`): amplía `entrenamiento` de 2.606 -> ~6.000 recortes (hasta 60/clase + 700 negativos)
   reutilizando los 2.606 vectores ya cacheados en `fabrica/entrenamiento/local/t4/entrenamiento.npz`.
2) Para SigLIP 2 B/16 Q4 (`siglip2-b16-vision-q4.onnx`): vectoriza una muestra estratificada de `entrenamiento`
   (10/clase + 160 negativos = ~1.060 recortes) y `desarrollo_final` (los mismos 917 recortes certificados de T4)
   para permitir la comparación 1:1 exacta en los dos bancos reservados (`commons_reservado` + `desarrollo_final`).
"""
from __future__ import annotations

import json
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from io import BytesIO
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

RAIZ = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(RAIZ / "fabrica" / "entrenamiento" / "t4"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))

import entrenar_t4 as t4  # noqa: E402
from red_segura import Cliente  # noqa: E402
from reproducir_f1 import S3, caja_px, subconjunto  # noqa: E402

SALIDA_T5 = RAIZ / "local" / "t5"
SIGLIP_Q4 = RAIZ / "local" / "siglip2" / "siglip2-b16-vision-q4.onnx"

_S_SIG = None
_SIG_IN = None
_SIG_OUT = None


def _iniciar_siglip(modelo_path: str) -> None:
    global _S_SIG, _SIG_IN, _SIG_OUT
    opc = ort.SessionOptions()
    opc.intra_op_num_threads = 1
    opc.inter_op_num_threads = 1
    _S_SIG = ort.InferenceSession(modelo_path, opc, providers=["CPUExecutionProvider"])
    _SIG_IN = _S_SIG.get_inputs()[0].name
    _SIG_OUT = _S_SIG.get_outputs()[0].name


def _prep_siglip(im: Image.Image) -> np.ndarray:
    arr = np.asarray(im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    arr = (arr - 0.5) / 0.5
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def _vec_bloque_siglip(tareas: list[tuple[str, bytes]]) -> list[tuple[str, np.ndarray]]:
    res = []
    for rid, png in tareas:
        with Image.open(BytesIO(png)) as im:
            x = _prep_siglip(im)
        h = _S_SIG.run([_SIG_OUT], {_SIG_IN: x})[0][0]
        res.append((rid, h.astype(np.float32)))
    return res


def vectorizar_con_siglip(nombre: str, filas: list[dict], cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    npz_path = cache_dir / f"{nombre}_siglip.npz"
    meta_path = cache_dir / f"{nombre}_siglip.json"
    hechos: dict[str, np.ndarray] = {}
    if npz_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        arr = np.load(npz_path)["vectores"]
        for rid, vec in zip(meta["ids"], arr):
            hechos[rid] = vec.astype(np.float32)

    pendientes = [f for f in filas if f["id"] not in hechos]
    print(f"[siglip:{nombre}] total={len(filas)} cacheados={len(hechos)} pendientes={len(pendientes)}", flush=True)
    if not pendientes:
        return

    por_img: dict[str, list[dict]] = defaultdict(list)
    for f in pendientes:
        por_img[f["imagen"]].append(f)

    cliente = Cliente({"open-images-dataset.s3.amazonaws.com"}, 15 * 10**9, 32 * 1024**2)

    def descargar_recortes(item: tuple[str, list[dict]]) -> list[tuple[str, bytes]]:
        img_id, rows = item
        subset = subconjunto(rows[0])
        if subset not in {"train", "validation"}:
            raise ValueError(f"Subconjunto no permitido: {subset}")
        datos = t4.reintentar(lambda: cliente.obtener(f"{S3}/{subset}/{img_id}.jpg"))
        t4.comprobar(datos, rows[0]["sha256_original"], img_id)
        out = []
        with Image.open(BytesIO(datos)) as im:
            for r in rows:
                with BytesIO() as buf:
                    im.crop(caja_px(*im.size, r)).convert("RGB").save(buf, format="PNG", icc_profile=None, optimize=False)
                    png = buf.getvalue()
                t4.comprobar(png, r["sha256"], r["id"])
                out.append((r["id"], png))
        return out

    items = list(por_img.items())
    bloques = [items[i : i + 60] for i in range(0, len(items), 60)]
    t0 = time.monotonic()
    nuevos = 0
    with ProcessPoolExecutor(max_workers=2, initializer=_iniciar_siglip, initargs=(str(SIGLIP_Q4),)) as pool:
        for bloque in bloques:
            recortes: list[tuple[str, bytes]] = []
            with ThreadPoolExecutor(max_workers=16) as net_pool:
                for fut in [net_pool.submit(descargar_recortes, it) for it in bloque]:
                    try:
                        recortes.extend(fut.result())
                    except Exception:
                        pass
            if not recortes:
                continue
            mitad = max(1, (len(recortes) + 1) // 2)
            partes = [recortes[i : i + mitad] for i in range(0, len(recortes), mitad)]
            for res_p in pool.map(_vec_bloque_siglip, partes):
                for rid, vec in res_p:
                    hechos[rid] = vec
                    nuevos += 1
            ids_ok = [f["id"] for f in filas if f["id"] in hechos]
            np.savez(npz_path, vectores=np.stack([hechos[i] for i in ids_ok], axis=0))
            meta_path.write_text(json.dumps({"ids": ids_ok}, ensure_ascii=False), encoding="utf-8")
            dt = time.monotonic() - t0
            print(f"[siglip:{nombre}] {len(ids_ok)}/{len(filas)} (+{nuevos} en {dt:.0f}s, {nuevos/max(1,dt):.2f} img/s)", flush=True)


def main() -> None:
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--fase", choices=["dino", "siglip_train", "siglip_dev", "todo"], default="todo")
    args = p.parse_args()

    SALIDA_T5.mkdir(parents=True, exist_ok=True)
    filas_train, voc = t4.cargar_filas_certificadas({"entrenamiento"})

    if args.fase in ("dino", "todo"):
        muestra_dino = t4.muestrear_estratificado(filas_train, voc, max_por_clase=58, max_negativos=700, semilla=42)
        dino_npz = SALIDA_T5 / "entrenamiento_ampliado.npz"
        dino_meta = SALIDA_T5 / "entrenamiento_ampliado.json"
        if not dino_npz.exists() and (t4.LOCAL_T4 / "entrenamiento.npz").exists():
            dino_npz.write_bytes((t4.LOCAL_T4 / "entrenamiento.npz").read_bytes())
            dino_meta.write_bytes((t4.LOCAL_T4 / "entrenamiento.json").read_bytes())
        t4.vectorizar_particion("entrenamiento_ampliado", muestra_dino, SALIDA_T5, procesos_ort=2)

    if args.fase in ("siglip_train", "todo"):
        muestra_sig_train = t4.muestrear_estratificado(filas_train, voc, max_por_clase=6, max_negativos=110, semilla=42)
        vectorizar_con_siglip("entrenamiento", muestra_sig_train, SALIDA_T5)

    if args.fase in ("siglip_dev", "todo"):
        dev_ids = set(json.loads((t4.LOCAL_T4 / "desarrollo_final.json").read_text(encoding="utf-8"))["ids"])
        filas_dev_all, _ = t4.cargar_filas_certificadas({"desarrollo"})
        filas_dev = [f for f in filas_dev_all if f["id"] in dev_ids]
        vectorizar_con_siglip("desarrollo_final", filas_dev, SALIDA_T5)
    print(f"FASE_{args.fase}_OK", flush=True)


if __name__ == "__main__":
    main()
