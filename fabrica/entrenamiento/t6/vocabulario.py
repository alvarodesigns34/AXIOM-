"""Fase C1 · Vocabulario abierto de AXIOM (T6).

Candidatos: clases de Open Images V7 con >= 10 positivos verificados por humanos en train. Mistral Small 4 (ruta
fábrica) decide si cada concepto es visual y no personal, lo traduce al español y propone sinónimos y grupo. Se
excluyen además por regla dura (lista negra en inglés) personas, partes del cuerpo, armas, documentos y matrículas,
aunque el profesor diga lo contrario. Salida: local/t6/vocabulario.json (y una copia en fabrica/entrenamiento/t6/).
"""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profesor import consultar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[3]
META = RAIZ / "local" / "t6" / "meta"
SALIDA = RAIZ / "local" / "t6" / "vocabulario.json"
LOTE = 60
MIN_TRAIN = 10

# Exclusiones duras: privacidad, uso civil y conceptos sin forma visual propia.
NEGRA = re.compile(r"\b(person|people|man|woman|boy|girl|child|baby|toddler|human|face|head|hair|beard|moustache|"
                   r"eye|eyebrow|nose|mouth|lip|ear|hand|arm|leg|foot|feet|finger|skin|tooth|teeth|neck|chin|forehead|"
                   r"cheek|body|selfie|smile|laugh|tattoo|muscle|abdomen|chest|thigh|knee|shoulder|nail \(body|"
                   r"gun|rifle|pistol|handgun|weapon|firearm|bullet|ammunition|sword|dagger|grenade|missile|tank \(weapon|"
                   r"registration plate|license plate|passport|identity|id card|credit card|bank card|"
                   r"police|soldier|military|army|crowd|bride|groom|model|actor|singer|player|athlete|"
                   r"gesture|emotion|fun|happiness|event|ceremony|party|wedding|team|sports uniform)\b", re.I)


def candidatos() -> list[dict]:
    nombres = {r[0]: r[1] for r in csv.reader(open(META / "oidv7-class-descriptions.csv", encoding="utf-8")) if r and r[0] != "LabelName"}
    entrenables = set(l.strip() for l in open(META / "oidv7-classes-trainable.txt", encoding="utf-8") if l.strip())
    rec = json.load(open(RAIZ / "local" / "t6" / "recuentos_clases.json"))
    tr, va = rec["train"], rec["validation"]
    salida = []
    for mid, n in sorted(tr.items(), key=lambda kv: -kv[1]):
        if n < MIN_TRAIN or mid not in entrenables or mid not in nombres:
            continue
        salida.append({"id": mid, "en": nombres[mid], "n_train": n, "n_val": va.get(mid, 0)})
    return salida


def main() -> None:
    cands = candidatos()
    print(f"{len(cands)} candidatos", flush=True)
    previos = {}
    if SALIDA.exists():
        previos = {c["id"]: c for c in json.loads(SALIDA.read_text(encoding="utf-8"))["conceptos"]}
    pendientes = [c for c in cands if c["id"] not in previos]
    for i in range(0, len(pendientes), LOTE):
        lote = pendientes[i:i + LOTE]
        r = consultar("vocabulario", [{"id": c["id"], "en": c["en"]} for c in lote])
        por_id = {it["id"]: it for it in r["answer"]["items"]}
        for c in lote:
            it = por_id.get(c["id"])
            if it is None:
                continue
            previos[c["id"]] = {**c, **{k: it[k] for k in ("incluir", "tipo", "es", "sinonimos", "grupo", "motivo")}}
        SALIDA.write_text(json.dumps({"conceptos": list(previos.values())}, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"lote {i // LOTE + 1}: +{len(lote)} · coste {r.get('cost')} µUSD · fábrica {r.get('spent')}/{r.get('cap')}", flush=True)
    conceptos = list(previos.values())
    for c in conceptos:
        c["veto_regla"] = bool(NEGRA.search(c["en"]))
        c["final"] = bool(c.get("incluir")) and not c["veto_regla"] and c.get("tipo") not in ("excluido", "abstracto", "parte")
    SALIDA.write_text(json.dumps({"conceptos": conceptos}, ensure_ascii=False, indent=0), encoding="utf-8")
    print("incluidos:", sum(c["final"] for c in conceptos), "de", len(conceptos))


if __name__ == "__main__":
    main()
