"""Resume los experimentos de búsqueda T3 y muestra las 41 clases en español."""
from __future__ import annotations

import json
import sys
from pathlib import Path

from datos_t3 import RAIZ, REGISTRO_T2X, SALIDA_T3, leer_json


def tabla_busqueda(carpeta: Path | None = None) -> list[dict]:
    base = carpeta or (SALIDA_T3 / "busqueda")
    filas = []
    if not base.is_dir():
        return filas
    for ruta in sorted(base.glob("*.json")):
        d = leer_json(ruta)
        m = d["mejor"]
        cfg = d["config"]
        filas.append(
            {
                "id": d["id"],
                "bloques": cfg["bloques_entrenables"],
                "extraccion": cfg["extraccion"],
                "perdida": cfg["perdida"],
                "cabeza": m["cabeza"],
                "u_wilson": m["umbral_wilson_cal"],
                "objetivo": m["pasa_objetivo"],
                "t1": m["pasa_criterios_t1"],
                "precision": m["precision"],
                "li_prec": m["precision_li_conservador"],
                "cobertura": m["cobertura_correcta"],
                "li_cob": m["ic95_cobertura_correcta"][0],
                "auroc": m["auroc"],
                "ece": m["ece_top1"],
                "rech_desc": m["rechazo_desconocidos"],
                "rech_oov": m["rechazo_fuera_vocabulario"],
                "n_emit": m["n_emitidas"],
                "min": d["duracion_min"],
            }
        )
    return filas


def nombres_es_vocabulario() -> list[dict]:
    voc = leer_json(REGISTRO_T2X / "entrega.json")["vocabulario"]
    tax = leer_json(RAIZ / "coordinacion/taxonomia/objetos.json")["clases"]
    por_id = {c["id"]: c for c in tax}
    return [{"id": cid, "es": por_id[cid]["es"], "grupo": por_id[cid]["grupo"]} for cid in voc]


if __name__ == "__main__":
    if "--clases" in sys.argv:
        print(json.dumps(nombres_es_vocabulario(), ensure_ascii=False, indent=2))
    else:
        filas = tabla_busqueda()
        print(json.dumps(filas, ensure_ascii=False, indent=2))
