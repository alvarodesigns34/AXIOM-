"""Ensayo del plan congelado sobre un registro y un extractor de prueba íntegramente sintéticos."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import process_time
import resource
from unittest.mock import patch

from jsonschema import Draft202012Validator
import numpy as np
from PIL import Image

import ejecutar
import humo_registro
import paquetes
from paquetes import DESCONOCIDO
from receta import RAIZ, SALIDA, escribir_json, leer_json
import reproducir_f1


class ExtractorFixture:
    def __init__(self, hilos):
        assert hilos == 1

    def __call__(self, entradas, lote):
        assert lote == len(entradas) == 1
        with Image.open(entradas[0]) as imagen:
            clase, _, _ = imagen.getpixel((0, 0))
        v = np.zeros((1, 384), dtype="<f4")
        v[0, clase] = 1
        return v


def comprobar(destino, plan, n):
    vocabulario = ("lata", "taza", "botella", "libro", "copa")[:n]
    casos = {
        "entrenamiento": vocabulario * 12,
        "calibracion": vocabulario * 60 + (DESCONOCIDO,) * 30 + ("mando",) * 2,
        "desarrollo": vocabulario * 10 + (DESCONOCIDO,) * 10 + ("mando",) * 2,
    }
    registro = destino / "registro"
    _, _, evidencia, recortes = humo_registro.fixture(registro, casos, vocabulario)
    with patch.object(paquetes, "LOCAL", destino), \
         patch.object(paquetes, "exigir_fase", return_value={"max_datos_gb": 1}), \
         patch.object(paquetes, "recepcion_integrada", return_value=evidencia), \
         patch.object(reproducir_f1, "Extractor", ExtractorFixture):
        paquete = paquetes.cargar(registro, pliegues=plan["pliegues"], recepcion="fixture", recortes=recortes)

    salida = destino / "resultado"
    informe = ejecutar.ejecutar(paquete, salida, plan, fixture=True, probar_exportacion=True)
    assert len(informe["experimentos"]) == len(plan["comparaciones"])
    assert all(len(e["semillas"]) == len(plan["semillas"]) for e in informe["experimentos"])
    assert informe["filas_ajuste_fuera_vocabulario_no_usadas"] == {"mando": 1}
    elegido = informe["elegido"]
    assert elegido is not None and elegido["semilla"] == plan["semilla_exportable"]
    cabeza = leer_json(salida / "cabeza.json")
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/cabeza.schema.json")).validate(cabeza)
    assert cabeza["clases"] == sorted(vocabulario) and cabeza["id"] == "t1-fixture"
    desarrollo = elegido["desarrollo_fresco"]
    assert desarrollo["n_conocidas_fuera_vocabulario"] == 2 and desarrollo["n_desconocidas"] == 10
    return {"n_clases": n, "configuraciones": len(informe["experimentos"]), "semillas": len(plan["semillas"]),
            "cabeza": elegido["exportacion"], "desarrollo_fixture": desarrollo}


def principal():
    ejecutar.presupuesto_cpu(.25)
    inicio = process_time()
    plan = leer_json(ejecutar.PLAN)
    SALIDA.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="c-t1p-", dir=SALIDA) as temporal:
        resultados = []
        for n in (3, 5):
            carpeta = Path(temporal) / f"n{n}"
            carpeta.mkdir()
            resultados.append(comprobar(carpeta, plan, n))
    hijos = resource.getrusage(resource.RUSAGE_CHILDREN)
    informe = {"fixture": True, "cpu_s": process_time() - inicio + hijos.ru_utime + hijos.ru_stime,
               "resultados": resultados}
    escribir_json(SALIDA / "ensayo-t1-fixture.json", informe)
    print(f"Vocabularios sintéticos 3 y 5, plan completo y exportación. CPU {informe['cpu_s']:.2f} s")


if __name__ == "__main__":
    principal()
