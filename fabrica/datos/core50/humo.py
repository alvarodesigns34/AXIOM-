"""Prueba de humo determinista y sin red para la receta CORe50 de T1 (A0).

Comprueba:
1. Licencias de CORe50 en el registro (entrenamiento y evaluación).
2. Selección determinista desde fabrica/comun/core50/fotogramas.jsonl (400 filas, 0 selladas).
3. Integridad y ausencia de fugas en manifiesto.jsonl y entrega.json publicados en git.
4. Extracción real con public/models/dinov2s-q8.onnx y escritura del contrato vectores.schema.json
   sobre 4 imágenes PNG sintéticas deterministas (128×128, semilla 17).
"""
from __future__ import annotations

import argparse
import json
import sys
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
    assert all(
        isinstance(f["resumen_vector"]["norma_l2"], (int, float))
        and len(f["resumen_vector"]["primeros_4"]) == 4
        for f in filas
    )

    fugas = sellado.fugas(filas)
    assert not fugas, f"Fugas detectadas: {fugas[:5]}"

    ref_ext = json.loads(
        (RAIZ / "coordinacion" / "registro" / "modelos" / "base-dinov2s-q8.json").read_text(encoding="utf-8")
    )["artefactos"][0]["sha256"]
    assert entrega["conjunto"] == "core50"
    assert entrega["carril"] == "antigravity"
    assert entrega["privacidad_revisada"] is True
    assert entrega["deduplicado_frente_a_sellados"] is True
    assert entrega["extractor_sha256"] == ref_ext
    assert entrega["manifiesto_sha256"] == axiom3.sha256_archivo(manifiesto_ruta)
    assert len(entrega["cabecera_sha256"]) == 64

    return {
        "filas_seleccionadas": len(seleccion),
        "filas_entrenamiento": conteo["entrenamiento"],
        "filas_calibracion": conteo["calibracion"],
        "filas_desarrollo": conteo["desarrollo"],
        "fugas_sellados": len(fugas),
    }


def probar_vectorizacion_sintetica(salida: Path) -> dict:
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

    vectores, _ = preparar.vectorizar_originales(rutas, lote=4, hilos=1)
    cab = axiom3.escribir_vectores(
        salida / "vectores_humo",
        vectores,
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
    np.testing.assert_array_equal(leidos, vectores)

    return {
        "sinteticas_vectorizadas": int(leidos.shape[0]),
        "dimension_vector": int(leidos.shape[1]),
        "norma_l2_sintetica_0": round(float(np.linalg.norm(leidos[0])), 4),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path, help="Directorio temporal para la salida de la prueba de humo")
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    metricas = {}
    metricas.update(verificar_referencia_git())
    metricas.update(probar_vectorizacion_sintetica(salida))
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
