"""Fase C2 · Conjunto de imágenes de T6 (Open Images V7, particiones train y validation; nunca test).

1. Elige por muestreo reservorio (semilla fija) hasta K imágenes por concepto candidato en train y en validation.
2. Descarta toda imagen con una etiqueta o caja positiva de persona, parte del cuerpo, arma, documento o matrícula
   (privacidad y uso civil), y las imágenes que necesitan rotación.
3. Descarga en paralelo desde open-images-dataset.s3.amazonaws.com, reduce a 512 px de lado mayor y guarda en
   local/t6/img/<particion>/<id>.jpg (fuera de git). Licencia de las imágenes: CC BY 2.0 (según Open Images);
   anotaciones CC BY 4.0. No se redistribuye ninguna imagen.
4. Escribe local/t6/conjunto.json con las etiquetas verificadas (positivas y negativas) y las cajas de cada imagen.

Confianza: Open Images escribe «1», «1.0», «0» o «0.0» según la fuente (la fuente «verification», que aporta el 83 %
de los positivos de train y casi todos los de validation, usa «1.0»). Toda lectura pasa por `positiva()`. Hasta el
2026-12-10 el paso 1 comparaba el texto con «1»: el muestreo solo veía los positivos de «crowdsource-verification»,
lo que sesgaba las imágenes elegidas y la validación (conjunto v1). El conjunto v2 se rehace desde las fuentes.

Uso: python3 -I datos.py [--conceptos vocabulario] [--salida local/t6/conjunto_v2.json]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import ssl
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image

RAIZ = Path(__file__).resolve().parents[3]
META = RAIZ / "local" / "t6" / "meta"
IMG = RAIZ / "local" / "t6" / "img"
SALIDA = RAIZ / "local" / "t6" / "conjunto.json"
SEMILLA = 20261209
K = {"train": 20, "validation": 10}
LADO = 512

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vocabulario import NEGRA, candidatos  # noqa: E402

ARCHIVOS = {
    "train": ("oidv7-train-annotations-human-imagelabels.csv", "oidv6-train-annotations-bbox.csv", "train-images-boxable-with-rotation.csv"),
    "validation": ("oidv7-val-annotations-human-imagelabels.csv", "validation-annotations-bbox.csv", "validation-images-with-rotation.csv"),
}


def positiva(conf: str) -> bool:
    """Confianza de Open Images como número: «1» y «1.0» son positivas; «0» y «0.0», negativas verificadas."""
    return float(conf) >= 0.5


def sensibles() -> set[str]:
    nombres = {r[0]: r[1] for r in csv.reader(open(META / "oidv7-class-descriptions.csv", encoding="utf-8")) if r and r[0] != "LabelName"}
    s = {mid for mid, n in nombres.items() if NEGRA.search(n)}
    # Subárbol oficial de persona en la jerarquía de cajas (incluye Man, Woman, Boy, Girl, Human face...).
    jer = json.load(open(META / "bbox_labels_600_hierarchy.json"))

    def recorrer(nodo, dentro=False):
        dentro = dentro or nodo.get("LabelName") in {"/m/01g317", "/m/0dzct", "/m/04hgtk", "/m/01k6s3"}
        if dentro:
            s.add(nodo["LabelName"])
        for h in nodo.get("Subcategory", []):
            recorrer(h, dentro)
    recorrer(jer)
    return s


def elegir(particion: str, cands: set[str], prohibidas: set[str]) -> tuple[dict, dict]:
    rnd = random.Random(SEMILLA + (0 if particion == "train" else 1))
    vistos: dict[str, int] = {}
    reserva: dict[str, list[str]] = {}
    k = K[particion]
    etiquetas_archivo = META / ARCHIVOS[particion][0]
    # Solo imágenes «con cajas»: el bucket público solo sirve esas (las demás dan 404, medido el 2026-12-10: 11 357 de
    # 20 116 en train), y solo en ellas se aplican el veto de personas por cajas y la comprobación de rotación. Filtrar
    # antes del muestreo por clase evita que las pérdidas de descarga recorten unas clases más que otras.
    with open(META / ARCHIVOS[particion][2], newline="") as f:
        con_cajas = {fila["ImageID"] for fila in csv.DictReader(f)}
    with open(etiquetas_archivo, newline="") as f:
        r = csv.reader(f); next(r)
        for img, _src, lab, conf in r:
            if lab not in cands or not positiva(conf) or img not in con_cajas:
                continue
            n = vistos.get(lab, 0) + 1
            vistos[lab] = n
            lst = reserva.setdefault(lab, [])
            if len(lst) < k:
                lst.append(img)
            else:
                j = rnd.randrange(n)
                if j < k:
                    lst[j] = img
    elegidas = {i for lst in reserva.values() for i in lst}
    print(f"[{particion}] preseleccionadas {len(elegidas)}", flush=True)
    pos: dict[str, set[str]] = {i: set() for i in elegidas}
    neg: dict[str, set[str]] = {i: set() for i in elegidas}
    veto: set[str] = set()
    with open(etiquetas_archivo, newline="") as f:
        r = csv.reader(f); next(r)
        for img, _src, lab, conf in r:
            if img not in pos:
                continue
            # Open Images escribe la confianza como «1» o «1.0» (y «0» o «0.0») según la fuente. Comparar el texto con
            # «1» convertía en negativos todos los positivos «1.0» (corregido el 2026-12-10; ver corregir_etiquetas.py).
            if positiva(conf):
                pos[img].add(lab)
                if lab in prohibidas:
                    veto.add(img)
            else:
                neg[img].add(lab)
    cajas: dict[str, list] = {i: [] for i in elegidas}
    with open(META / ARCHIVOS[particion][1], newline="") as f:
        r = csv.DictReader(f)
        for fila in r:
            img = fila["ImageID"]
            if img not in cajas:
                continue
            lab = fila["LabelName"]
            if lab in prohibidas:
                veto.add(img)
                continue
            cajas[img].append([lab, float(fila["XMin"]), float(fila["XMax"]), float(fila["YMin"]), float(fila["YMax"]),
                               int(fila["IsGroupOf"] or 0), int(fila["IsDepiction"] or 0)])
    rot: dict[str, float] = {}
    with open(META / ARCHIVOS[particion][2], newline="") as f:
        for fila in csv.DictReader(f):
            if fila["ImageID"] in pos and fila.get("Rotation") not in (None, "", "0", "0.0"):
                rot[fila["ImageID"]] = float(fila["Rotation"])
    final = {}
    for img in sorted(elegidas):
        if img in veto or img in rot:
            continue
        final[img] = {"pos": sorted(pos[img]), "neg": sorted(neg[img]), "cajas": cajas[img]}
    print(f"[{particion}] tras privacidad/rotación {len(final)} (vetadas {len(veto)}, rotadas {len(rot)})", flush=True)
    return final, {k2: len(v) for k2, v in reserva.items()}


_ctx = ssl.create_default_context(cafile="/root/.ccr/ca-bundle.crt") if Path("/root/.ccr/ca-bundle.crt").exists() else ssl.create_default_context()
_lock = threading.Lock()


def descargar(particion: str, img: str) -> bool:
    destino = IMG / particion / f"{img}.jpg"
    if destino.exists():
        return True
    url = f"https://open-images-dataset.s3.amazonaws.com/{particion}/{img}.jpg"
    for intento in range(3):
        try:
            with urllib.request.urlopen(url, timeout=40, context=_ctx) as r:
                datos = r.read(25_000_000)
            with Image.open(io.BytesIO(datos)) as im:
                im = im.convert("RGB")
                im.thumbnail((LADO, LADO), Image.Resampling.LANCZOS)
                tmp = destino.with_suffix(".tmp")
                im.save(tmp, "JPEG", quality=90)
                tmp.rename(destino)
            return True
        except Exception:
            time.sleep(2 * (intento + 1))
    return False


def main() -> None:
    global SALIDA
    ap = argparse.ArgumentParser()
    ap.add_argument("--conceptos", choices=["candidatos", "vocabulario"], default="candidatos",
                    help="candidatos: todos los de vocabulario.candidatos(); vocabulario: solo los conceptos finales de local/t6/vocabulario.json")
    ap.add_argument("--salida", default=str(SALIDA))
    args = ap.parse_args()
    SALIDA = Path(args.salida)
    if args.conceptos == "vocabulario":
        cands = {c["id"] for c in json.loads((RAIZ / "local" / "t6" / "vocabulario.json").read_text(encoding="utf-8"))["conceptos"] if c.get("final")}
    else:
        cands = {c["id"] for c in candidatos()}
    prohibidas = sensibles()
    cands -= prohibidas
    print(f"candidatos {len(cands)} · etiquetas prohibidas {len(prohibidas)}", flush=True)
    conjunto = {"semilla": SEMILLA, "k": K, "lado": LADO, "lectura_confianza": "numerica", "conceptos": args.conceptos, "particiones": {}}
    for particion in ("validation", "train"):
        final, cobertura = elegir(particion, cands, prohibidas)
        (IMG / particion).mkdir(parents=True, exist_ok=True)
        ok = 0
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=32) as ex:
            for i, res in enumerate(ex.map(lambda x: descargar(particion, x), list(final))):
                ok += res
                if (i + 1) % 2000 == 0:
                    print(f"[{particion}] {i + 1}/{len(final)} descargadas en {time.time() - t0:.0f}s", flush=True)
        final = {k2: v for k2, v in final.items() if (IMG / particion / f"{k2}.jpg").exists()}
        conjunto["particiones"][particion] = {"imagenes": final, "cobertura": cobertura}
        print(f"[{particion}] listas {len(final)} imágenes ({ok} ok)", flush=True)
        SALIDA.write_text(json.dumps(conjunto), encoding="utf-8")


if __name__ == "__main__":
    main()
