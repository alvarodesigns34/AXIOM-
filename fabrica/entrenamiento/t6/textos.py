"""T6 · Embeddings de texto SigLIP 2 para el vocabulario abierto (conceptos `final` de vocabulario.json).

Conjunto de frases por concepto (inglés, que es el idioma de las etiquetas de Open Images, más el nombre en español,
porque el codificador de texto de SigLIP 2 es multilingüe). Se promedian los vectores normalizados y se renormaliza.
Salida: local/t6/textos.npz con ids, en, es, emb (N×768 float32), logit_scale y logit_bias.
Uso: python3 -I fabrica/entrenamiento/t6/textos.py
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

RAIZ = Path(__file__).resolve().parents[3]
T6 = RAIZ / "local" / "t6"
HF_CACHE = RAIZ / "local" / "hf_cache" / "hub"
REPO = "google/siglip2-base-patch16-224"
REV = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"

PLANTILLAS = {
    "escena": ["a photo of a {}.", "a photo taken in a {}.", "a view of a {}."],
    "material": ["a photo of {}.", "a close-up photo of {} texture.", "something made of {}."],
    "comida": ["a photo of {}, a type of food.", "a photo of {}.", "a close-up photo of {}."],
}
GENERICAS = ["a photo of a {}.", "a photo of the {}.", "a close-up photo of a {}.", "a photo of a small {}."]


def l2(x: np.ndarray) -> np.ndarray:
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def main() -> None:
    torch.set_num_threads(int(os.environ.get("HILOS", "1")))
    conceptos = [c for c in json.loads((T6 / "vocabulario.json").read_text(encoding="utf-8"))["conceptos"] if c["final"]]
    tok = AutoTokenizer.from_pretrained(REPO, revision=REV, cache_dir=str(HF_CACHE))
    modelo = AutoModel.from_pretrained(REPO, revision=REV, cache_dir=str(HF_CACHE)).eval()
    escala, sesgo = float(modelo.logit_scale.exp().item()), float(modelo.logit_bias.item())
    embs = []
    with torch.no_grad():
        for i, c in enumerate(conceptos):
            nombre = c["en"].lower()
            frases = [p.format(nombre) for p in PLANTILLAS.get(c["tipo"], GENERICAS)]
            if c["es"]:
                frases.append(f"una foto de {c['es']}.")
            ent = tok(frases, padding="max_length", max_length=64, truncation=True, return_tensors="pt")
            sal = modelo.get_text_features(**ent)
            sal = getattr(sal, "pooler_output", sal)  # transformers ≥ 5 devuelve un objeto con pooler_output
            v = l2(sal.numpy().astype(np.float32))
            embs.append(l2(v.mean(axis=0)))
            if i % 200 == 0:
                print(f"{i}/{len(conceptos)}", flush=True)
    np.savez(T6 / "textos.npz", ids=np.array([c["id"] for c in conceptos]), en=np.array([c["en"] for c in conceptos]),
             es=np.array([c["es"] for c in conceptos]), emb=np.stack(embs).astype(np.float32),
             logit_scale=np.array(escala), logit_bias=np.array(sesgo))
    print("fin", len(conceptos), escala, sesgo, flush=True)


if __name__ == "__main__":
    main()
