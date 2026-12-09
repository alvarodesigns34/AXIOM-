"""Cuenta positivos verificados por humanos (Confidence=1) por clase en train y validation de Open Images V7."""
import collections, csv, json, sys
from pathlib import Path
RAIZ = Path(__file__).resolve().parents[3]
META = RAIZ / "local" / "t6" / "meta"
def contar(nombre):
    pos = collections.Counter()
    with open(META / nombre, newline="") as f:
        r = csv.reader(f); next(r)
        for fila in r:
            if fila[3] == "1": pos[fila[2]] += 1
    return pos
tr = contar("oidv7-train-annotations-human-imagelabels.csv")
va = contar("oidv7-val-annotations-human-imagelabels.csv")
json.dump({"train": tr, "validation": va}, open(RAIZ / "local" / "t6" / "recuentos_clases.json", "w"))
print(len(tr), len(va))
