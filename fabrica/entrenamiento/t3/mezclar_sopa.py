"""Combina dos o más checkpoints T3 compatibles mediante promedio lineal de pesos (Model Soup / WiSE-FT).

Mantiene exactamente la arquitectura de un único DINOv2-S/14 y una única cabeza lineal `axiom3-cabeza-1`,
sin incrementar tamaño ni latencia en inferencia. Evalúa la sopa resultante en `piloto_maestros` (búsqueda)
y guarda el checkpoint `.pt` estándar listo para `exportar_t3.py`.
"""
from __future__ import annotations

import argparse
import time
from pathlib import Path

import numpy as np
import torch

from datos_t3 import (
    ENTRENAMIENTO,
    LOCAL,
    MEZCLA_T2X,
    OBJETIVO_T3,
    RAIZ,
    SALIDA_T3,
    cargar_lote_t2x,
    escribir_json,
    leer_json,
    metadatos_filas,
)
from entrenar import (
    ajustar_sesgos_calibracion_oof,
    evaluar_cabeza_en_busqueda,
    extraer_vectores_cola,
    mejor_fila,
)
from modelo_t3 import ColaDINOv2S, cargar_dinov2s_oficial

import sys

sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
from calibracion import ajustar_politica  # noqa: E402
from ejecutar import pesos_presentes  # noqa: E402
from metodos import l2  # noqa: E402
from metricas import elegible, medir  # noqa: E402


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id", required=True, help="Identificador del experimento de sopa (p. ej. t3-s01-soup)")
    p.add_argument("--ckpts", required=True, help="Lista separada por comas de rutas a checkpoints .pt")
    p.add_argument("--pesos", required=True, help="Pesos separados por comas (mismo orden que --ckpts)")
    p.add_argument("--peso-base", type=float, default=0.0, help="Peso WiSE-FT opcional del DINOv2-S preentrenado original")
    p.add_argument("--cache", required=True, help="Carpeta de caché fp16 (p. ej. local/t3-cache-b9)")
    p.add_argument("--n-congelados-cache", type=int, default=9)
    p.add_argument("--semilla", type=int, default=17)
    p.add_argument("--hilos", type=int, default=2)
    a = p.parse_args()

    t0 = time.monotonic()
    torch.set_num_threads(a.hilos)

    rutas = [Path(s.strip()) for s in a.ckpts.split(",") if s.strip()]
    pesos = [float(s.strip()) for s in a.pesos.split(",") if s.strip()]
    if len(rutas) != len(pesos) or not rutas:
        raise ValueError("--ckpts y --pesos deben tener la misma longitud y no estar vacíos")
    suma = sum(pesos) + a.peso_base
    pesos_n = [w / suma for w in pesos]
    peso_base_n = a.peso_base / suma

    ckpts = [torch.load(r, map_location="cpu", weights_only=False) for r in rutas]
    extraccion = ckpts[0]["extraccion"]
    vocabulario_lista = ckpts[0]["vocabulario"]
    vocabulario = np.array(vocabulario_lista)
    n_entrenables = max(int(c["n_entrenables"]) for c in ckpts)
    for c in ckpts:
        if c["extraccion"] != extraccion or c["vocabulario"] != vocabulario_lista:
            raise ValueError("Todos los checkpoints de la sopa deben compartir extracción y vocabulario")

    backbone, _ = cargar_dinov2s_oficial(con_pesos=True, usar_sdpa=True)
    estado = backbone.state_dict()
    claves_union = sorted({k for c in ckpts for k in c["cola_backbone"].keys()})
    for k in claves_union:
        base_t = estado[k].float()
        acum = peso_base_n * base_t
        for w, c in zip(pesos_n, ckpts, strict=True):
            t_c = c["cola_backbone"].get(k, estado[k]).float()
            acum = acum + w * t_c
        estado[k] = acum.to(estado[k].dtype)
    backbone.load_state_dict(estado, strict=True)

    modelo = ColaDINOv2S(
        backbone,
        n_cache=a.n_congelados_cache,
        n_entrenables=n_entrenables,
        n_clases=len(vocabulario_lista),
        extraccion=extraccion,
    ).eval()

    denom_cab = sum(pesos_n)
    w_mix = sum((w / denom_cab) * c["cabeza_w"].float() for w, c in zip(pesos_n, ckpts, strict=True)).numpy().astype(np.float32)
    b_mix = sum(
        (w / denom_cab) * c.get("cabeza_b_cruda", c["cabeza_b"]).float()
        for w, c in zip(pesos_n, ckpts, strict=True)
    ).numpy().astype(np.float32)

    filas, _, excluir = cargar_lote_t2x(permitir_desarrollo_final=False)
    filas_cal = [f for f in filas if f["particion"] == "calibracion"]
    filas_busq = [f for f in filas if f["particion"] == "piloto_maestros"]
    meta_cal = metadatos_filas(filas_cal, vocabulario_lista)
    meta_busq = metadatos_filas(filas_busq, vocabulario_lista)
    criterios_t1 = leer_json(RAIZ / "fabrica/evaluacion/criterios.json")["T1"]

    cache_dir = Path(a.cache)
    cache_cal = np.load(cache_dir / "calibracion_original.npy", mmap_mode="r")
    cache_busq = np.load(cache_dir / "piloto_maestros_original.npy", mmap_mode="r")
    x_cal = extraer_vectores_cola(modelo, cache_cal, lote=64)
    x_busq = extraer_vectores_cola(modelo, cache_busq, lote=64)

    umbrales = [0.97, 0.975, 0.978, 0.98, 0.981, 0.982, 0.983, 0.984, 0.985, 0.988, 0.99]
    res_dir = evaluar_cabeza_en_busqueda(
        w_mix,
        b_mix,
        x_cal,
        x_busq,
        meta_cal,
        meta_busq,
        vocabulario,
        criterios_t1,
        umbrales_wilson=umbrales,
        calibradores=["sigmoide"],
        etiqueta_cabeza="sopa_directa",
    )

    x_cal_l2, x_busq_l2 = l2(x_cal), l2(x_busq)
    lc_cal = x_cal_l2 @ w_mix.T + b_mix
    peso_cal = pesos_presentes(np.isin(meta_cal["clase"], vocabulario), meta_cal["estrato"] == 2, MEZCLA_T2X)
    delta_b, lc_oof = ajustar_sesgos_calibracion_oof(lc_cal, meta_cal, vocabulario, peso_cal, semilla=a.semilla)
    b_adj = (b_mix + delta_b).astype(np.float32)
    le_adj = x_busq_l2 @ w_mix.T + b_adj
    w_norm = l2(w_mix)
    dc = (x_cal_l2 @ w_norm.T).max(axis=1)
    de = (x_busq_l2 @ w_norm.T).max(axis=1)
    regla_cal = {"puntuacion": "maximo", "calibrador": "sigmoide", "abstencion": "global", "minimo_aceptadas": 10}
    res_oof = []
    for u in umbrales:
        crit = dict(criterios_t1, min_wilson_precision=u)
        pol = ajustar_politica(lc_oof, dc, meta_cal["clase"], meta_cal["grupo"], vocabulario, regla_cal, crit, peso_cal)
        pred = pol.aplicar(le_adj, de, vocabulario)
        m = medir(meta_busq["clase"], meta_busq["grupo"], vocabulario, pred, remuestreos=2000, mezcla=MEZCLA_T2X)
        res_oof.append(
            {
                "cabeza": "sopa_sesgos_oof",
                "calibrador": "sigmoide",
                "umbral_wilson_cal": u,
                "umbral_puntuacion": pol.global_,
                "parametros_calibrador": pol.parametros,
                "pasa_objetivo": bool(elegible(m, OBJETIVO_T3)),
                "pasa_criterios_t1": bool(elegible(m, criterios_t1)),
                "precision": m["precision"],
                "precision_li_conservador": m["precision_li_conservador"],
                "cobertura_correcta": m["cobertura_correcta"],
                "ic95_cobertura_correcta": m["ic95_cobertura_correcta"],
                "auroc": m["auroc"],
                "ece_top1": m["ece_top1"],
                "rechazo_desconocidos": m["rechazo_desconocidos"],
                "rechazo_fuera_vocabulario": m["rechazo_fuera_vocabulario"],
                "n_emitidas": m["n_emitidas"],
                "n_correctas_emitidas": m["n_correctas_emitidas"],
                "n_emitidas_fuera_vocabulario": m["n_emitidas_fuera_vocabulario"],
            }
        )

    evaluaciones = res_dir + res_oof
    top_dir = mejor_fila(res_dir)
    top_oof = mejor_fila(res_oof)
    mejor = mejor_fila([top_dir, top_oof])
    usa_oof = mejor is top_oof
    b_final = b_adj if usa_oof else b_mix

    ckpts_dir = LOCAL / "t3-ckpts"
    ckpts_dir.mkdir(parents=True, exist_ok=True)
    ruta_ckpt = ckpts_dir / f"{a.id}.pt"
    torch.save(
        {
            "id": a.id,
            "variante": "sopa",
            "n_entrenables": n_entrenables,
            "extraccion": extraccion,
            "vocabulario": vocabulario_lista,
            "cola_backbone": modelo.estado_cola_backbone(),
            "cabeza_w": torch.from_numpy(w_mix),
            "cabeza_b": torch.from_numpy(b_final),
            "cabeza_b_cruda": torch.from_numpy(b_mix),
            "cabeza_usa_sesgos_oof": usa_oof,
            "mejor_busqueda": mejor,
            "componentes": [{"id": c["id"], "peso": w} for c, w in zip(ckpts, pesos_n, strict=True)],
            "peso_base": peso_base_n,
            "args": vars(a),
        },
        ruta_ckpt,
    )

    duracion_min = (time.monotonic() - t0) / 60.0
    informe = {
        "id": a.id,
        "particion": "piloto_maestros (búsqueda)",
        "mezcla": MEZCLA_T2X,
        "objetivo": OBJETIVO_T3,
        "excluidas_k3": len(excluir),
        "duracion_min": round(duracion_min, 2),
        "componentes": [{"id": c["id"], "peso": round(w, 4)} for c, w in zip(ckpts, pesos_n, strict=True)],
        "peso_base": round(peso_base_n, 4),
        "mejor": mejor,
        "checkpoint_local": str(ruta_ckpt.relative_to(RAIZ)),
        "resultados": evaluaciones,
    }
    ruta_json = SALIDA_T3 / "busqueda" / f"{a.id}.json"
    escribir_json(ruta_json, informe)
    print(
        f"[{a.id}] Sopa terminada en {duracion_min:.2f} min · "
        f"MEJOR: {mejor['cabeza']} u={mejor['umbral_wilson_cal']} obj={mejor['pasa_objetivo']} "
        f"prec={mejor['precision']:.4f} (LI={mejor['precision_li_conservador']:.4f}) "
        f"cob={mejor['cobertura_correcta']:.4f} (LI={mejor['ic95_cobertura_correcta'][0]:.4f}) "
        f"auroc={mejor['auroc']:.4f} ece={mejor['ece_top1']:.4f}",
        flush=True,
    )


if __name__ == "__main__":
    principal()
