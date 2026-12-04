"""Prueba de humo sin red externa para Open Images V7 (A3.2) y correspondencias (A4.1).

Ejecuta:
1. Suite de seguridad HTTP, redirecciones, topes de fase, metadatos, privacidad conservadora,
   trazabilidad original/MD5, orientación 0.0 y guardado transaccional (test_openimages.py).
2. Suite de regresión semántica y recuentos exactos de A4.1 (fabrica/datos/test_taxonomia.py).

No contacta ningún servidor externo (ni S3 ni Google Cloud Storage).
"""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
DIR_DATOS = CARPETA.parent
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(DIR_DATOS))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path)
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    import test_openimages
    import test_taxonomia

    cargador = unittest.TestLoader()
    suite = unittest.TestSuite()
    suite.addTests(cargador.loadTestsFromModule(test_openimages))
    suite.addTests(cargador.loadTestsFromModule(test_taxonomia))

    resultado = unittest.TextTestRunner(verbosity=2).run(suite)
    if not resultado.wasSuccessful():
        sys.exit(1)

    oi = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
    lvis = json.loads((DIR_DATOS / "lvis-v1" / "taxonomia.json").read_text(encoding="utf-8"))

    metricas = {
        "pruebas_ejecutadas": resultado.testsRun,
        "fallos": len(resultado.failures) + len(resultado.errors),
        "clases_mapeadas_openimages": oi["resumen"]["clases_mapeadas"],
        "clases_origen_openimages": oi["resumen"]["clases_origen_asignadas"],
        "clases_mapeadas_lvis": lvis["resumen"]["clases_mapeadas"],
        "clases_origen_lvis": lvis["resumen"]["clases_origen_asignadas"],
        "s3_bloqueado_en_f0": 1,
    }
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
