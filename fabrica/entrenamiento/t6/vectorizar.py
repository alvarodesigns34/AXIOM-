"""T6 · Vectoriza el conjunto de Open Images (train + validation, nunca test) con los dos motores de la app.

Para cada imagen calcula:
  - SigLIP 2 B/16 q4 (`siglip2-b16-q4-pooler-v1`, 768 D, pooler_output), el motor «precisión» de la app.
  - DINOv2-S T3 q8 (`t3-dinov2s-q8-media-v1`, 384 D, media de los parches 1..256), el motor «rápido».
Y lo mismo para recortes cuadrados de cajas (como el visor de la app, que clasifica un recorte cuadrado):
  como mucho CAJAS_POR_IMAGEN cajas por imagen, área ≥ AREA_MIN, sin cajas «grupo» ni «representación».

Resultados por fragmentos reanudables en local/t6/vectores/<particion>-<tipo>-NNN.npz.
Uso: python3 -I fabrica/entrenamiento/t6/vectorizar.py [--hilos 4]
"""
from __future__ import annotations

import argparse
import json
import os
import random
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

RAIZ = Path(__file__).resolve().parents[3]
T6 = RAIZ / "local" / "t6"
# T6_CONJUNTO y T6_VECTORES eligen la versión del conjunto (v1 por defecto; v2 = conjunto_v2.json y vectores_v2).
CONJUNTO = T6 / os.environ.get("T6_CONJUNTO", "conjunto.json")
SALIDA = T6 / os.environ.get("T6_VECTORES", "vectores")
DINO_ONNX = RAIZ / "public" / "models" / "dinov2s-t3-q8.onnx"
SIGLIP_Q4 = T6 / "modelos" / "siglip2-b16-vision-q4.onnx"

MEDIA_IMAGENET = np.array([0.485, 0.456, 0.406], dtype=np.float32)
DESV_IMAGENET = np.array([0.229, 0.224, 0.225], dtype=np.float32)
CAJAS_POR_IMAGEN = 2
AREA_MIN = 0.04
FRAGMENTO = 1500
SEMILLA = 20261209


def a_tensor(im: Image.Image, imagenet: bool) -> np.ndarray:
    arr = np.asarray(im.convert("RGB").resize((224, 224), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
    arr = (arr - MEDIA_IMAGENET) / DESV_IMAGENET if imagenet else (arr - 0.5) / 0.5
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def recorte_cuadrado(im: Image.Image, caja: list) -> Image.Image:
    """Recorte cuadrado centrado en la caja (lado = 1,1 × el mayor de ancho y alto), recortado al borde."""
    w, h = im.size
    _, x0, x1, y0, y1 = caja[:5]
    cx, cy = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h
    lado = min(max((x1 - x0) * w, (y1 - y0) * h) * 1.1, w, h)
    l = min(max(cx - lado / 2, 0), w - lado)
    t = min(max(cy - lado / 2, 0), h - lado)
    return im.crop((int(round(l)), int(round(t)), int(round(l + lado)), int(round(t + lado))))


def tareas(conjunto: dict) -> dict[str, list]:
    rnd = random.Random(SEMILLA)
    salida: dict[str, list] = {}
    for particion, datos in conjunto["particiones"].items():
        imagenes, cajas = [], []
        for iid, info in sorted(datos["imagenes"].items()):
            imagenes.append((iid, None))
            validas = [c for c in info["cajas"] if not c[5] and not c[6] and (c[2] - c[1]) * (c[4] - c[3]) >= AREA_MIN]
            rnd.shuffle(validas)
            vistas: set[str] = set()
            for c in validas:
                if c[0] in vistas:
                    continue
                vistas.add(c[0])
                cajas.append((iid, c))
                if len(vistas) >= CAJAS_POR_IMAGEN:
                    break
        salida[f"{particion}-imagen"] = imagenes
        salida[f"{particion}-caja"] = cajas
    return salida


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--hilos", type=int, default=4)
    ap.add_argument("--solo-siglip", action="store_true", help="no calcula DINOv2 (la cabeza T6 solo usa SigLIP 2)")
    ap.add_argument("--reutilizar", default="", help="carpeta de vectores previa: reutiliza los vectores de imagen completa ya calculados")
    args = ap.parse_args()
    SALIDA.mkdir(parents=True, exist_ok=True)
    conjunto = json.loads(CONJUNTO.read_text(encoding="utf-8"))
    opc = ort.SessionOptions()
    opc.intra_op_num_threads = args.hilos
    opc.inter_op_num_threads = 1
    s_dino = None if args.solo_siglip else ort.InferenceSession(str(DINO_ONNX), opc, providers=["CPUExecutionProvider"])
    cache: dict[tuple[str, str], np.ndarray] = {}
    if args.reutilizar:
        for f in sorted((T6 / args.reutilizar).glob("*-imagen-*.npz")):
            z = np.load(f)
            part = f.name.split("-")[0]
            for i, v in zip(z["ids"], z["siglip"]):
                cache[(part, str(i))] = v
        print(f"reutilizables: {len(cache)} vectores de imagen", flush=True)
    s_sig = ort.InferenceSession(str(SIGLIP_Q4), opc, providers=["CPUExecutionProvider"])
    plan = tareas(conjunto)
    # Orden: primero lo que más valor aporta a la evaluación y al entrenamiento de la cabeza abierta.
    orden = ["validation-imagen", "train-imagen", "validation-caja", "train-caja"]
    for clave in orden:
        if clave not in plan:
            print(f"[{clave}] sin datos todavía en el conjunto; se omite", flush=True)
            continue
        items = plan[clave]
        particion = clave.split("-")[0]
        print(f"[{clave}] {len(items)} elementos", flush=True)
        for f0 in range(0, len(items), FRAGMENTO):
            destino = SALIDA / f"{clave}-{f0 // FRAGMENTO:03d}.npz"
            if destino.exists():
                continue
            lote = items[f0:f0 + FRAGMENTO]
            ids, etiquetas, sig, dino = [], [], [], []
            t0 = time.time()
            reutilizados = 0
            for iid, caja in lote:
                if caja is None and s_dino is None and (particion, iid) in cache:
                    sig.append(cache[(particion, iid)].astype(np.float32))
                    reutilizados += 1
                else:
                    im = Image.open(T6 / "img" / particion / f"{iid}.jpg")
                    if caja is not None:
                        im = recorte_cuadrado(im, caja)
                    sig.append(s_sig.run(None, {"pixel_values": a_tensor(im, False)})[0][0])
                    if s_dino is not None:
                        oculto = s_dino.run(None, {"pixel_values": a_tensor(im, True)})[0][0]
                        dino.append(oculto[1:].mean(axis=0))
                ids.append(iid)
                etiquetas.append(caja[0] if caja is not None else "")
            extra = {"dino": np.stack(dino).astype(np.float16)} if dino else {}
            np.savez(destino, ids=np.array(ids), etiquetas=np.array(etiquetas), siglip=np.stack(sig).astype(np.float16), **extra)
            print(f"  {destino.name}: {len(lote)} en {time.time() - t0:.0f} s ({reutilizados} reutilizados)", flush=True)
    print("fin", flush=True)


if __name__ == "__main__":
    main()
