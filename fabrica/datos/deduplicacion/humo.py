"""Prueba de humo sin red para privacidad (A5) y deduplicación en tres capas (A6)."""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
DIR_DATOS = CARPETA.parent
sys.path.insert(0, str(DIR_DATOS))
sys.path.insert(0, str(CARPETA))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path)
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    import test_deduplicacion  # noqa: E402
    import test_privacidad  # noqa: E402

    cargador = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(cargador.loadTestsFromModule(test_privacidad))
    suite.addTests(cargador.loadTestsFromModule(test_deduplicacion))

    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    if not resultado.wasSuccessful():
        sys.exit(1)

    metricas = {
        "pruebas_ejecutadas": resultado.testsRun,
        "fallos": len(resultado.failures) + len(resultado.errors),
        "umbral_solape_privacidad": 0.1,
        "umbral_coseno_dedup": 0.97,
        "umbral_hamming_dhash": 6,
    }
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
