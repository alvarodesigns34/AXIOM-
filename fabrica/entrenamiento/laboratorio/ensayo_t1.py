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
from metodos import ajustar
from metricas import medir
from paquetes import DESCONOCIDO
from receta import RAIZ, SALIDA, escribir_json, leer_json
import reproducir_f1


class ExtractorFixture:
    def __init__(self, hilos, clave=None):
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
        "entrenamiento": vocabulario * 12 + ("mando",) * 8 + (DESCONOCIDO,) * 4,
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
    negativos = informe["negativos_ajuste_solo_lineal"]
    if plan.get("negativos_desconocidos", False):
        # Plan 0.7.0: los desconocidos de entrenamiento entran, cada uno con su clase de origen.
        assert negativos.pop("mando") == 8 and len(negativos) == 4
        assert all(k.startswith(f"{DESCONOCIDO}:") and v == 1 for k, v in negativos.items())
    else:
        assert negativos == {"mando": 8}
    assert informe["filas_ajuste_fuera_vocabulario_no_usadas"] == {"mando": 1}
    elegido = informe["elegido"]
    assert elegido is not None and elegido["semilla"] == plan["semilla_exportable"]
    cabeza = leer_json(salida / "cabeza.json")
    Draft202012Validator(leer_json(RAIZ / "coordinacion/contratos/cabeza.schema.json")).validate(cabeza)
    assert cabeza["clases"] == sorted(vocabulario) and cabeza["id"] == "t1-fixture"
    desarrollo = elegido["desarrollo_fresco"]
    assert desarrollo["n_conocidas_fuera_vocabulario"] == 2 and desarrollo["n_desconocidas"] == 10
    assert desarrollo["mezcla_objetivo"] == plan["mezcla_interna"]
    return {"n_clases": n, "elegido": elegido["id"], "cpu_s": informe["cpu_s"],
            "rss_max_kib": informe["rss_max_kib"], "entorno": informe["entorno"], "configuraciones": len(informe["experimentos"]), "semillas": len(plan["semillas"]),
            "cabeza": elegido["exportacion"], "desarrollo_fixture": desarrollo}


def comprobar_presion_y_mezcla(plan):
    x = np.array([[1, 0], [0, 1]], dtype=np.float32)
    etiquetas = np.array(["lata", "taza"])
    grupos = np.array(["a", "b"])
    # Un negativo confusable tiene componentes de la primera clase.
    v = np.array([[.9, -.3]], dtype=np.float32)
    base = ajustar("lineal", x, etiquetas, grupos, 17, plan["ajuste"])
    lineal = ajustar("lineal", x, etiquetas, grupos, 17, plan["ajuste"],
                     negativos=(v, np.array(["mando"]), np.array(["c"])),
                     regla_negativos=plan["negativos_lineal"])
    original, revisado = (float(m.puntuar(v)[0].max()) for m in (base, lineal))
    assert revisado < original and np.array_equal(lineal.clases, base.clases)

    # La misma cabeza acierta todos los conocidos y nombra el único negativo.
    y = np.array(["lata"] * 9 + ["mando", DESCONOCIDO])
    emitidas = y != DESCONOCIDO
    pred = (np.full(len(y), "lata"), np.ones(len(y)), np.ones(len(y)), emitidas)
    argumentos = y, np.arange(len(y)), etiquetas, pred
    bruta = medir(*argumentos, remuestreos=1000)
    mezcla = medir(*argumentos, remuestreos=1000, mezcla=plan["mezcla_interna"])
    assert np.isclose(bruta["precision"], .9)
    assert np.isclose(mezcla["precision"], .35 / (.35 + .49))
    assert np.isclose(mezcla["ece_top1"], .65)
    assert mezcla["n_emitidas"] == bruta["n_emitidas"] and mezcla["rechazo_fuera_vocabulario"] == 0
    return {"maximo_negativo_ridge": original, "maximo_negativo_t1b": revisado,
            "emision_erronea": mezcla, "precision_observada": bruta["precision"]}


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
    controles = comprobar_presion_y_mezcla(plan)
    hijos = resource.getrusage(resource.RUSAGE_CHILDREN)
    informe = {"fixture": True, "cpu_s": process_time() - inicio + hijos.ru_utime + hijos.ru_stime,
               "resultados": resultados, "controles": controles}
    escribir_json(SALIDA / "ensayo-t1-fixture.json", informe)
    print(f"Vocabularios sintéticos 3 y 5, plan completo y exportación. CPU {informe['cpu_s']:.2f} s")


if __name__ == "__main__":
    principal()
