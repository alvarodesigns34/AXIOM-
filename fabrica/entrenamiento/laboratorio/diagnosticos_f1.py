"""E1 y E5 con F1-D2 y cabeza C3 congelada. Lee únicamente un transporte local aprobado."""
import argparse
from collections import Counter
import json
from pathlib import Path
import resource
from time import process_time, monotonic

import numpy as np
from jsonschema import Draft202012Validator

from calibracion import intervalo
from ejecutar import presupuesto_cpu
from exportacion import predecir_json
from metricas import medir
from paquetes import (DESCONOCIDO, ESPACIO, MODELO, _jsonl, cargar_matriz, exigir_fase,
                      recepcion_integrada)
from receta import RAIZ, LOCAL, SALIDA, axiom3, entorno, exigir_ruta, leer_json
from robustez import Serie, comparar

FICHA_C3 = RAIZ / "coordinacion/registro/modelos/codex-t1-core50-prototipos-0.1.0.json"
ENTREGA_C3 = RAIZ / "fabrica/entrenamiento/t1/resultados-a0-f0/entrega.json"
CONTRATOS = RAIZ / "coordinacion/contratos"
CUENTAS = {"entrenamiento": 720, "calibracion": 320, "desarrollo": 320, "desarrollo_i5": 80}
SESIONES = {"entrenamiento": {1, 2, 4, 5, 6}, "calibracion": {8}, "desarrollo": {9}, "desarrollo_i5": {9}}
INSTANCIAS = {"entrenamiento": {1, 2, 3}, "calibracion": {1, 2, 3, 4},
              "desarrollo": {1, 2, 3, 4}, "desarrollo_i5": {5}}


def comprobar_panel(filas):
    ids, hashes, objetos = set(), set(), {}
    for f in filas:
        parte, objeto, sesion, instancia = (f[k] for k in ("particion", "objeto", "sesion", "instancia"))
        if (f["conjunto"] != "core50" or f["licencia"] != "CC-BY-4.0"
                or sesion not in SESIONES.get(parte, ()) or instancia not in INSTANCIAS[parte]
                or f["grupo"] != f"o{objeto}" or not f["id"].startswith(f"s{sesion}/o{objeto}/")
                or f["privacidad"]["apta"] is not True):
            raise ValueError("Fila fuera del panel diagnóstico F1-D2")
        if f["id"] in ids or f["sha256"] in hashes:
            raise ValueError("El panel contiene fotogramas duplicados")
        if objetos.setdefault(objeto, (f["clase"], instancia)) != (f["clase"], instancia):
            raise ValueError("Grupo físico incoherente dentro del panel")
        ids.add(f["id"])
        hashes.add(f["sha256"])
    if Counter(f["particion"] for f in filas) != CUENTAS:
        raise ValueError("Los recuentos del panel F1-D2 no coinciden")


def cargar_lote(carpeta, digest_cabecera, digest_vectores, ids):
    cabecera = exigir_ruta(carpeta / "vectores.json", carpeta)
    if axiom3.sha256_archivo(cabecera) != digest_cabecera:
        raise ValueError("La cabecera vectorial difiere de F1-D2")
    v = leer_json(cabecera)
    Draft202012Validator(leer_json(CONTRATOS / "vectores.schema.json")).validate(v)
    if (v["espacio"] != ESPACIO or v["modelo"] != MODELO or v["dimension"] != 384
            or v["normalizada_l2"] or v.get("aumento") != "ninguno" or v.get("conjuntos") != ["core50"]
            or v["npy"]["sha256"] != digest_vectores):
        raise ValueError("Cabecera incompatible con el extractor registrado")
    rutas = {n: exigir_ruta(carpeta / n, carpeta) for n in ("vectores.npy", "vectores.jsonl")}
    return cargar_matriz(v, rutas, ids)[0]


def medir_panel(documento, filas, x1, x8, *, remuestreos, historicas=()):
    clases = np.asarray(documento["clases"])
    universo = {f["clase"] for f in filas}
    # Pelota y rotulador son controles fuera de la cabeza C3 en este panel histórico.
    etiquetas = np.array([DESCONOCIDO if f["clase"] in {"pelota", "rotulador"} else f["clase"] for f in filas])
    sesiones = np.array([f["sesion"] for f in filas])
    instancias = np.array([f["instancia"] for f in filas])
    grupos = np.array([f["grupo"] for f in filas])
    ids = tuple(f["id"] for f in filas)
    vistas_c3 = np.isin(ids, list(historicas))
    p1, p8 = (predecir_json(documento, x) for x in (x1, x8))

    a = (sesiones == 8) & (instancias <= 3)
    b = (sesiones == 9) & (instancias <= 3)
    c = (sesiones == 9) & (instancias == 5)
    e1 = {}
    for nombre, vista in (("s8_instancias_1a3", a), ("s9_instancias_1a3", b), ("s9_instancia_5", c)):
        e1[nombre] = medir(etiquetas[vista], grupos[vista], clases, tuple(p[vista] for p in p1),
                           remuestreos=remuestreos)
        e1[nombre]["fotogramas_ya_usados_en_c3"] = int(vistas_c3[vista].sum())
    if set(grupos[a]) != set(grupos[b]) or set(grupos[b]) & set(grupos[c]):
        raise ValueError("El contraste E1 requiere grupos emparejados por sesión y retención física en i5")
    emparejados = np.unique(grupos[a])
    dominio = np.isin(etiquetas, clases)
    correctas = (p1[0] == etiquetas) & p1[3]
    grupos_conocidos = [g for g in emparejados if (a & dominio & (grupos == g)).any()
                        and (b & dominio & (grupos == g)).any()]
    deltas = np.array([correctas[b & dominio & (grupos == g)].mean()
                       - correctas[a & dominio & (grupos == g)].mean() for g in grupos_conocidos])
    e1["grupos_emparejados_s8_s9"] = len(emparejados)
    e1["delta_s9_menos_s8_cobertura_correcta_macro_grupo"] = {
        "grupos": len(grupos_conocidos), "valor": float(deltas.mean()) if len(deltas) else None,
        "ic95": intervalo(deltas, np.ones(len(deltas)), np.asarray(grupos_conocidos), remuestreos)
        if len(deltas) else None,
    }
    e1["categorias_panel"] = sorted(universo)
    e1["controles_fuera_cabeza_c3"] = sorted(universo & {"pelota", "rotulador"})

    e5 = comparar(Serie(ids, x1, ESPACIO, "F1-D2 lote 1", 1), Serie(ids, x8, ESPACIO, "F1-D2 lote 8", 8))
    decisiones = [np.where(p[3], p[0], "").astype(object) for p in (p1, p8)]
    cambio = decisiones[0] != decisiones[1]
    cambia_emision = p1[3] != p8[3]
    e5.update({
        "cambios_decision": int(cambio.sum()), "cambios_abstencion": int(cambia_emision.sum()),
        "grupos": len(np.unique(grupos)), "fotogramas_ya_usados_en_c3": int(vistas_c3.sum()),
        "n_fotogramas_nuevos": int((~vistas_c3).sum()),
        "cambios_decision_fotogramas_nuevos": int((cambio & ~vistas_c3).sum()),
        "fraccion_cambios_por_grupo": float(np.mean([cambio[grupos == g].mean() for g in np.unique(grupos)])),
        "por_particion": {
            parte: {"n": int(vista.sum()), "grupos": len(set(grupos[vista])),
                    "cambios_decision": int(cambio[vista].sum()), "cambios_abstencion": int(cambia_emision[vista].sum())}
            for parte in sorted({f["particion"] for f in filas})
            if (vista := np.array([f["particion"] == parte for f in filas])).any()
        },
    })
    return {"E1": e1, "E5": e5}


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--carpeta", type=Path, required=True)
    p.add_argument("--recepcion", required=True)
    p.add_argument("--cabeza-c3", type=Path, required=True)
    p.add_argument("--manifiesto-c3", type=Path, required=True)
    p.add_argument("--salida", type=lambda r: exigir_ruta(r, SALIDA), required=True)
    args = p.parse_args()
    fase = exigir_fase("F1", "Diagnósticos E1 y E5")
    presupuesto_cpu(fase["max_cpu_horas_por_trabajo"])
    inicio, reloj = process_time(), monotonic()
    carpeta = exigir_ruta(args.carpeta, LOCAL)
    entrega = exigir_ruta(carpeta / "entrega.json", carpeta)
    entrega_d3 = exigir_ruta(carpeta / "entrega-f1-d3.json", carpeta)
    firma = {"entrega_sha256": axiom3.sha256_archivo(entrega),
             "entrega_d3_sha256": axiom3.sha256_archivo(entrega_d3)}
    autorizacion = recepcion_integrada(args.recepcion, "F1-E1-E5", firma)
    axiom3.exigir_uso("core50", "evaluacion")
    datos = leer_json(entrega)
    extractor = leer_json(RAIZ / "coordinacion/registro/modelos/base-dinov2s-q8.json")["artefactos"][0]["sha256"]
    if (datos["version_paquete"] != "F1-D2" or datos["conjunto"] != "core50"
            or datos["extractor"] != MODELO or datos["extractor_sha256"] != extractor or datos["espacio"] != ESPACIO
            or datos["lote_referencia"] != 1 or datos["lote_alternativo_e5"] != 8
            or datos["filas_por_particion"] != CUENTAS):
        raise ValueError("Entrega ajena a la versión autorizada de F1-D2")
    d3 = leer_json(entrega_d3)
    core50 = d3["paquetes"]["core50_f1_d2"]
    if (d3["hito"] != "F1-D3" or d3["lote_produccion"] != 1
            or d3["extractor_sha256"] != extractor or d3["espacio"] != ESPACIO
            or core50["manifiesto_sha256"] != datos["manifiesto_sha256"]
            or core50["cabecera_vectores_sha256"] != datos["cabecera_lote1_sha256"]
            or core50["npy_sha256"] != datos["vectores_lote1_sha256"]):
        raise ValueError("La referencia E5 debe ser el componente CORe50 de F1-D3 en lote 1")
    manifiesto = exigir_ruta(carpeta / "manifiesto.jsonl", carpeta)
    if axiom3.sha256_archivo(manifiesto) != datos["manifiesto_sha256"]:
        raise ValueError("Manifiesto no identificado por la entrega aprobada")
    filas = _jsonl(manifiesto)
    comprobar_panel(filas)
    ids = [f["id"] for f in filas]
    x1 = cargar_lote(exigir_ruta(carpeta / "lote1", carpeta), datos["cabecera_lote1_sha256"],
                     datos["vectores_lote1_sha256"], ids)
    x8 = cargar_lote(exigir_ruta(carpeta / "lote8", carpeta), datos["cabecera_lote_alternativo_sha256"],
                     datos["vectores_lote_alternativo_sha256"], ids)
    cabeza_ruta = exigir_ruta(args.cabeza_c3, RAIZ / "fabrica/entrenamiento")
    digest_cabeza = next(f["sha256"] for f in leer_json(FICHA_C3)["artefactos"] if f["ruta"].endswith("/cabeza.json"))
    if axiom3.sha256_archivo(cabeza_ruta) != digest_cabeza:
        raise ValueError("El diagnóstico requiere la cabeza histórica exacta de C3")
    historico = exigir_ruta(args.manifiesto_c3, LOCAL)
    digest_c3 = leer_json(ENTREGA_C3)["manifiesto_sha256"]
    if axiom3.sha256_archivo(historico) != digest_c3:
        raise ValueError("Se requiere el manifiesto A0 exacto para identificar vistas ya observadas en C3")
    datos_c3 = _jsonl(historico)
    ids_c3, hashes_c3 = {f["id"] for f in datos_c3}, {f["sha256"] for f in datos_c3}
    repetidas = {f["id"] for f in filas if f["id"] in ids_c3 or f["sha256"] in hashes_c3}
    informe = medir_panel(leer_json(cabeza_ruta), filas, x1, x8, remuestreos=10000, historicas=repetidas)
    informe.update({
        "fase": "F1", "seleccion_o_ajuste": False, "recepcion": autorizacion, "entrega": firma,
        "manifiesto_sha256": datos["manifiesto_sha256"], "cabeza_c3_sha256": digest_cabeza,
        "manifiesto_c3_sha256": digest_c3,
        "vectores_sha256": [datos["vectores_lote1_sha256"], datos["vectores_lote_alternativo_sha256"]],
        "entorno": entorno(("numpy", "onnx", "onnxruntime", "jsonschema"), (12345,)),
        "cpu_s": process_time() - inicio, "pared_s": monotonic() - reloj,
        "rss_max_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "limitacion": "C3 se ajustó en CORe50. E1 mide contrastes descriptivos con grupos repetidos y "
        "vistas ya observadas en C3. Las sesiones y las instancias representan solo este panel.",
    })
    with args.salida.open("x", encoding="utf-8") as salida:
        json.dump(informe, salida, ensure_ascii=False, indent=2, allow_nan=False)
        salida.write("\n")


if __name__ == "__main__":
    principal()
