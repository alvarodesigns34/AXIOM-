"""Prueba de humo sin red y determinista para la receta de Open Images V7 (A3).

Valida:
1. Rechazo estricto de la partición 'test' (reservada para S2 sellado) y de cupos > 200 en F0.
2. Filtrado de licencia CC BY 2.0 por imagen, privacidad (A5) y exclusión de S2 sellado (A6) sobre
   filas sintéticas de metadatos Open Images.
3. Integridad, licencia CC BY 2.0 y ausencia de fugas en el manifiesto real publicado
   fabrica/datos/openimages-v7/manifiesto-humo-f0.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(CARPETA))
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "evaluacion"))
import axiom3  # noqa: E402
import descargar  # noqa: E402
import sellado  # noqa: E402


def probar_reglas_sinteticas() -> dict:
    # 1. Nunca permite la partición test ni más de 200 imágenes en F0.
    bloqueo_test = False
    try:
        descargar.exigir_condiciones_openimages("test", 10)
    except PermissionError:
        bloqueo_test = True
    assert bloqueo_test, "La receta debe rechazar la partición test"

    bloqueo_limite = False
    try:
        descargar.exigir_condiciones_openimages("train", 201)
    except ValueError:
        bloqueo_limite = True
    assert bloqueo_limite, "La receta debe rechazar límites > 200 en F0"

    # 2. Comprueba filtrado de licencia, privacidad (solape >= 0.1) y exclusión de S2 real.
    mapeo = json.loads((CARPETA / "taxonomia.json").read_text(encoding="utf-8"))
    mid_taza = mapeo["clases_detalle"]["taza"][0]["mid"]
    mid_persona = mapeo["sensibles"]["mids"]["Person"]
    jerarquia = {"LabelName": "/m/root", "Subcategory": [{"LabelName": mid_persona}]}

    primer_sellado_s2 = next(
        s["id"] for s in sellado.entradas() if s["conjunto"] == descargar.CONJUNTO and "id" in s
    )

    cajas = {
        "img_ok": [
            {
                "ImageID": "img_ok", "LabelName": mid_taza, "Confidence": "1",
                "XMin": "0.10", "XMax": "0.35", "YMin": "0.10", "YMax": "0.35",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
            {
                "ImageID": "img_ok", "LabelName": mid_persona, "Confidence": "1",
                "XMin": "0.70", "XMax": "0.95", "YMin": "0.10", "YMax": "0.90",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
        ],
        "img_solape_persona": [
            {
                "ImageID": "img_solape_persona", "LabelName": mid_taza, "Confidence": "1",
                "XMin": "0.20", "XMax": "0.50", "YMin": "0.20", "YMax": "0.50",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
            {
                "ImageID": "img_solape_persona", "LabelName": mid_persona, "Confidence": "1",
                "XMin": "0.25", "XMax": "0.60", "YMin": "0.20", "YMax": "0.60",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
        ],
        "img_sin_licencia": [
            {
                "ImageID": "img_sin_licencia", "LabelName": mid_taza, "Confidence": "1",
                "XMin": "0.10", "XMax": "0.35", "YMin": "0.10", "YMax": "0.35",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
        ],
        primer_sellado_s2: [
            {
                "ImageID": primer_sellado_s2, "LabelName": mid_taza, "Confidence": "1",
                "XMin": "0.10", "XMax": "0.35", "YMin": "0.10", "YMax": "0.35",
                "IsGroupOf": "0", "IsDepiction": "0",
            },
        ],
    }
    meta = {
        "img_ok": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0", "Thumbnail300KURL": ""},
        "img_solape_persona": {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0", "Thumbnail300KURL": ""},
        "img_sin_licencia": {"License": "https://creativecommons.org/licenses/by-nc/2.0/", "Author": "A", "OriginalLandingURL": "u", "Rotation": "0", "Thumbnail300KURL": ""},
        primer_sellado_s2: {"License": descargar.LICENCIA_CC_BY_2, "Author": "A", "OriginalLandingURL": "u", "Rotation": "0", "Thumbnail300KURL": ""},
    }
    elegidas, info = descargar.seleccionar_candidatos(
        cajas, meta, mapeo, jerarquia, particion="train", limite=10, semilla=17
    )
    assert [e["id"] for e in elegidas] == ["img_ok"], f"Selección sintética inesperada: {elegidas}"
    assert info["estadisticas_filtrado"]["imagenes_selladas_descartadas"] == 1
    assert info["estadisticas_filtrado"]["imagenes_sin_cc_by_2"] == 1
    assert info["privacidad"]["descartados"] == 1
    return {"reglas_sinteticas_ok": 1}


def verificar_manifiesto_publicado() -> dict:
    man_ruta = CARPETA / "manifiesto-humo-f0.jsonl"
    res_ruta = CARPETA / "resumen-humo-f0.json"
    filas = [json.loads(l) for l in man_ruta.read_text(encoding="utf-8").splitlines() if l.strip()]
    resumen = json.loads(res_ruta.read_text(encoding="utf-8"))

    assert 1 <= len(filas) <= descargar.MAX_IMAGENES_F0
    assert all(f["conjunto"] == descargar.CONJUNTO for f in filas)
    assert all(f["particion"] == "train" for f in filas)
    assert all(f["licencia"] == "CC-BY-2.0" and f["licencia_url"] == descargar.LICENCIA_CC_BY_2 for f in filas)
    assert all(len(f["sha256"]) == 64 and len(f["dhash64"]) == 16 for f in filas)
    assert all(
        all(not r["privacidad"]["descartada"] and r["privacidad"]["solape_persona"] < 0.1 for r in f["recortes"])
        for f in filas
    )
    fugas = sellado.fugas(filas)
    assert not fugas, f"Fugas selladas en manifiesto-humo-f0.jsonl: {fugas[:5]}"
    assert resumen["manifiesto_sha256"] == axiom3.sha256_archivo(man_ruta)

    return {
        "imagenes_manifiesto_f0": len(filas),
        "recortes_manifiesto_f0": sum(len(f["recortes"]) for f in filas),
        "clases_manifiesto_f0": len({r["clase"] for f in filas for r in f["recortes"]}),
        "fugas_sellados": len(fugas),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("salida", type=Path)
    args = ap.parse_args()
    salida = args.salida.resolve()
    salida.mkdir(parents=True, exist_ok=True)

    metricas = {}
    metricas.update(probar_reglas_sinteticas())
    metricas.update(verificar_manifiesto_publicado())
    (salida / "metricas.json").write_text(
        json.dumps({"metricas": metricas}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({"metricas": metricas}, ensure_ascii=False))


if __name__ == "__main__":
    main()
