"""Prueba de humo sin red para el motor de planificación (B1) y gestión de conjuntos (B4)."""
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

    import test_planificador

    suite = unittest.TestLoader().loadTestsFromModule(test_planificador)
    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    if not resultado.wasSuccessful():
        sys.exit(1)

    metricas = {
        "pruebas_ejecutadas": resultado.testsRun,
        "fallos": len(resultado.failures) + len(resultado.errors),
        "veto_particion_test": 1,
        "aislamiento_piloto_maestros": 1,
    }
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
