"""Evaluación ÚNICA del candidato congelado T3 en la partición `desarrollo` (desarrollo final).

Exige antes de ejecutarse:
1. Un archivo de prerregistro comprometido en git que contenga los SHA-256 exactos del extractor ONNX int8
   y de la cabeza JSON congelada.
2. Que no exista previamente `desarrollo-final.json` (solo se permite una única medida).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

from datos_t3 import (
    ENTRENAMIENTO,
    LOCAL,
    MEZCLA_T2X,
    OBJETIVO_T3,
    RAIZ,
    SALIDA_T3,
    cargar_lote_t2x,
    escribir_json,
    leer_json,
    metadatos_filas,
)
from exportar_t3 import vectorizar_onnx_reanudable

sys.path.insert(0, str(ENTRENAMIENTO / "plantilla"))
sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
from exportacion import predecir_json  # noqa: E402
from metricas import elegible, medir  # noqa: E402
from receta import axiom3  # noqa: E402


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidato", default=str(SALIDA_T3 / "candidato"))
    p.add_argument("--prerregistro", required=True, help="Ruta al documento de prerregistro en el repositorio")
    p.add_argument("--recortes", default=str(LOCAL / "recortes-t2x"))
    p.add_argument("--salida", default=str(SALIDA_T3 / "desarrollo-final.json"))
    p.add_argument("--procesos", type=int, default=2)
    p.add_argument("--max-segundos", type=int, default=450)
    a = p.parse_args()

    ruta_final = Path(a.salida)
    if ruta_final.exists():
        raise FileExistsError(f"El desarrollo final ya se midió en {ruta_final}. No se permite una segunda medida.")

    cand = Path(a.candidato)
    ruta_onnx = cand / "dinov2s-t3-q8.onnx"
    ruta_cabeza = cand / "cabeza.json"
    ruta_exp = cand / "exportacion.json"

    sha_onnx = axiom3.sha256_archivo(ruta_onnx)
    sha_cabeza = axiom3.sha256_archivo(ruta_cabeza)
    texto_pre = Path(a.prerregistro).read_text(encoding="utf-8")
    if sha_onnx not in texto_pre or sha_cabeza not in texto_pre:
        raise PermissionError(
            "El prerregistro no contiene los SHA-256 exactos del extractor ONNX int8 y de cabeza.json. "
            "Prerregistra el candidato en un commit propio antes de medir desarrollo final."
        )

    exp = leer_json(ruta_exp)
    extraccion = exp["extraccion"]
    doc_cabeza = leer_json(ruta_cabeza)

    t0 = time.monotonic()
    filas, vocabulario_lista, excluir = cargar_lote_t2x(permitir_desarrollo_final=True)
    filas_dev = [f for f in filas if f["particion"] == "desarrollo"]
    meta_dev = metadatos_filas(filas_dev, vocabulario_lista)
    vocabulario = np.array(vocabulario_lista)
    criterios_t1 = leer_json(RAIZ / "fabrica/evaluacion/criterios.json")["T1"]

    print(
        f"[evaluar_final] Midiendo desarrollo final ({len(filas_dev)} filas) UNA VEZ con ONNX int8 lote 1...",
        flush=True,
    )
    dev_npy = LOCAL / "t3-vec" / exp["id_experimento"] / "desarrollo_final.npy"
    x_dev = vectorizar_onnx_reanudable(
        ruta_onnx, Path(a.recortes), filas_dev, extraccion, dev_npy,
        sha256_onnx=sha_onnx, procesos=a.procesos, max_segundos=a.max_segundos, t_inicio=t0,
    )
    if x_dev is None:
        print(json.dumps({"completo": False, "fase": "vectorizacion_desarrollo_final"}), flush=True)
        return
    pred = predecir_json(doc_cabeza, x_dev)
    m = medir(
        meta_dev["clase"],
        meta_dev["grupo"],
        vocabulario,
        pred,
        remuestreos=10000,
        mezcla=MEZCLA_T2X,
    )

    resultado = {
        "sellado": False,
        "particion": "desarrollo (desarrollo final, medida única)",
        "prerregistro": str(Path(a.prerregistro)),
        "extractor_onnx_sha256": sha_onnx,
        "cabeza_json_sha256": sha_cabeza,
        "extraccion": extraccion,
        "excluidas_k3": len(excluir),
        "mezcla": MEZCLA_T2X,
        "objetivo": OBJETIVO_T3,
        "criterios_t1": criterios_t1,
        "pasa_objetivo": bool(elegible(m, OBJETIVO_T3)),
        "pasa_criterios_t1": bool(elegible(m, criterios_t1)),
        "duracion_min": round((time.monotonic() - t0) / 60.0, 2),
        "metricas": m,
    }
    escribir_json(ruta_final, resultado)
    resumen = {
        "pasa_objetivo": resultado["pasa_objetivo"],
        "pasa_criterios_t1": resultado["pasa_criterios_t1"],
        "precision": m["precision"],
        "precision_li_conservador": m["precision_li_conservador"],
        "cobertura_correcta": m["cobertura_correcta"],
        "ic95_cobertura_correcta": m["ic95_cobertura_correcta"],
        "auroc": m["auroc"],
        "ece_top1": m["ece_top1"],
        "rechazo_desconocidos": m["rechazo_desconocidos"],
        "rechazo_fuera_vocabulario": m["rechazo_fuera_vocabulario"],
        "n_emitidas": m["n_emitidas"],
    }
    print(json.dumps(resumen, indent=2), flush=True)


if __name__ == "__main__":
    principal()
