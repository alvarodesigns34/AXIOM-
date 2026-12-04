"""Prueba de humo portable y sin red para la receta CORe50 de T1 (A0.1).

Comprueba:
1. Licencias de CORe50 en el registro (entrenamiento y evaluación).
2. Selección determinista desde fabrica/comun/core50/fotogramas.jsonl (400 filas, 0 selladas).
3. Integridad, evidencias verificables y ausencia de fugas en manifiesto.jsonl y entrega.json.
4. Inferencia real en lote 1 con public/models/dinov2s-q8.onnx sobre 4 PNG sintéticos (semilla 17),
   verificando métricas portables entre CPUs: dimensión 384, finitud/no nulidad y coseno de repetibilidad
   entre dos ejecuciones independientes >= 0,999.
5. Suite de pruebas de regresión y casos adversos (test_core50.py).
"""
from __future__ import annotations

import argparse
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from jsonschema import Draft202012Validator
from PIL import Image

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import preparar  # noqa: E402
import sellado  # noqa: E402

SEMILLA = 17
N_SINTETICAS = 4


def verificar_referencia_git() -> dict:
    seleccion, hashes_sellados = preparar.seleccionar_fotogramas()
    conteo = Counter(item["particion"] for item in seleccion)
    assert len(seleccion) == 400, f"Se esperaban 400 filas, hay {len(seleccion)}"
    assert conteo == {"entrenamiento": 240, "calibracion": 80, "desarrollo": 80}, dict(conteo)
    assert all(item["clase"] not in preparar.DESCONOCIDAS for item in seleccion if item["particion"] == "entrenamiento")

    priv_ok, ev_priv = preparar.evaluar_evidencia_privacidad(seleccion, preparar.REVISION_PRIVACIDAD_JSON)
    assert priv_ok, f"Evidencia de privacidad inválida: {ev_priv}"

    manifiesto_ruta = CARPETA / "manifiesto.jsonl"
    entrega_ruta = CARPETA / "entrega.json"
    filas = [json.loads(l) for l in manifiesto_ruta.read_text(encoding="utf-8").splitlines() if l.strip()]
    entrega = json.loads(entrega_ruta.read_text(encoding="utf-8"))

    assert len(filas) == len(seleccion)
    assert [f["id"] for f in filas] == [s["id"] for s in seleccion]
    assert [f["sha256"] for f in filas] == [s["sha256"] for s in seleccion]
    assert all(f["conjunto"] == "core50" for f in filas)
    assert all(f["licencia"] == "CC-BY-4.0" for f in filas)
    assert all(f["privacidad"]["apta"] is True and 0.0 <= f["privacidad"]["solape_persona"] < 0.1 for f in filas)
    assert all(axiom3.clase_de("core50", f["clase_core50"]) == f["clase"] for f in filas)
    assert all(f["sha256"] not in hashes_sellados for f in filas)

    dedup_ok, ev_dedup = preparar.evaluar_evidencia_deduplicacion(filas, hashes_sellados)
    assert dedup_ok, f"Evidencia de deduplicación inválida: {ev_dedup}"

    ref_ext = json.loads(
        (RAIZ / "coordinacion" / "registro" / "modelos" / "base-dinov2s-q8.json").read_text(encoding="utf-8")
    )["artefactos"][0]["sha256"]
    assert entrega["conjunto"] == "core50"
    assert entrega["carril"] == "antigravity"
    assert entrega["lote_inferencia"] == 1
    assert entrega["privacidad_revisada"] is True
    assert entrega["deduplicado_frente_a_sellados"] is True
    assert entrega["extractor_sha256"] == ref_ext
    assert entrega["manifiesto_sha256"] == axiom3.sha256_archivo(manifiesto_ruta)
    assert entrega["revision_privacidad"]["archivo_muestra_sha256"] == ev_priv["archivo_muestra_sha256"]
    assert entrega["evidencia_deduplicacion"]["metodo"] == "sha256_e_id_exactos"
    assert len(entrega["cabecera_sha256"]) == 64

    return {
        "filas_seleccionadas": len(seleccion),
        "filas_entrenamiento": conteo["entrenamiento"],
        "filas_calibracion": conteo["calibracion"],
        "filas_desarrollo": conteo["desarrollo"],
        "fugas_sellados": ev_dedup["fugas_sellados"],
        "lote_inferencia": entrega["lote_inferencia"],
    }


def probar_vectorizacion_sintetica_portable(salida: Path) -> dict:
    rng = np.random.default_rng(SEMILLA)
    dir_img = salida / "imagenes_humo"
    dir_img.mkdir(parents=True, exist_ok=True)
    rutas: list[Path] = []
    ids: list[str] = []
    for i in range(N_SINTETICAS):
        arr = rng.integers(0, 256, size=(128, 128, 3), dtype=np.uint8)
        ruta = dir_img / f"sintetica_{i:02d}.png"
        Image.fromarray(arr, mode="RGB").save(ruta)
        rutas.append(ruta)
        ids.append(f"humo/{ruta.name}")

    # Dos ejecuciones independientes en lote 1 para verificar repetibilidad portable sin fijar valores de una CPU.
    v1, _ = preparar.vectorizar_originales(rutas, lote=1, hilos=1)
    v2, _ = preparar.vectorizar_originales(rutas, lote=1, hilos=1)

    normas1 = np.linalg.norm(v1, axis=1)
    normas2 = np.linalg.norm(v2, axis=1)
    finitos_no_nulos = bool(
        np.isfinite(v1).all()
        and np.isfinite(v2).all()
        and (normas1 > 1e-6).all()
        and (normas2 > 1e-6).all()
    )
    assert finitos_no_nulos, "Los vectores sintéticos deben ser finitos y no nulos"

    cosenos = np.sum((v1 / normas1[:, None]) * (v2 / normas2[:, None]), axis=1)
    coseno_min = float(np.min(cosenos))
    assert coseno_min >= 0.999, f"Repetibilidad insuficiente entre dos ejecuciones lote 1: {coseno_min}"

    cab = axiom3.escribir_vectores(
        salida / "vectores_humo",
        v1,
        ids,
        espacio=preparar.ESPACIO,
        modelo=preparar.EXTRACTOR,
        normalizada_l2=False,
        conjuntos=["core50"],
        aumento="ninguno",
    )
    esquema = json.loads((RAIZ / "coordinacion" / "contratos" / "vectores.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(esquema).validate(cab)
    leidos, ids_leidos, _ = axiom3.leer_vectores(salida / "vectores_humo.json", preparar.ESPACIO)
    assert ids_leidos == ids
    np.testing.assert_array_equal(leidos, v1)

    return {
        "sinteticas_vectorizadas": int(leidos.shape[0]),
        "dimension_vector": int(leidos.shape[1]),
        "vectores_finitos_y_no_nulos": int(finitos_no_nulos),
        "coseno_repetibilidad_minimo": round(coseno_min, 6),
    }


def ejecutar_pruebas_regresion() -> dict:
    import test_core50  # noqa: E402

    suite = unittest.TestLoader().loadTestsFromModule(test_core50)
    resultado = unittest.TextTestRunner(verbosity=1).run(suite)
    if not resultado.wasSuccessful():
        sys.exit(1)
    return {
        "pruebas_regresion": resultado.testsRun,
        "fallos_regresion": len(resultado.failures) + len(resultado.errors),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path, help="Directorio temporal para la salida de la prueba de humo")
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    metricas = {}
    metricas.update(verificar_referencia_git())
    metricas.update(probar_vectorizacion_sintetica_portable(salida))
    metricas.update(ejecutar_pruebas_regresion())
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
