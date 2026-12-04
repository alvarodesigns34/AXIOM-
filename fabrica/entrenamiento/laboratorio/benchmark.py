"""Mide el plan T1 a escala sobre vectores gaussianos generados localmente."""
import argparse
import json
import hashlib
import os
from pathlib import Path
from time import process_time, monotonic

import numpy as np

from ejecutar import PLAN, ejecutar, presupuesto_cpu
from paquetes import Paquete, exigir_fase
from receta import SALIDA, axiom3, exigir_ruta, leer_json, escribir_json


def fixture():
    rng = np.random.default_rng(20261204)
    centros = rng.normal(0, 0.60, size=(72, 384)).astype(np.float32)
    bloques, filas = [], []
    for parte, n in (("entrenamiento", 28000), ("calibracion", 6000), ("desarrollo", 6000)):
        grupo = np.arange(n) // 4
        categoria = ((grupo + rng.integers(0, len(centros))) %
                     (64 if parte == "entrenamiento" else 72))
        desviacion = rng.normal(0, 0.55, size=(n // 4, 384)).astype(np.float32)
        bloque = rng.normal(0, 1, size=(n, 384)).astype(np.float32)
        bloque += centros[categoria] + desviacion[grupo]
        bloques.append(bloque)
        filas.extend({"id": f"{parte}-{i:05d}", "grupo": f"{parte}-{g}", "conjunto": "fixture",
                      "particion": parte, "clase": f"objeto-{c:02d}" if c < 64 else "desconocido"}
                     for i, (g, c) in enumerate(zip(grupo, categoria)))
    matriz = np.concatenate(bloques)
    return Paquete(matriz, tuple(filas), {"version": "fixture-escala-v1", "semilla": 20261204,
                                         "espacio": "gaussiano-sintetico-384", "bytes": matriz.nbytes})


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--salida", type=lambda r: exigir_ruta(r, SALIDA), required=True)
    args = p.parse_args()
    if any(os.environ.get(k) != "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS")):
        p.error("Fija OPENBLAS_NUM_THREADS=1 y OMP_NUM_THREADS=1 antes de ejecutar")
    fase = exigir_fase("F1", "Benchmark sintético de escala")
    presupuesto_cpu(fase["max_cpu_horas_por_trabajo"])
    inicio, reloj = process_time(), monotonic()
    paquete = fixture()
    informe = ejecutar(paquete, args.salida, leer_json(PLAN), fixture=True)
    medicion = {
        "cpu_s_con_generacion": process_time() - inicio + informe["cpu_hijos_s"],
        "pared_s_con_generacion": monotonic() - reloj,
        "rss_max_kib": informe["rss_max_kib"], "bytes_entrada": paquete.vectores.nbytes,
        "bytes_salida": sum(r.stat().st_size for r in Path(args.salida).rglob("*") if r.is_file()),
        "cpu_s_por_configuracion": {
            e["configuracion"]["id"]: sum(s["cpu_s"] for s in e["semillas"])
            for e in informe["experimentos"]
        },
        "entorno": informe["entorno"], "forma": list(paquete.vectores.shape),
        "plan_sha256": axiom3.sha256_archivo(PLAN),
        "vectores_sinteticos_sha256": hashlib.sha256(paquete.vectores).hexdigest(),
        "bytes_modelos_por_metodo": {
            metodo: sum(r.stat().st_size for r in (args.salida / "modelos").glob(f"{metodo}-*.npz"))
            for metodo in sorted({e["configuracion"]["metodo"] for e in informe["experimentos"]})
        },
        "particiones": {p: {"filas": sum(d["filas"].values()), "grupos": d["grupos"]}
                        for p, d in informe["particiones"].items()},
        "comparaciones": len(informe["experimentos"]), "semillas": len(informe["plan"]["semillas"]),
        "pliegues": informe["plan"]["pliegues"], "remuestreos": informe["plan"]["remuestreos"],
        "entrenamiento_real": False, "seleccion_fixture": False,
    }
    escribir_json(args.salida / "costes.json", medicion)
    print(json.dumps(medicion, ensure_ascii=False))


if __name__ == "__main__":
    principal()
