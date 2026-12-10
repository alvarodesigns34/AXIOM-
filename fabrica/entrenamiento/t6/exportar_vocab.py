"""T6 · Exporta la cabeza de vocabulario abierto al formato axiom3-cabeza-2 (coordinacion/contratos/cabeza-vocab.schema.json).

Lee local/t6/cabeza_vocab.npz y su informe, el vocabulario revisado (nombres en español, tipo y grupo) y escribe
public/models/cabezas/t6-vocab-siglip2-<version>.json con los pesos en float16 (base64, little-endian) y SHA-256.

Uso: python3 -I fabrica/entrenamiento/t6/exportar_vocab.py 1.0.0 <commit>
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[3]
T6 = RAIZ / "local" / "t6"


def main():
    version, commit = sys.argv[1], sys.argv[2]
    cabeza = np.load(T6 / "cabeza_vocab.npz", allow_pickle=True)
    informe = json.load(open(T6 / "cabeza_vocab_informe.json"))
    vocab = {c["id"]: c for c in json.load(open(T6 / "vocabulario.json"))["conceptos"]}
    correcciones = json.load(open(Path(__file__).with_name("correcciones_es.json")))
    conceptos = []
    for i in cabeza["ids"]:
        c = vocab[str(i)]
        es = correcciones.get(str(i), c["es"])
        conceptos.append({"id": str(i), "es": es, "tipo": c.get("tipo", ""), "grupo": c.get("grupo", "")})
    W = cabeza["W"].astype("<f2")
    if not np.isfinite(W.astype(np.float32)).all():
        raise SystemExit("Pesos fuera del rango de float16.")
    pesos = W.tobytes()
    salida = {
        "$schema": "../../../coordinacion/contratos/cabeza-vocab.schema.json",
        "formato": "axiom3-cabeza-2",
        "id": "t6-vocab-siglip2",
        "version": version,
        "espacio": "siglip2-b16-q4-pooler-v1",
        "extractor": "siglip2-b16-q4@1.0.0",
        "tipo": "multietiqueta",
        "dimension": int(W.shape[1]),
        "conceptos": conceptos,
        "pesos": {"codificacion": "base64-float16-le", "forma": [int(W.shape[0]), int(W.shape[1])],
                  "datos": base64.b64encode(pesos).decode(), "sha256": hashlib.sha256(pesos).hexdigest()},
        "sesgo": base64.b64encode(cabeza["b"].astype("<f4").tobytes()).decode(),
        "umbrales": base64.b64encode(cabeza["umbrales"].astype("<f4").tobytes()).decode(),
        "procedencia": {"receta": "fabrica/entrenamiento/t6/entrenar_vocab.py", "commit": commit,
                        "datos": f"Open Images V7 train ({informe['entrenamiento']['imagenes']} imágenes completas y {informe['entrenamiento']['cajas']} recortes de caja con peso {informe['entrenamiento'].get('peso_cajas', 1)}; etiquetas verificadas, confianza leída como número desde la corrección del 2026-12-10, con el veto de privacidad reaplicado); validación dividida en mitades A (calibración) y B (informe); sin test ni conjuntos sellados"},
        # El detalle por clase va al informe de experiments/resultados, no al modelo que descarga la app.
        "metricas": {k: v for k, v in informe["validacion_B"].items() if k not in ("AP_por_clase", "peores_clases_AP")},
    }
    destino = RAIZ / "public" / "models" / "cabezas" / f"t6-vocab-siglip2-{version}.json"
    destino.write_text(json.dumps(salida, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(destino, round(destino.stat().st_size / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
