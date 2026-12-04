"""Prueba de humo sin red ni pesos de maestros para el estudio de consenso F1-D4 (B6)."""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
sys.path.insert(0, str(CARPETA))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path)
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    import test_maestros

    suite = unittest.TestLoader().loadTestsFromModule(test_maestros)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    if not resultado.wasSuccessful():
        sys.exit(1)

    metricas = {
        "pruebas_ejecutadas": resultado.testsRun,
        "fallos": len(resultado.failures) + len(resultado.errors),
        "maestros_bloqueados_en_f0": 1,
        "n_min_wilson": 100,
    }
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
