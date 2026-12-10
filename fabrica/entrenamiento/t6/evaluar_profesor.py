"""T6 · Fiabilidad del profesor en los controles ocultos (etiquetas verificadas por personas).

Uso: python3 -I fabrica/entrenamiento/t6/evaluar_profesor.py <nombre.jsonl> [...]
Informa de la sensibilidad (positivos verificados marcados como presentes), especificidad (negativos verificados no
marcados) y de la tasa de «presentes» entre los candidatos dudosos, por modelo.
"""
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

T6 = Path(__file__).resolve().parents[3] / "local" / "t6"
imgs = json.load(open(T6 / os.environ.get("T6_CONJUNTO", "conjunto.json")))["particiones"]["train"]["imagenes"]
por = defaultdict(lambda: {"tp": 0, "fn": 0, "tn": 0, "fp": 0, "cand": 0, "cand_pres": 0, "imgs": 0, "sin_verificar": 0})
for nombre in sys.argv[1:]:
    for l in (T6 / "profesor" / nombre).read_text().splitlines():
        e = json.loads(l)
        m = por[e["modelo"]]
        m["imgs"] += 1
        info = imgs[e["id"]]
        pres = set(e["presentes"])
        # Controles y candidatos se puntúan contra las etiquetas verificadas vigentes; lo no verificado no cuenta.
        for c in e["controles"] + e["candidatos"]:
            if c in info["pos"]:
                m["tp" if c in pres else "fn"] += 1
            elif c in info["neg"]:
                m["fp" if c in pres else "tn"] += 1
            else:
                m["sin_verificar"] += 1
        m["cand"] += len(e["candidatos"])
        m["cand_pres"] += len(pres & set(e["candidatos"]))
for modelo, m in por.items():
    sens = m["tp"] / max(1, m["tp"] + m["fn"])
    esp = m["tn"] / max(1, m["tn"] + m["fp"])
    prec = m["tp"] / max(1, m["tp"] + m["fp"])
    print(json.dumps({"modelo": modelo, "imagenes": m["imgs"], "sensibilidad": round(sens, 3), "especificidad": round(esp, 3),
                      "precision": round(prec, 3), "verificados": m["tp"] + m["fn"] + m["tn"] + m["fp"], "sin_verificar": m["sin_verificar"], "candidatos": m["cand"], "candidatos_presentes": m["cand_pres"]}, ensure_ascii=False))
