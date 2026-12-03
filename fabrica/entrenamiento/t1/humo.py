"""Prueba las cinco semillas y los límites de la receta con vectores artificiales."""
import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import numpy as np

from entrenar import ejecutar
from calidad import calibrar_umbral, medir
from datos import DESCONOCIDAS, ESPACIO, EXTRACTOR, cargar_paquete, particion
from receta import LOCAL, REGISTRO, SALIDA, SEMILLAS, axiom3, escribir_json, exigir_ruta, leer_json


def fabricar():
    generador = np.random.default_rng(SEMILLAS[0])
    clases = ["taza", "lata", *sorted(DESCONOCIDAS)]
    filas = []
    vectores = []
    for parte, sesiones, instancias in (
        ("entrenamiento", [1, 2, 4], [1, 2, 3]),
        ("calibracion", [8], [4]),
        ("desarrollo", [9], [5]),
    ):
        for sesion in sesiones:
            for instancia in instancias:
                for indice, clase in enumerate(clases):
                    for _ in range(3):
                        vector = generador.normal(0, 0.02, size=384)
                        vector[indice] += 1
                        vectores.append(vector)
                        filas.append((parte, clase, instancia, sesion))
    return np.asarray(vectores, dtype=np.float32), filas


def probar_entrada(vectores, filas):
    """El paquete temporal simula el transporte. No se usa para ajustar un modelo."""
    origenes = {clase["id"]: clase["fuentes"].get("core50") for clase in axiom3.clases_activas()}
    LOCAL.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LOCAL) as temporal:
        paquete = Path(temporal)
        ids = [f"humo-{indice:03d}" for indice in range(len(filas))]
        manifiesto = paquete / "manifiesto.jsonl"
        entrega_ruta = paquete / "entrega.json"
        cabecera = paquete / "vectores.json"
        filas_manifiesto = [{
            "id": id_, "ruta": f"imagenes/{id_}.png", "sha256": hashlib.sha256(id_.encode()).hexdigest(),
            "clase_core50": origenes[clase], "sesion": sesion, "instancia": instancia,
            "licencia": "CC-BY-4.0", "privacidad": {"apta": True, "solape_persona": 0.0},
        } for id_, (_, clase, instancia, sesion) in zip(ids, filas, strict=True)]
        axiom3.escribir_vectores(
            paquete / "vectores", vectores, ids, espacio=ESPACIO, modelo=EXTRACTOR,
            normalizada_l2=False, conjuntos=["core50"],
        )
        sha = leer_json(REGISTRO / "base-dinov2s-q8.json")["artefactos"][0]["sha256"]

        def guardar_manifiesto():
            manifiesto.write_text("".join(json.dumps(fila) + "\n" for fila in filas_manifiesto), encoding="utf-8")
            escribir_json(entrega_ruta, {
                "conjunto": "core50", "carril": "antigravity", "extractor_sha256": sha,
                "privacidad_revisada": True, "deduplicado_frente_a_sellados": True,
                "cabecera_sha256": axiom3.sha256_archivo(cabecera),
                "manifiesto_sha256": axiom3.sha256_archivo(manifiesto),
            })

        guardar_manifiesto()
        cargados, metadatos, _ = cargar_paquete(paquete)
        np.testing.assert_array_equal(cargados, vectores)
        assert metadatos == filas
        axiom3.escribir_vectores(
            paquete / "vectores", vectores[::-1], ids[::-1], espacio=ESPACIO, modelo=EXTRACTOR,
            normalizada_l2=False, conjuntos=["core50"],
        )
        filas_manifiesto.reverse()
        guardar_manifiesto()
        reordenados, metadatos, _ = cargar_paquete(paquete)
        np.testing.assert_array_equal(reordenados, vectores)
        assert metadatos == filas
        for condiciones in ({"sesion": 3}, {"sesion": 7}, {"sesion": 10}, {"sesion": 11},
                            {"ruta": "s3/o1/fixture.png"},
                            {"privacidad": {"apta": True, "solape_persona": 0.1}},
                            {"sha256": filas_manifiesto[1]["sha256"]}, {"ruta": "../imagen.png"}):
            anterior = filas_manifiesto[0].copy()
            filas_manifiesto[0].update(condiciones)
            guardar_manifiesto()
            try:
                cargar_paquete(paquete)
            except ValueError:
                pass
            else:
                raise AssertionError(f"El paquete fuera de contrato se admitió: {condiciones}")
            filas_manifiesto[0] = anterior


def probar_metricas():
    puntuaciones = np.array([0.9, 0.7, 0.7, 0.1])
    aciertos = np.array([True, True, False, False])
    assert np.isclose(calibrar_umbral(puntuaciones, aciertos), 0.8)
    assert calibrar_umbral(puntuaciones, np.zeros(4, dtype=bool)) is None
    metricas = medir(
        puntuaciones, np.array(["taza"] * 4), np.array(["taza", "taza", "pelota", "pelota"]),
        ["taza"], 0.9, (0, 0),
    )
    assert metricas["exactitud_equilibrada"] == 0.75
    assert metricas["auroc_conocida_desconocida"] == 0.875
    assert metricas["cobertura"] == 0.25
    assert metricas["precision_aceptadas"] == 1
    assert particion(1, 1) == "entrenamiento" and particion(8, 4) == "calibracion"
    assert particion(9, 5) == "desarrollo"


def comprobar_calibracion():
    """Contrasta la regla acumulativa con búsqueda exhaustiva en 200 casos."""
    generador = np.random.default_rng(SEMILLAS[0])
    for n in range(1, 201):
        puntuaciones = generador.integers(-8, 9, size=n).astype(np.float32) / 8
        aciertos = generador.random(n) < (0.50 + 0.46 * puntuaciones)
        umbral = calibrar_umbral(puntuaciones, aciertos)
        cobertura_esperada = 0
        for valor in np.unique(puntuaciones):
            grupo = puntuaciones >= valor
            if aciertos[grupo].mean() >= 0.95:
                cobertura_esperada = int(grupo.sum())
                break
        aceptadas = puntuaciones.astype(np.float64) >= umbral if umbral is not None else []
        assert np.count_nonzero(aceptadas) == cobertura_esperada

    # No debe redondear a float32 el umbral intermedio al aplicar la decisión.
    maximo = np.float32(0.75)
    inferior = np.nextafter(maximo, np.float32(0))
    puntuaciones = np.array([inferior, maximo])
    umbral = calibrar_umbral(puntuaciones, np.array([False, True]))
    assert float(inferior) < umbral < float(maximo)
    metricas = medir(
        puntuaciones, np.array(["taza", "taza"]), np.array(["pelota", "taza"]), ["taza"], umbral, (0, 0)
    )
    assert metricas["exactitud_equilibrada"] == 1


if __name__ == "__main__":
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("salida", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    args = analizador.parse_args()
    vectores, filas = fabricar()
    probar_entrada(vectores, filas)
    probar_metricas()
    comprobar_calibracion()
    resultados = ejecutar(vectores, filas, args.salida)
    assert [r["semilla"] for r in resultados] == list(SEMILLAS)
    assert all(r["desarrollo"]["exactitud_equilibrada"] >= 0.9 for r in resultados)
    escribir_json(args.salida / "metricas.json", {"metricas": {
        "semillas": len(resultados),
        "exactitud_equilibrada_minima": min(r["desarrollo"]["exactitud_equilibrada"] for r in resultados),
        "cobertura_mediana": float(np.median([r["desarrollo"]["cobertura"] for r in resultados])),
    }})
    print("Humo T1: paquete, límites de privacidad, particiones, abstención, métricas y ONNX verificados")
