"""Prueba de humo rápida de la receta T5 (< 5 s en CPU): verifica integridad SHA-256 de la cabeza T4 v3,
ausencia de fuga pool/reservado y métricas registradas en comparativa_candidatos_t5.json."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

T5_DIR = Path(__file__).resolve().parent
RAIZ = T5_DIR.parents[2]
COMP_PATH = T5_DIR / "resultados" / "comparativa_candidatos_t5.json"
HEAD_PATH = RAIZ / "public" / "models" / "cabezas" / "t4-cabeza-v3-3.0.0.json"
ACTIVA_PATH = RAIZ / "public" / "models" / "cabeza-activa.json"


def main() -> None:
    comp = json.loads(COMP_PATH.read_text(encoding="utf-8"))
    activa = json.loads(ACTIVA_PATH.read_text(encoding="utf-8"))
    head_sha = hashlib.sha256(HEAD_PATH.read_bytes()).hexdigest()
    assert head_sha == activa["sha256"], f"SHA-256 inconsistente: {head_sha} != {activa['sha256']}"
    assert comp["sellado_tocado"] is False
    assert comp["fuga_pool_reservado"] == 0

    variante = comp["t4_v3_variante_seleccionada_en_calibracion"]
    cov_t4 = comp["evaluacion_escenas_reservadas_wikimedia_208"][variante]["cobertura_fuerte"]
    cov_sig = comp["evaluacion_escenas_reservadas_wikimedia_208"]["2B_siglip2_q4_con_mistral"]["cobertura_fuerte"]

    out = {
        "metricas": {
            "paridad_ts_exactos": int(activa["paridad_ts"]["exactos"]),
            "fuga_pool_reservado": int(comp["fuga_pool_reservado"]),
            "cobertura_reservado_t4v3": float(cov_t4),
            "cobertura_reservado_siglip2": float(cov_sig),
        }
    }
    (T5_DIR / "resultados" / "humo.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
