"""Cuenta positivos verificados por humanos por clase en train y validation de Open Images V7.

La confianza se lee como número (`datos.positiva`): «1» y «1.0» son positivas. Antes del 2026-12-10 solo contaba «1».
"""
import collections, csv, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from datos import positiva  # noqa: E402
RAIZ = Path(__file__).resolve().parents[3]
META = RAIZ / "local" / "t6" / "meta"
def contar(nombre):
    pos = collections.Counter()
    with open(META / nombre, newline="") as f:
        r = csv.reader(f); next(r)
        for fila in r:
            if positiva(fila[3]): pos[fila[2]] += 1
    return pos
tr = contar("oidv7-train-annotations-human-imagelabels.csv")
va = contar("oidv7-val-annotations-human-imagelabels.csv")
json.dump({"train": tr, "validation": va}, open(RAIZ / "local" / "t6" / "recuentos_clases.json", "w"))
print(len(tr), len(va))
