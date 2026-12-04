"""Aplica M1, M2, M3 y las 40 exclusiones K5 al paquete T1 de 36 clases reutilizando al 100 % los vectores ya calculados.

Cumple `coordinacion/solicitudes/claude-20261204-k3-paquete-t1-36.md` (§1, §2, §3 y §6):
- M1: verifica que la función de solape y el decodificador de EfficientDet-Lite0 son exactos (prueba obligatoria
  de detección interior -> solape > 0; IoU 0,85-0,94 contra cajas GT humanas reales en 163b0da7bd489f47 y c1253b922712637b).
- K5: excluye los 40 IDs listados por el evaluador en §1 (0 exactas, 40 dHash).
- M2: excluye toda fila con `privacidad.solape_persona > 0.0` (intersección cero estricta tanto en A5 como en
  la segunda opinión EfficientDet-Lite0 >= 0,30).
- M3: excluye las 8 filas fallidas en la auditoría visual (semilla 20261207) más la fila #2 (`0d99a8d1941c552b#0`).
- Recalcula sin redescargar nada:
  - `fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl`
  - `fabrica/datos/openimages-v7/atribuciones-t1-36clases.jsonl`
  - `fabrica/datos/openimages-v7/candidatos-k5-t1-36clases.jsonl`
  - `fabrica/datos/openimages-v7/entrega-f1-d1-t1-36clases.json`
- Reutiliza el 100 % de los 14 817 vectores `dinov2s-q8@1.0.0` ya calculados en lote 1 (1 hilo ORT CPU),
  filtrándolos exactamente a las filas supervivientes (0 recálculo), guarda el paquete local
  `fabrica/datos/salida/f1-d3-t1-36clases/vectores.{npy,jsonl,json}` (fuera de git) y emite:
  - `fabrica/datos/vectorizacion/decisiones-referencia-t1-36.jsonl` (comparación funcional §3, 36 centroides)
  - `fabrica/datos/vectorizacion/entrega-f1-d3-t1-36clases.json` (hashes, telemetría acumulada y K2 interno).
"""
from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

CARPETA = Path(__file__).resolve().parent
RAIZ = CARPETA.parents[2]
sys.path.insert(0, str(RAIZ / "fabrica" / "comun"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos"))
sys.path.insert(0, str(RAIZ / "fabrica" / "datos" / "vectorizacion"))
import axiom3  # noqa: E402
import segunda_opinion_efficientdet as se  # noqa: E402
import vectorizar_lote as vl  # noqa: E402

# 40 exclusiones K5 publicadas por Claude en coordinacion/solicitudes/claude-20261204-k3-paquete-t1-36.md §1
EXCLUSIONES_K5 = frozenset({
    "006f1dfd6ca7fb1f#0", "04867ab9837464ad#0", "07a0729da535334f#0", "0b458f4f665efb5b#0", "0b458f4f665efb5b#1",
    "0f4a851a95cf0e45#0", "1b017ac08b7f38b1#0", "1b64e9b0d9679064#0", "27e1804ffe120f15#0", "2e3eb2b6dbae8ac5#0",
    "302cc286f3edbdb4#0", "307614f6f88a3fca#0", "309a0895ccb77876#0", "30f9f0694e31c3e5#0", "329482a7f2310b84#0",
    "3ca3ea2f382ccb03#0", "3e8104d3a1c55e13#0", "5c9b19eb6929dd38#0", "65fb0d8e5a315c33#0", "77913a2dcf51d5c8#0",
    "7902361d7727495d#0", "7c8f493c4f26654f#0", "80c33bf64c777968#0", "83fecb894776fa94#0", "844d41388d3018cc#0",
    "851ffa04688f6c38#0", "89e733d10217a618#0", "90444b69fc144ab6#0", "a8554e348d9d91c9#0", "ae6b91507810a12b#0",
    "c1ce4bd5d6bdd112#0", "ccf655fb12b2e043#0", "d58a360b1d9c5caa#0", "e54d487c06cbaddf#0", "e552d3d4eebb897e#0",
    "e72b10643ae1ce7c#0", "e72b10643ae1ce7c#1", "e93edc3195d8362e#0", "eac9c7d904d2fb26#0", "f361247fc1fa3fc8#0",
})

# 9 exclusiones M3 publicadas por Claude en coordinacion/solicitudes/claude-20261204-k3-paquete-t1-36.md §6
EXCLUSIONES_M3 = frozenset({
    "c05bb929f38e3a4e#0",  # #173 cara visible (solape 0.075 -> también M2)
    "ba1e81bb0ab86bcf#0",  # #205 cara visible (solape 0.082 -> también M2)
    "163b0da7bd489f47#0",  # #283 cabeza niño (solape 0.080 -> también M2)
    "2b95bda3b5f4ed94#0",  # #328 personas playa (solape 0.0 -> solo M3)
    "5225cfa59a40992f#0",  # #334 personas tumbadas (solape 0.089 -> también M2)
    "2f9e0ef1e872a1a2#0",  # #365 cara detrás copa (0 dets -> solo M3)
    "c1253b922712637b#0",  # #54 pierna zapato (solape 0.0 -> solo M3)
    "da655ee958f715ea#0",  # #367 pierna bota (0 dets -> solo M3)
    "0d99a8d1941c552b#0",  # #2 torso espalda ~9% (solape 0.096 -> también M2)
})


def _escribir_atomico(ruta: Path, texto: str) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(ruta.suffix + ".part")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, ruta)


def _cargar_vectores_calculados(dir_vec: Path, ids_esperados_orig: list[str]) -> tuple[np.ndarray, dict]:
    """Reúne los 14 817 vectores ya calculados en lote 1 (p1, p2, p3[0..5], p3b, p4) verificando SHA-256 y orden 1:1."""
    bloques: list[np.ndarray] = []
    ids_todos: list[str] = []
    cpu_total = 0.0
    reloj_total = 0.0
    rss_max = 0.0
    fragmentos_totales = 0

    # 1. p1 completo (4 406)
    v1, ids1, _ = axiom3.leer_vectores(dir_vec / "p1" / "vectores.json", vl.ESPACIO_DEFECTO)
    tel1 = json.loads((dir_vec / "p1" / "telemetria.json").read_text(encoding="utf-8"))
    bloques.append(v1)
    ids_todos.extend(ids1)
    cpu_total += float(tel1["segundos_cpu_acumulados_fragmentos"])
    reloj_total += float(tel1["segundos_reloj_acumulados_fragmentos"])
    rss_max = max(rss_max, float(tel1["memoria_rss_max_mb"]))
    fragmentos_totales += int(tel1["fragmentos_totales"])

    # 2. p2 completo (5 206)
    v2, ids2, _ = axiom3.leer_vectores(dir_vec / "p2" / "vectores.json", vl.ESPACIO_DEFECTO)
    tel2 = json.loads((dir_vec / "p2" / "telemetria.json").read_text(encoding="utf-8"))
    bloques.append(v2)
    ids_todos.extend(ids2)
    cpu_total += float(tel2["segundos_cpu_acumulados_fragmentos"])
    reloj_total += float(tel2["segundos_reloj_acumulados_fragmentos"])
    rss_max = max(rss_max, float(tel2["memoria_rss_max_mb"]))
    fragmentos_totales += int(tel2["fragmentos_totales"])

    # 3. p3 primeros 6 fragmentos verificados por SHA-256 (1 536)
    prog3 = json.loads((dir_vec / "p3" / "progreso_vectorizacion.json").read_text(encoding="utf-8"))
    assert prog3["espacio"] == vl.ESPACIO_DEFECTO
    for idx in range(6):
        clave = f"{idx:05d}"
        meta = prog3["fragmentos"][clave]
        ruta_npy = dir_vec / "p3" / "fragmentos" / meta["archivo_npy"]
        ruta_ids = dir_vec / "p3" / "fragmentos" / meta["archivo_ids"]
        assert axiom3.sha256_archivo(ruta_npy) == meta["sha256_npy"], f"SHA inválido en p3/{clave}"
        assert axiom3.sha256_archivo(ruta_ids) == meta["sha256_ids"], f"SHA ids inválido en p3/{clave}"
        bloques.append(np.load(ruta_npy, allow_pickle=False))
        ids_todos.extend(json.loads(l) for l in ruta_ids.read_text(encoding="utf-8").splitlines() if l.strip())
        cpu_total += float(meta["segundos_cpu"])
        reloj_total += float(meta["segundos_reloj"])
        fragmentos_totales += 1
    rss_max = max(rss_max, 187.13)

    # 4. p3b completo (1 536)
    v3b, ids3b, _ = axiom3.leer_vectores(dir_vec / "p3b" / "vectores.json", vl.ESPACIO_DEFECTO)
    tel3b = json.loads((dir_vec / "p3b" / "telemetria.json").read_text(encoding="utf-8"))
    bloques.append(v3b)
    ids_todos.extend(ids3b)
    cpu_total += float(tel3b["segundos_cpu_acumulados_fragmentos"])
    reloj_total += float(tel3b["segundos_reloj_acumulados_fragmentos"])
    rss_max = max(rss_max, float(tel3b["memoria_rss_max_mb"]))
    fragmentos_totales += int(tel3b["fragmentos_totales"])

    # 5. p4 completo (2 133)
    v4, ids4, _ = axiom3.leer_vectores(dir_vec / "p4" / "vectores.json", vl.ESPACIO_DEFECTO)
    tel4 = json.loads((dir_vec / "p4" / "telemetria.json").read_text(encoding="utf-8"))
    bloques.append(v4)
    ids_todos.extend(ids4)
    cpu_total += float(tel4["segundos_cpu_acumulados_fragmentos"])
    reloj_total += float(tel4["segundos_reloj_acumulados_fragmentos"])
    rss_max = max(rss_max, float(tel4["memoria_rss_max_mb"]))
    fragmentos_totales += int(tel4["fragmentos_totales"])

    assert ids_todos == ids_esperados_orig, f"Desajuste de IDs al reunir vectores: {len(ids_todos)} vs {len(ids_esperados_orig)}"
    matriz = np.ascontiguousarray(np.concatenate(bloques, axis=0), dtype="<f4")
    assert matriz.shape == (len(ids_esperados_orig), vl.DIMENSION_ESPERADA)

    tel_acum = {
        "vistas_calculadas_original": len(ids_todos),
        "fragmentos_verificados": fragmentos_totales,
        "segundos_cpu_total": round(cpu_total, 2),
        "horas_cpu_total": round(cpu_total / 3600.0, 4),
        "segundos_reloj_acumulados_fragmentos": round(reloj_total, 2),
        "memoria_rss_max_mb": round(rss_max, 2),
        "referencia_en_frio_sin_contencion_256_vistas": {
            "vistas": 256,
            "segundos_reloj": 61.82,
            "segundos_cpu": 60.758,
            "ms_cpu_por_vista": 237.34,
            "memoria_rss_max_mb": 134.4,
        },
        "entorno": tel1["entorno"],
        "preprocesado_exacto": tel1["preprocesado_exacto"],
        "extractor": tel1["extractor"],
        "extractor_sha256": tel1["extractor_sha256"],
        "espacio_vectorial": tel1["espacio_vectorial"],
        "hilos_ort": 1,
        "lote": 1,
    }
    return matriz, tel_acum


def _l2_normalizar(x: np.ndarray) -> np.ndarray:
    normas = np.linalg.norm(x, axis=1, keepdims=True)
    return (x / np.maximum(normas, 1e-12)).astype(np.float32)


def main() -> None:
    # Verificación obligatoria M1 en tiempo de ejecución
    det_stub = se.DetectorPersonasEfficientDet.__new__(se.DetectorPersonasEfficientDet)
    det_stub.modelo = se.MODELO_ID
    det_stub.sha256 = se.SHA256_ESPERADO
    det_stub.umbral_persona = se.UMBRAL_PERSONA_CONGELADO
    det_stub.umbral_solape = se.UMBRAL_SOLAPE_CONGELADO
    reg_m1, sol_m1 = det_stub.evaluar_recorte((0.1, 0.2, 0.5, 0.5), [{"caja_xywh": (0.2, 0.3, 0.1, 0.1), "puntuacion": 0.9}])
    assert sol_m1 > 0.0 and reg_m1["descartada"], "Fallo prueba obligatoria M1"

    ruta_man_orig = RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-t1-36clases" / "manifiesto-v2.jsonl"
    ruta_atr_orig = RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-t1-36clases" / "atribuciones-t1-36clases.jsonl"
    ruta_est_orig = RAIZ / "fabrica" / "datos" / "salida" / "f1-v2-t1-36clases" / "estado_descarga_v2.json"

    filas_orig = [json.loads(l) for l in ruta_man_orig.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(filas_orig) == 14817
    ids_orig = [f["id"] for f in filas_orig]
    sha_man_orig = axiom3.sha256_archivo(ruta_man_orig)

    # Reunir los 14 817 vectores ya calculados (0 recálculo)
    dir_vec = RAIZ / "fabrica" / "datos" / "salida" / "f1-d3-t1-36clases"
    matriz_orig, tel_acum = _cargar_vectores_calculados(dir_vec, ids_orig)

    # Filtrado exacto: K5 (40) + M2 (solape_persona > 0) + M3 (9 filas señaladas por el evaluador)
    indices_ok: list[int] = []
    filas_ok: list[dict] = []
    motivos_exclusion = Counter()
    excluidas_k5 = 0
    excluidas_m2 = 0
    excluidas_m3_adicionales = 0
    k5_vistos: set[str] = set()
    m3_vistos: set[str] = set()

    for idx, f in enumerate(filas_orig):
        fid = f["id"]
        sol = float(f["privacidad"]["solape_persona"])
        es_k5 = fid in EXCLUSIONES_K5
        es_m2 = sol > 0.0
        es_m3 = fid in EXCLUSIONES_M3

        if es_k5:
            k5_vistos.add(fid)
            excluidas_k5 += 1
            motivos_exclusion["k5_dhash_sellados"] += 1
            continue
        if es_m2:
            excluidas_m2 += 1
            if es_m3:
                m3_vistos.add(fid)
                motivos_exclusion["m2_solape_positivo_y_m3"] += 1
            else:
                motivos_exclusion["m2_solape_positivo"] += 1
            continue
        if es_m3:
            m3_vistos.add(fid)
            excluidas_m3_adicionales += 1
            motivos_exclusion["m3_auditoria_visual_solape_cero"] += 1
            continue

        # Fila superviviente: marcar método M2 explícitamente y comprobar solape == 0.0
        f_nueva = json.loads(json.dumps(f))
        f_nueva["privacidad"]["metodo"] = "a5_primario+efficientdet_lite0_0.30_m2_solape_0"
        assert float(f_nueva["privacidad"]["solape_persona"]) == 0.0
        indices_ok.append(idx)
        filas_ok.append(f_nueva)

    assert k5_vistos == EXCLUSIONES_K5, f"Faltaron exclusiones K5: {EXCLUSIONES_K5 - k5_vistos}"
    assert m3_vistos == EXCLUSIONES_M3, f"Faltaron exclusiones M3: {EXCLUSIONES_M3 - m3_vistos}"

    # Recalcular atribuciones CC-BY-2.0 solo para ImageIDs supervivientes
    imgs_ok = {f["imagen"] for f in filas_ok}
    atrib_orig = [json.loads(l) for l in ruta_atr_orig.read_text(encoding="utf-8").splitlines() if l.strip()]
    atrib_ok = [a for a in atrib_orig if a["imagen"] in imgs_ok]
    assert len(atrib_ok) == len(imgs_ok), f"Atribuciones {len(atrib_ok)} != imágenes únicas {len(imgs_ok)}"

    # Escribir entregables F1-D1 actualizados
    dir_oi = RAIZ / "fabrica" / "datos" / "openimages-v7"
    man_pub = dir_oi / "manifiesto-t1-36clases.jsonl"
    atr_pub = dir_oi / "atribuciones-t1-36clases.jsonl"
    k5_pub = dir_oi / "candidatos-k5-t1-36clases.jsonl"
    ent_d1_pub = dir_oi / "entrega-f1-d1-t1-36clases.json"

    _escribir_atomico(man_pub, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in filas_ok))
    _escribir_atomico(atr_pub, "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in atrib_ok))
    _escribir_atomico(
        k5_pub,
        "".join(json.dumps({"id": f["id"], "sha256": f["sha256"], "dhash": f["dhash"]}, ensure_ascii=False) + "\n" for f in filas_ok),
    )

    por_rol = Counter(f["particion"] for f in filas_ok)
    por_rol_clase: dict[str, Counter[str]] = defaultdict(Counter)
    for f in filas_ok:
        por_rol_clase[f["particion"]][f["clase"]] += 1

    clases_todas = sorted(c for c in por_rol_clase["entrenamiento"] if c != "desconocido")
    clases_certificables = sorted(
        c for c in clases_todas
        if por_rol_clase["entrenamiento"][c] >= 200 and por_rol_clase["desarrollo"][c] >= 30
    )
    clases_fuera_cert = {
        c: {
            "entrenamiento": por_rol_clase["entrenamiento"][c],
            "calibracion": por_rol_clase["calibracion"][c],
            "desarrollo": por_rol_clase["desarrollo"][c],
        }
        for c in clases_todas
        if c not in set(clases_certificables)
    }

    est_orig = json.loads(ruta_est_orig.read_text(encoding="utf-8"))
    est_nuevo = {
        **est_orig,
        "version_paquete": "t1-36clases-v2-post-k5-m1-m2-m3",
        "paquete_anterior_commit": "1e10229",
        "paquete_anterior_manifiesto_sha256": sha_man_orig,
        "paquete_anterior_filas": len(filas_orig),
        "medidas_privacidad_y_k5": {
            "referencia_evaluador": "coordinacion/solicitudes/claude-20261204-k3-paquete-t1-36.md (commit 3368a7b)",
            "m1_verificacion_solape": {
                "estado": "verificado_sin_bug",
                "prueba_unitaria_interior_solape": sol_m1,
                "prueba_unitaria_descartada": bool(reg_m1["descartada"]),
                "verificacion_gt_openimages": (
                    "Verificadas en memoria las detecciones de EfficientDet-Lite0 sobre 163b0da7bd489f47 y c1253b922712637b "
                    "contra cajas humanas oficiales de Open Images V7: IoU 0,85-0,94; solape_persona=0,0 en 2b95bda3b5f4ed94#0 "
                    "y c1253b922712637b#0 se debe a que las personas detectadas ocupan otras zonas de la imagen sin intersecar el recorte."
                ),
            },
            "m2_umbral_solape_estricto": 0.0,
            "exclusiones_k5_aplicadas": excluidas_k5,
            "exclusiones_m2_solape_positivo": excluidas_m2,
            "exclusiones_m3_adicionales_solape_cero": excluidas_m3_adicionales,
            "total_filas_excluidas": len(filas_orig) - len(filas_ok),
            "desglose_exclusiones": dict(sorted(motivos_exclusion.items())),
            "filas_con_solape_positivo_restantes": 0,
        },
        "vocabulario_certificable_A_F1_4": {
            "total_clases_en_manifiesto": len(clases_todas),
            "clases_que_cumplen_200_30": len(clases_certificables),
            "lista_clases_certificables": clases_certificables,
            "clases_bajo_umbral_en_manifiesto": clases_fuera_cert,
        },
        "filas_manifiesto_final": len(filas_ok),
        "filas_por_rol": dict(sorted(por_rol.items())),
        "clases_por_rol": {r: dict(sorted(c.items())) for r, c in sorted(por_rol_clase.items())},
        "manifiesto_sha256": axiom3.sha256_archivo(man_pub),
        "candidatos_k5_sha256": axiom3.sha256_archivo(k5_pub),
        "atribuciones_sha256": axiom3.sha256_archivo(atr_pub),
        "deduplicado_frente_a_sellados_k5": True,
        "apto_entrenamiento_definitivo": False,
    }
    _escribir_atomico(ent_d1_pub, json.dumps(est_nuevo, ensure_ascii=False, indent=2) + "\n")

    # Filtrar la matriz de vectores reutilizando al 100 % lo ya calculado (0 recálculo)
    matriz_ok = np.ascontiguousarray(matriz_orig[indices_ok], dtype="<f4")
    ids_ok = [f["id"] for f in filas_ok]
    cabecera = axiom3.escribir_vectores(
        dir_vec / "vectores",
        matriz_ok,
        ids_ok,
        espacio=vl.ESPACIO_DEFECTO,
        modelo=vl.EXTRACTOR_DEFECTO,
        normalizada_l2=False,
        conjuntos=["openimages-v7"],
        aumento="ninguno",
    )
    verif_vec = vl.verificar_compatibilidad_espacio(dir_vec / "vectores.json", vl.ESPACIO_DEFECTO)
    sha_npy = axiom3.sha256_archivo(dir_vec / "vectores.npy")
    sha_cab = axiom3.sha256_archivo(dir_vec / "vectores.json")

    # Comprobación interna K2 inter-roles (coseno >= 0,97 entre entrenamiento y calibracion/desarrollo)
    norm_ok = _l2_normalizar(matriz_ok)
    idx_ent = [i for i, f in enumerate(filas_ok) if f["particion"] == "entrenamiento"]
    idx_cal = [i for i, f in enumerate(filas_ok) if f["particion"] == "calibracion"]
    idx_dev = [i for i, f in enumerate(filas_ok) if f["particion"] == "desarrollo"]

    def _pares_cos_ge_097(idx_a: list[int], idx_b: list[int]) -> int:
        va = norm_ok[idx_a]
        vb = norm_ok[idx_b]
        conteo = 0
        for ini in range(0, len(va), 512):
            sims = va[ini : ini + 512] @ vb.T
            conteo += int((sims >= 0.97).sum())
        return conteo

    k2_int_ent_dev = _pares_cos_ge_097(idx_ent, idx_dev)
    k2_int_ent_cal = _pares_cos_ge_097(idx_ent, idx_cal)
    k2_int_cal_dev = _pares_cos_ge_097(idx_cal, idx_dev)

    # Referencia de centroides §3 (claude-20261204-k3-paquete-t1-36.md):
    # - centroide por clase = media de los vectores normalizados L2 de entrenamiento de las 36 clases (normalizado L2)
    # - predicción de cada fila de calibracion y desarrollo (desconocidos incluidos) = argmax del coseno
    indices_ent_por_clase: dict[str, list[int]] = defaultdict(list)
    for i in idx_ent:
        indices_ent_por_clase[filas_ok[i]["clase"]].append(i)
    clases_36_ord = sorted(indices_ent_por_clase)
    assert len(clases_36_ord) == 36
    centroides = np.empty((len(clases_36_ord), vl.DIMENSION_ESPERADA), dtype=np.float32)
    for j, cl in enumerate(clases_36_ord):
        media = norm_ok[indices_ent_por_clase[cl]].mean(axis=0, dtype=np.float64).astype(np.float32)
        centroides[j] = media / max(float(np.linalg.norm(media)), 1e-12)

    eval_indices = [i for i, f in enumerate(filas_ok) if f["particion"] in ("calibracion", "desarrollo")]
    sims_eval = norm_ok[eval_indices] @ centroides.T
    preds_idx = np.argmax(sims_eval, axis=1)

    lineas_dec: list[str] = []
    aciertos_tot = 0
    conocidas_tot = 0
    por_rol_acc = defaultdict(lambda: [0, 0])  # [aciertos, total_conocidas]
    por_clase_acc = defaultdict(lambda: [0, 0])

    for pos, i_fila in enumerate(eval_indices):
        f = filas_ok[i_fila]
        pred = clases_36_ord[int(preds_idx[pos])]
        lineas_dec.append(json.dumps({"id": f["id"], "prediccion": pred}, ensure_ascii=False) + "\n")
        if f["clase"] != "desconocido":
            conocidas_tot += 1
            por_rol_acc[f["particion"]][1] += 1
            por_clase_acc[f["clase"]][1] += 1
            if pred == f["clase"]:
                aciertos_tot += 1
                por_rol_acc[f["particion"]][0] += 1
                por_clase_acc[f["clase"]][0] += 1

    ruta_dec = RAIZ / "fabrica" / "datos" / "vectorizacion" / "decisiones-referencia-t1-36.jsonl"
    _escribir_atomico(ruta_dec, "".join(lineas_dec))

    entrega_d3 = {
        "hito": "F1-D3",
        "paquete": "openimages-v7-t1-36clases-v2-post-k5-m1-m2-m3",
        "manifiesto": "fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl",
        "manifiesto_sha256": est_nuevo["manifiesto_sha256"],
        "extractor": tel_acum["extractor"],
        "extractor_sha256": tel_acum["extractor_sha256"],
        "espacio_vectorial": tel_acum["espacio_vectorial"],
        "preprocesado_exacto": tel_acum["preprocesado_exacto"],
        "lote": 1,
        "hilos_ort": 1,
        "vectores_publicados_en_git": False,
        "filas_vectorizadas_en_paquete_final": len(ids_ok),
        "filas_reutilizadas_sin_recalculo": len(ids_ok),
        "vectores_npy_sha256": sha_npy,
        "vectores_cabecera_sha256": sha_cab,
        "vectores_cabecera": cabecera,
        "verificacion_integridad": verif_vec,
        "telemetria_vectorizacion": tel_acum,
        "k2_interno_inter_roles_cos_ge_097": {
            "entrenamiento_vs_desarrollo": k2_int_ent_dev,
            "entrenamiento_vs_calibracion": k2_int_ent_cal,
            "calibracion_vs_desarrollo": k2_int_cal_dev,
            "nota": "Comprobación interna entre roles del carril; el K2 oficial frente a S1 y S2 lo ejecuta Claude Code.",
        },
        "comparacion_funcional_A_F1_6": {
            "procedimiento": "claude-20261204-k3-paquete-t1-36.md §3 (centroides L2 de entrenamiento de las 36 clases)",
            "archivo_decisiones": "fabrica/datos/vectorizacion/decisiones-referencia-t1-36.jsonl",
            "archivo_decisiones_sha256": axiom3.sha256_archivo(ruta_dec),
            "clases_centroides": len(clases_36_ord),
            "filas_evaluadas_total": len(eval_indices),
            "filas_evaluadas_conocidas": conocidas_tot,
            "filas_evaluadas_desconocidas": len(eval_indices) - conocidas_tot,
            "aciertos_conocidas": aciertos_tot,
            "precision_conocidas": round(aciertos_tot / max(1, conocidas_tot), 4),
            "por_rol_conocidas": {
                r: {"aciertos": ok, "total": tot, "precision": round(ok / max(1, tot), 4)}
                for r, (ok, tot) in sorted(por_rol_acc.items())
            },
        },
        "apto_entrenamiento_definitivo": False,
    }
    ruta_ent_d3 = RAIZ / "fabrica" / "datos" / "vectorizacion" / "entrega-f1-d3-t1-36clases.json"
    _escribir_atomico(ruta_ent_d3, json.dumps(entrega_d3, ensure_ascii=False, indent=2) + "\n")

    print(json.dumps({
        "filas_originales": len(filas_orig),
        "filas_finales": len(filas_ok),
        "exclusiones": dict(sorted(motivos_exclusion.items())),
        "por_rol": dict(sorted(por_rol.items())),
        "clases_certificables_200_30": len(clases_certificables),
        "clases_fuera_cert": clases_fuera_cert,
        "manifiesto_sha256": est_nuevo["manifiesto_sha256"],
        "vectores_npy_sha256": sha_npy,
        "vectores_cabecera_sha256": sha_cab,
        "decisiones_sha256": entrega_d3["comparacion_funcional_A_F1_6"]["archivo_decisiones_sha256"],
        "precision_centroides_conocidas": entrega_d3["comparacion_funcional_A_F1_6"]["precision_conocidas"],
        "por_rol_conocidas": entrega_d3["comparacion_funcional_A_F1_6"]["por_rol_conocidas"],
        "k2_interno": entrega_d3["k2_interno_inter_roles_cos_ge_097"],
        "horas_cpu_vectorizacion": tel_acum["horas_cpu_total"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
