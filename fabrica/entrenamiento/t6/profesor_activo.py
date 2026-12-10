"""T6 · Profesor activo: Mistral verifica los conceptos dudosos de la cabeza de vocabulario abierto.

Aprendizaje activo con control de calidad:
1. Sobre imágenes de *train* (nunca de validación) se buscan conceptos SIN etiqueta verificada en los que la cabeza
   actual duda (logit cerca de su umbral). Son los ejemplos que más informan: posibles etiquetas que faltan en Open
   Images (Open Images es disperso) o negativos difíciles.
2. Mistral recibe cada imagen con su lista de candidatos y devuelve cuáles se ven claramente.
3. En cada imagen se intercalan CONTROLES ocultos: conceptos con etiqueta verificada por personas (positivos y
   negativos). La exactitud del profesor en los controles mide su fiabilidad real; sin ella, sus respuestas no se usan.
4. Salida: local/t6/profesor/<nombre>.jsonl con, por imagen, candidatos, presentes y resultado de los controles.

Uso: python3 -I fabrica/entrenamiento/t6/profesor_activo.py <nombre> <n_imagenes> [modelo] [semilla] [seleccion]
Variables: POR_LOTE (imágenes por consulta, 8), LADO (píxeles del lado mayor, 448).
Con [seleccion] se reutiliza local/t6/profesor/seleccion-<seleccion>.json: varios profesores sobre las mismas imágenes.
El servidor impone los topes de gasto (fábrica, propietario y global). Cada consulta queda en caché local.
"""
from __future__ import annotations

import base64
import glob
import io
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profesor import consultar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[3]
T6 = RAIZ / "local" / "t6"
SALIDA = T6 / "profesor"
POR_LOTE = int(os.environ.get("POR_LOTE", "8"))
CANDIDATOS = 6
CONTROLES = 2
BANDA = 2.0  # |logit - umbral| < BANDA: duda
LADO = int(os.environ.get("LADO", "448"))


def nombres_es():
    vocab = {c["id"]: c for c in json.load(open(T6 / "vocabulario.json"))["conceptos"]}
    corr = json.load(open(Path(__file__).with_name("correcciones_es.json")))
    return {i: corr.get(i, c["es"]) for i, c in vocab.items()}


def jpeg(ruta: Path) -> str:
    im = Image.open(ruta).convert("RGB")
    im.thumbnail((LADO, LADO))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=82)  # PIL solo escribe APP0 (JFIF): el servidor rechaza APP1-APP15
    return "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()


def seleccionar(n: int, semilla: int):
    cab = np.load(T6 / "cabeza_vocab.npz", allow_pickle=True)
    ids_c = [str(x) for x in cab["ids"]]
    W, b, u = cab["W"], cab["b"], cab["umbrales"]
    imgs = json.load(open(T6 / os.environ.get("T6_CONJUNTO", "conjunto.json")))["particiones"]["train"]["imagenes"]
    xs, ids = [], []
    for f in sorted(glob.glob(str(T6 / os.environ.get("T6_VECTORES", "vectores") / "train-imagen-*.npz"))):
        d = np.load(f, allow_pickle=True)
        xs.append(d["siglip"].astype(np.float32))
        ids += [str(i) for i in d["ids"]]
    x = np.concatenate(xs)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    lg = x @ W.T + b
    rng = random.Random(semilla)
    ya_vistas = set()
    for f in SALIDA.glob("seleccion-*.json"):
        ya_vistas |= {e["id"] for e in json.load(open(f))}
    filas = []
    for r, iid in enumerate(ids):
        if iid in ya_vistas:
            continue
        info = imgs.get(iid)
        if not info:
            continue
        conocidas = set(info["pos"]) | set(info["neg"])
        dist = np.abs(lg[r] - u)
        orden = [j for j in np.argsort(dist) if ids_c[j] not in conocidas and dist[j] < BANDA][:CANDIDATOS]
        if len(orden) < 3:
            continue
        pos = [l for l in info["pos"] if l in set(ids_c)]
        neg = [l for l in info["neg"] if l in set(ids_c)]
        if not pos or not neg:
            continue
        # Prioridad: más candidatos dudosos y más cerca del umbral.
        filas.append((float(np.sum(BANDA - dist[orden])), iid, [ids_c[j] for j in orden], pos, neg))
    filas.sort(key=lambda t: -t[0])
    filas = filas[: n * 4]
    rng.shuffle(filas)  # diversidad entre las más informativas
    elegidas = []
    # Controles negativos solo entre conceptos lejanos de todos los positivos: los negativos «verificados» de Open Images
    # fallan en conceptos jerárquicos (p. ej. «vehículo terrestre» negativo en una foto con un coche).
    t = np.load(T6 / "textos.npz", allow_pickle=True)
    emb = t["emb"].astype(np.float32)
    emb /= np.linalg.norm(emb, axis=1, keepdims=True)
    fila_txt = {str(i): k for k, i in enumerate(t["ids"])}
    for _, iid, cand, pos, neg in filas:
        if len(elegidas) >= n:
            break
        P = emb[[fila_txt[p] for p in pos]]
        # El negativo verificado más lejano (en el espacio de texto de SigLIP 2) de todos los positivos de la imagen.
        lejanos = sorted((float((P @ emb[fila_txt[q]]).max()), q) for q in neg if q not in cand)
        if not lejanos:
            continue
        controles = [rng.choice(pos), lejanos[0][1]]
        elegidas.append({"id": iid, "candidatos": cand, "controles": controles})
    return elegidas


def main():
    nombre, n = sys.argv[1], int(sys.argv[2])
    modelo = sys.argv[3] if len(sys.argv) > 3 else "mistral-small-2603"
    semilla = int(sys.argv[4]) if len(sys.argv) > 4 else 7
    es = nombres_es()
    SALIDA.mkdir(parents=True, exist_ok=True)
    sel = sys.argv[5] if len(sys.argv) > 5 else nombre
    fsel = SALIDA / f"seleccion-{sel}.json"
    if fsel.exists():
        elegidas = json.load(open(fsel))[:n]
    else:
        elegidas = seleccionar(n, semilla)
        json.dump(elegidas, open(fsel, "w"))
    destino = SALIDA / f"{nombre}.jsonl"
    coste = 0
    t0 = time.time()
    for k in range(0, len(elegidas), POR_LOTE):
        lote = elegidas[k:k + POR_LOTE]
        tarea, imagenes, mapas = [], [], []
        for i, e in enumerate(lote):
            todos = e["candidatos"] + e["controles"]
            random.Random(e["id"]).shuffle(todos)
            nombres, mapa = [], {}
            for c in todos:
                nom = es[c]
                if nom in mapa:  # nombres duplicados en español: se distingue con el id
                    nom = f"{nom} ({c})"
                mapa[nom] = c
                nombres.append(nom)
            tarea.append({"indice": i, "candidatos": nombres})
            imagenes.append(jpeg(T6 / "img" / "train" / f"{e['id']}.jpg"))
            mapas.append(mapa)
        instr = ("Para cada imagen, pon en «presentes» SOLO los candidatos de SU lista que se ven con claridad en la foto "
                 "(aunque sean pequeños o estén al fondo). No pongas los que no se ven o de los que dudas. "
                 "Usa los nombres exactamente como aparecen en la lista.")
        r = consultar("etiquetar", {"instrucciones": instr, "imagenes": tarea}, imagenes, modelo=modelo)
        coste += int(r.get("cost") or 0)
        salida = {x.get("indice"): x for x in (r.get("answer") or r.get("result") or {}).get("imagenes", [])}
        with destino.open("a", encoding="utf-8") as f:
            for i, e in enumerate(lote):
                x = salida.get(i)
                if x is None:
                    continue
                presentes = {mapas[i][p] for p in x.get("presentes", []) if p in mapas[i]}
                f.write(json.dumps({"id": e["id"], "modelo": modelo, "candidatos": e["candidatos"], "controles": e["controles"],
                                    "presentes": sorted(presentes), "confianza": x.get("confianza"), "nota": x.get("nota", "")},
                                   ensure_ascii=False) + "\n")
        print(f"lote {k // POR_LOTE + 1}/{-(-len(elegidas) // POR_LOTE)} · coste acumulado {coste} µUSD · gastado fábrica {r.get('spent')} · {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main()
