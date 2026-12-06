"""Entrenamiento T3: ajuste fino parcial de DINOv2-S con outlier exposure sobre caché fp16.

Entrena los últimos K bloques + LayerNorm + cabeza lineal (100 % compatible con cabeza.schema.json)
usando únicamente `entrenamiento` para actualizar pesos, `calibracion` para calibrar confianza y umbral
con la mezcla S2 de 41 clases, y `piloto_maestros` (búsqueda) para evaluar y comparar experimentos.

NUNCA accede a `desarrollo` (desarrollo final) ni a conjuntos sellados.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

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
from modelo_t3 import ColaDINOv2S, cargar_dinov2s_oficial

sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
from calibracion import ajustar_politica  # noqa: E402
from ejecutar import pesos_presentes  # noqa: E402
from metodos import Modelo, ajustar, l2  # noqa: E402
from metricas import elegible, medir  # noqa: E402


def fijar_semilla(semilla: int) -> None:
    np.random.seed(semilla)
    torch.manual_seed(semilla)


def pesos_muestreo_equilibrado(claves: np.ndarray, grupos: np.ndarray, potencia: float = 1.0) -> np.ndarray:
    """Probabilidades de muestreo equilibradas por clase/MID y grupo (autor)."""
    por_clase_grupo = Counter(zip(claves.tolist(), grupos.tolist(), strict=True))
    grupos_por_clase: dict[str, set] = {}
    for c, g in por_clase_grupo:
        grupos_por_clase.setdefault(c, set()).add(g)
    pesos = np.array(
        [
            1.0 / (por_clase_grupo[(c, g)] * (len(grupos_por_clase[c]) ** potencia))
            for c, g in zip(claves.tolist(), grupos.tolist(), strict=True)
        ],
        dtype=np.float64,
    )
    pesos /= pesos.sum()
    return pesos


@torch.no_grad()
def extraer_vectores_cola(
    modelo: ColaDINOv2S,
    cache_mm: np.ndarray,
    indices: np.ndarray | None = None,
    lote: int = 64,
) -> np.ndarray:
    """Extrae vectores 384-d (sin normalizar L2) en modo eval con los 257 tokens completos."""
    modelo.eval()
    n = len(cache_mm) if indices is None else len(indices)
    salida = np.empty((n, 384), dtype=np.float32)
    for inicio in range(0, n, lote):
        fin = min(n, inicio + lote)
        if indices is None:
            bloque = np.asarray(cache_mm[inicio:fin], dtype=np.float32)
        else:
            bloque = np.asarray(cache_mm[indices[inicio:fin]], dtype=np.float32)
        feat = modelo.extraer_caracteristica(torch.from_numpy(bloque))
        salida[inicio:fin] = feat.numpy()
    return salida


def evaluar_cabeza_en_busqueda(
    w_cd: np.ndarray,
    b_c: np.ndarray,
    x_cal: np.ndarray,
    x_busq: np.ndarray,
    meta_cal: dict,
    meta_busq: dict,
    vocabulario: np.ndarray,
    criterios_t1: dict,
    *,
    umbrales_wilson: list[float],
    calibradores: list[str] = ("sigmoide",),
    etiqueta_cabeza: str = "directa",
) -> list[dict]:
    """Calibra confianza y umbral en calibracion (ponderada a MEZCLA_T2X) y mide en busqueda."""
    x_cal_l2 = l2(x_cal)
    x_busq_l2 = l2(x_busq)
    w_t = w_cd.astype(np.float32).T  # [D, C]
    b = b_c.astype(np.float32)       # [C]
    lc = x_cal_l2 @ w_t + b
    le = x_busq_l2 @ w_t + b
    # Similitud coseno máxima a los vectores de dirección de clase (solo diagnóstico auxiliar).
    w_norm = l2(w_cd)
    dc = (x_cal_l2 @ w_norm.T).max(axis=1)
    de = (x_busq_l2 @ w_norm.T).max(axis=1)

    peso_cal = pesos_presentes(
        np.isin(meta_cal["clase"], vocabulario),
        meta_cal["estrato"] == 2,
        MEZCLA_T2X,
    )

    resultados = []
    for cal_tipo in calibradores:
        regla = {
            "puntuacion": "maximo",
            "calibrador": cal_tipo,
            "abstencion": "global",
            "minimo_aceptadas": 10,
        }
        for u in umbrales_wilson:
            crit = dict(criterios_t1, min_wilson_precision=u)
            politica = ajustar_politica(
                lc, dc, meta_cal["clase"], meta_cal["grupo"], vocabulario, regla, crit, peso_cal
            )
            pred = politica.aplicar(le, de, vocabulario)
            m = medir(
                meta_busq["clase"],
                meta_busq["grupo"],
                vocabulario,
                pred,
                remuestreos=2000,
                mezcla=MEZCLA_T2X,
            )
            resultados.append(
                {
                    "cabeza": etiqueta_cabeza,
                    "calibrador": cal_tipo,
                    "umbral_wilson_cal": u,
                    "umbral_puntuacion": politica.global_,
                    "parametros_calibrador": politica.parametros,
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
    return resultados


def ajustar_cabeza_lp(
    x_tr: np.ndarray,
    meta_tr: dict,
    vocabulario: np.ndarray,
    *,
    pasos: int = 400,
    lr: float = 0.08,
    wd: float = 1e-4,
    peso_oov: float = 1.0,
    peso_unk: float = 1.5,
    margen_ood: float = -1.5,
    semilla: int = 17,
) -> tuple[np.ndarray, np.ndarray]:
    """Ajuste rápido de cabeza lineal OvR-BCE + CE sobre características fijas (warm-start LP-FT o refit)."""
    fijar_semilla(semilla)
    x_l2 = torch.from_numpy(l2(x_tr))
    c = len(vocabulario)
    d = x_l2.shape[1]

    idx_id = np.flatnonzero(meta_tr["estrato"] == 0)
    idx_oov = np.flatnonzero(meta_tr["estrato"] == 1)
    idx_unk = np.flatnonzero(meta_tr["estrato"] == 2)

    p_id = pesos_muestreo_equilibrado(meta_tr["clase"][idx_id], meta_tr["grupo"][idx_id])
    p_oov = pesos_muestreo_equilibrado(meta_tr["origen"][idx_oov], meta_tr["grupo"][idx_oov])
    p_unk = pesos_muestreo_equilibrado(meta_tr["origen"][idx_unk], meta_tr["grupo"][idx_unk])

    y_all = torch.from_numpy(meta_tr["y_voc"])

    # Inicialización por prototipos L2 escalados.
    w_init = np.zeros((c, d), dtype=np.float32)
    x_np = x_l2.numpy()
    for ci in range(c):
        m = meta_tr["y_voc"] == ci
        proto = x_np[m].mean(axis=0)
        proto /= max(np.linalg.norm(proto), 1e-8)
        w_init[ci] = proto * 8.0

    w = torch.nn.Parameter(torch.from_numpy(w_init))
    b = torch.nn.Parameter(torch.full((c,), -2.0, dtype=torch.float32))
    opt = torch.optim.AdamW([w, b], lr=lr, weight_decay=wd)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=pasos, eta_min=lr * 0.05)

    rng = np.random.default_rng(semilla)
    for _ in range(pasos):
        b_id = rng.choice(idx_id, size=256, p=p_id)
        b_oov = rng.choice(idx_oov, size=128, p=p_oov)
        b_unk = rng.choice(idx_unk, size=128, p=p_unk)

        s_id = F.linear(x_l2[b_id], w, b)
        y_id = y_all[b_id]
        l_ce = F.cross_entropy(s_id, y_id, label_smoothing=0.05)

        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        mascara_neg = torch.ones_like(s_id, dtype=torch.bool)
        mascara_neg.scatter_(1, y_id[:, None], False)
        neg_vals = s_id.masked_fill(~mascara_neg, -1e9)
        top_neg = neg_vals.max(dim=1).values
        l_bce_id = F.softplus(-pos).mean() + 0.5 * F.softplus(top_neg).mean()

        s_oov = F.linear(x_l2[b_oov], w, b)
        s_unk = F.linear(x_l2[b_unk], w, b)
        # Empuja el máximo logit (y logsumexp) de los outliers por debajo de margen_ood.
        l_oov = F.softplus(s_oov.max(dim=1).values - margen_ood).mean() + 0.25 * F.softplus(s_oov).mean()
        l_unk = F.softplus(s_unk.max(dim=1).values - margen_ood).mean() + 0.25 * F.softplus(s_unk).mean()

        perdida = l_ce + l_bce_id + peso_oov * l_oov + peso_unk * l_unk
        opt.zero_grad()
        perdida.backward()
        opt.step()
        sched.step()

    return w.detach().numpy(), b.detach().numpy()


def calcular_perdida(
    tipo: str,
    s_id: torch.Tensor,
    y_id: torch.Tensor,
    s_oov: torch.Tensor,
    s_unk: torch.Tensor,
    s_mix: torch.Tensor | None,
    *,
    peso_oov: float,
    peso_unk: float,
    peso_mix: float,
    peso_kl: float,
    margen_ood: float,
    margen_cosface: float,
    label_smoothing: float,
) -> tuple[torch.Tensor, dict[str, float]]:
    """Calcula la pérdida de clasificación + outlier exposure alineada con abstención por max-logit."""
    if tipo == "ovr_bce_ce":
        l_ce = F.cross_entropy(s_id, y_id, label_smoothing=label_smoothing)
        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        mascara_neg = torch.ones_like(s_id, dtype=torch.bool)
        mascara_neg.scatter_(1, y_id[:, None], False)
        s_neg_id = s_id.masked_fill(~mascara_neg, -1e9)
        top_neg_id = s_neg_id.max(dim=1).values
        l_bce_id = F.softplus(-pos).mean() + 0.6 * F.softplus(top_neg_id).mean() + 0.2 * F.softplus(
            s_id.masked_select(mascara_neg)
        ).mean()

        def oe_term(s_out: torch.Tensor) -> torch.Tensor:
            top1 = s_out.max(dim=1).values
            lse = torch.logsumexp(s_out, dim=1)
            termino = (
                F.softplus(top1 - margen_ood).mean()
                + 0.35 * F.softplus(lse - (margen_ood + 1.0)).mean()
                + 0.15 * F.softplus(s_out).mean()
            )
            if peso_kl > 0:
                log_p = F.log_softmax(s_out, dim=1)
                termino = termino + peso_kl * (-log_p.mean())
            return termino

        l_oov = oe_term(s_oov)
        l_unk = oe_term(s_unk)
        total = l_ce + l_bce_id + peso_oov * l_oov + peso_unk * l_unk
        if s_mix is not None and peso_mix > 0:
            l_mix = F.softplus(s_mix.max(dim=1).values - (margen_ood + 0.5)).mean()
            total = total + peso_mix * l_mix
        return total, {
            "ce": float(l_ce.item()),
            "bce_id": float(l_bce_id.item()),
            "oov": float(l_oov.item()),
            "unk": float(l_unk.item()),
        }

    if tipo == "ce_oe_energia":
        l_ce = F.cross_entropy(s_id, y_id, label_smoothing=label_smoothing)
        # Energía positiva = logsumexp(s). Queremos alta en ID, baja en OOD.
        e_id = torch.logsumexp(s_id, dim=1)
        e_oov = torch.logsumexp(s_oov, dim=1)
        e_unk = torch.logsumexp(s_unk, dim=1)
        m_in = 4.0
        m_out = margen_ood
        l_e_id = F.relu(m_in - e_id).pow(2).mean()
        l_e_oov = F.relu(e_oov - m_out).pow(2).mean()
        l_e_unk = F.relu(e_unk - m_out).pow(2).mean()
        kl_oov = -F.log_softmax(s_oov, dim=1).mean()
        kl_unk = -F.log_softmax(s_unk, dim=1).mean()
        total = (
            l_ce
            + 0.15 * l_e_id
            + peso_oov * (0.15 * l_e_oov + peso_kl * kl_oov)
            + peso_unk * (0.15 * l_e_unk + peso_kl * kl_unk)
        )
        if s_mix is not None and peso_mix > 0:
            total = total + peso_mix * 0.15 * F.relu(torch.logsumexp(s_mix, dim=1) - (m_out + 0.5)).pow(2).mean()
        return total, {
            "ce": float(l_ce.item()),
            "e_id": float(e_id.mean().item()),
            "e_oov": float(e_oov.mean().item()),
            "e_unk": float(e_unk.mean().item()),
        }

    if tipo == "cosface_oe":
        # Margen aditivo sobre el logit objetivo (estilo CosFace) + supresión explícita de max-logit OOD.
        s_margen = s_id.clone()
        s_margen.scatter_add_(1, y_id[:, None], torch.full((len(y_id), 1), -margen_cosface))
        l_ce = F.cross_entropy(s_margen, y_id, label_smoothing=label_smoothing)

        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        l_pos = F.softplus(2.5 - pos).mean()
        top3_oov = torch.topk(s_oov, k=3, dim=1).values
        top3_unk = torch.topk(s_unk, k=3, dim=1).values
        l_oov = F.softplus(top3_oov[:, 0] - margen_ood).mean() + 0.5 * F.softplus(top3_oov - margen_ood).mean()
        l_unk = F.softplus(top3_unk[:, 0] - margen_ood).mean() + 0.5 * F.softplus(top3_unk - margen_ood).mean()
        if peso_kl > 0:
            l_oov = l_oov + peso_kl * (-F.log_softmax(s_oov, dim=1).mean())
            l_unk = l_unk + peso_kl * (-F.log_softmax(s_unk, dim=1).mean())
        total = l_ce + 0.8 * l_pos + peso_oov * l_oov + peso_unk * l_unk
        if s_mix is not None and peso_mix > 0:
            total = total + peso_mix * F.softplus(s_mix.max(dim=1).values - (margen_ood + 0.5)).mean()
        return total, {
            "ce": float(l_ce.item()),
            "pos": float(pos.mean().item()),
            "oov": float(l_oov.item()),
            "unk": float(l_unk.item()),
        }

    if tipo == "focal_hinge_oe":
        # Enfoque láser en confusiones ID-ID y outliers con puntuación alta (cero gradiente en outliers ya rechazados).
        l_ce = F.cross_entropy(s_id, y_id, label_smoothing=label_smoothing)
        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        mascara_neg = torch.ones_like(s_id, dtype=torch.bool)
        mascara_neg.scatter_(1, y_id[:, None], False)
        s_neg_id = s_id.masked_fill(~mascara_neg, -1e9)
        top_neg_id = s_neg_id.max(dim=1).values
        # Margen positivo fuerte en la clase correcta y margen negativo cuadrático en la 2.ª clase.
        l_id_margen = F.softplus(2.5 - pos).mean() + 0.5 * F.relu(top_neg_id - 0.0).pow(2).mean()

        def hinge_duro(s_out: torch.Tensor) -> torch.Tensor:
            top1 = s_out.max(dim=1).values
            exceso_top1 = F.relu(top1 - margen_ood)
            exceso_todo = F.relu(s_out - margen_ood)
            termino = (
                exceso_top1.pow(2).mean()
                + 0.35 * exceso_top1.pow(3).mean()
                + 0.40 * exceso_todo.pow(2).sum(dim=1).mean()
            )
            if peso_kl > 0:
                termino = termino + peso_kl * (-F.log_softmax(s_out, dim=1).mean())
            return termino

        l_oov = hinge_duro(s_oov)
        l_unk = hinge_duro(s_unk)
        total = l_ce + 0.75 * l_id_margen + peso_oov * l_oov + peso_unk * l_unk
        if s_mix is not None and peso_mix > 0:
            l_mix = F.relu(s_mix.max(dim=1).values - (margen_ood + 0.5)).pow(2).mean()
            total = total + peso_mix * l_mix
        return total, {
            "ce": float(l_ce.item()),
            "pos": float(pos.mean().item()),
            "oov": float(l_oov.item()),
            "unk": float(l_unk.item()),
        }

    if tipo == "cosfocal_oe":
        # Combina margen aditivo tipo CosFace en ID (conos más compactos) + penalización focal-hinge en OOD duros.
        s_margen = s_id.clone()
        s_margen.scatter_add_(1, y_id[:, None], torch.full((len(y_id), 1), -margen_cosface))
        l_ce = F.cross_entropy(s_margen, y_id, label_smoothing=label_smoothing)

        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        mascara_neg = torch.ones_like(s_id, dtype=torch.bool)
        mascara_neg.scatter_(1, y_id[:, None], False)
        s_neg_id = s_id.masked_fill(~mascara_neg, -1e9)
        top_neg_id = s_neg_id.max(dim=1).values
        l_id_margen = F.softplus(2.5 - pos).mean() + 0.6 * F.relu(top_neg_id - (-0.2)).pow(2).mean()

        def hinge_duro(s_out: torch.Tensor) -> torch.Tensor:
            top1 = s_out.max(dim=1).values
            exceso_top1 = F.relu(top1 - margen_ood)
            exceso_todo = F.relu(s_out - margen_ood)
            termino = (
                exceso_top1.pow(2).mean()
                + 0.40 * exceso_top1.pow(3).mean()
                + 0.35 * exceso_todo.pow(2).sum(dim=1).mean()
            )
            if peso_kl > 0:
                termino = termino + peso_kl * (-F.log_softmax(s_out, dim=1).mean())
            return termino

        l_oov = hinge_duro(s_oov)
        l_unk = hinge_duro(s_unk)
        total = l_ce + 0.80 * l_id_margen + peso_oov * l_oov + peso_unk * l_unk
        if s_mix is not None and peso_mix > 0:
            l_mix = F.relu(s_mix.max(dim=1).values - (margen_ood + 0.4)).pow(2).mean()
            total = total + peso_mix * l_mix
        return total, {
            "ce": float(l_ce.item()),
            "pos": float(pos.mean().item()),
            "oov": float(l_oov.item()),
            "unk": float(l_unk.item()),
        }

    raise ValueError(f"Tipo de pérdida desconocido: {tipo}")


def ajustar_sesgos_calibracion(
    lc: np.ndarray,
    meta_cal: dict,
    vocabulario: np.ndarray,
    peso_cal: np.ndarray,
    *,
    reg_l2: float = 0.25,
    peso_fp: float = 12.0,
    pasos: int = 250,
    lr: float = 0.05,
) -> np.ndarray:
    """Ajusta un desplazamiento regularizado de sesgos por clase `delta_b` solo sobre `calibracion`.

    Al sumarse a `b` en `cabeza.json` (`b_final = b + delta_b`), conserva el contrato `axiom3-cabeza-1`
    exacto con un único umbral global, reduciendo falsos positivos en clases con cola alta ante desconocidos.
    """
    lc_t = torch.from_numpy(lc.astype(np.float32))
    c = len(vocabulario)
    w_t = torch.from_numpy((peso_cal / peso_cal.mean()).astype(np.float32))
    es_id = torch.from_numpy(meta_cal["estrato"] == 0)
    y_voc = torch.from_numpy(meta_cal["y_voc"])

    # Umbral de referencia (percentil 55 de las puntuaciones ID en calibración)
    tau = float(np.quantile(lc[meta_cal["estrato"] == 0].max(axis=1), 0.45))

    delta_b = torch.zeros(c, requires_grad=True)
    opt = torch.optim.Adam([delta_b], lr=lr)
    for _ in range(pasos):
        s = lc_t + delta_b[None, :]
        # En ID: queremos mantener alta la clase verdadera y suprimir clases incorrectas > tau.
        s_id = s[es_id]
        y_id = y_voc[es_id]
        w_id = w_t[es_id]
        pos = s_id.gather(1, y_id[:, None]).squeeze(1)
        mascara_neg = torch.ones_like(s_id, dtype=torch.bool)
        mascara_neg.scatter_(1, y_id[:, None], False)
        neg_id = s_id.masked_fill(~mascara_neg, -1e9).max(dim=1).values
        l_id = (w_id * F.softplus(tau + 0.4 - pos)).mean() + peso_fp * 0.5 * (
            w_id * F.softplus((neg_id - (tau - 0.3)) * 2.0)
        ).mean()

        # En OOV + desconocidos: suprimir fuertemente cualquier clase que supere tau - 0.3.
        s_ood = s[~es_id]
        w_ood = w_t[~es_id]
        max_ood = s_ood.max(dim=1).values
        l_ood = peso_fp * (w_ood * F.softplus((max_ood - (tau - 0.3)) * 2.0)).mean()

        # Regularización L2 + media cero para no desplazar la escala global.
        l_reg = reg_l2 * (delta_b.pow(2).mean() + 2.0 * delta_b.mean().pow(2))
        perdida = l_id + l_ood + l_reg
        opt.zero_grad()
        perdida.backward()
        opt.step()

    out = delta_b.detach().numpy().astype(np.float32)
    return out - out.mean()


def ajustar_sesgos_calibracion_oof(
    lc: np.ndarray,
    meta_cal: dict,
    vocabulario: np.ndarray,
    peso_cal: np.ndarray,
    *,
    n_pliegues: int = 5,
    reg_l2: float = 0.35,
    peso_fp: float = 12.0,
    semilla: int = 17,
) -> tuple[np.ndarray, np.ndarray]:
    """Ajusta `delta_b` por 5 pliegues agrupados en `calibracion` para obtener `lc_oof` sin sesgo optimista."""
    from calibracion import pliegues

    lc_oof = np.empty_like(lc, dtype=np.float32)
    deltas = []
    desconocidas = meta_cal["estrato"] == 2
    for tr_m, va_m in pliegues(meta_cal["grupo"], n_pliegues, semilla, desconocidas=desconocidas):
        meta_tr = {k: (v[tr_m] if isinstance(v, np.ndarray) and len(v) == len(lc) else v) for k, v in meta_cal.items()}
        db = ajustar_sesgos_calibracion(
            lc[tr_m], meta_tr, vocabulario, peso_cal[tr_m], reg_l2=reg_l2, peso_fp=peso_fp
        )
        lc_oof[va_m] = lc[va_m] + db[None, :]
        deltas.append(db)
    delta_medio = np.mean(deltas, axis=0).astype(np.float32)
    delta_medio -= delta_medio.mean()
    return delta_medio, lc_oof


def mejor_fila(filas: list[dict]) -> dict:
    """Ordena resultados: primero pasa objetivo, luego pasa T1, luego mayor LI cobertura con precisión >= 0.975."""
    def clave(r: dict):
        prec = r["precision"] or 0.0
        li_prec = r["precision_li_conservador"] or 0.0
        li_cob = r["ic95_cobertura_correcta"][0]
        cumple_prec = prec >= OBJETIVO_T3["min_precision"] and li_prec >= OBJETIVO_T3["min_wilson_precision"]
        return (
            1 if r["pasa_objetivo"] else 0,
            1 if cumple_prec else 0,
            1 if r["pasa_criterios_t1"] else 0,
            li_cob if cumple_prec else min(prec, 0.975) + 0.25 * li_cob,
        )

    return max(filas, key=clave)


def principal():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--id", required=True, help="Identificador único del experimento (p. ej. t3-e01)")
    p.add_argument("--cache", default=str(LOCAL / "t3-cache-b8"))
    p.add_argument("--n-congelados-cache", type=int, default=8)
    p.add_argument("--bloques-entrenables", type=int, default=3, choices=[1, 2, 3, 4])
    p.add_argument("--extraccion", default="media_parches", choices=["media_parches", "cls"])
    p.add_argument("--vistas", default="original,espejo")
    p.add_argument(
        "--perdida",
        default="ovr_bce_ce",
        choices=["ovr_bce_ce", "ce_oe_energia", "cosface_oe", "focal_hinge_oe", "cosfocal_oe"],
    )
    p.add_argument("--cabeza-coseno", action="store_true")
    p.add_argument("--pasos", type=int, default=260)
    p.add_argument("--pasos-pulido", type=int, default=40, help="Pasos finales sin patch dropout y LR bajo")
    p.add_argument("--lote-id", type=int, default=32)
    p.add_argument("--lote-oov", type=int, default=16)
    p.add_argument("--lote-unk", type=int, default=16)
    p.add_argument("--lote-mix", type=int, default=0, help="Ejemplos sintéticos Mixup/CutMix-OOD por lote")
    p.add_argument("--cutmix-parches", action="store_true", help="Usa reemplazo espacial de parches (CutMix) en lugar de solo mezcla lineal en --lote-mix")
    p.add_argument("--lr-backbone", type=float, default=1.2e-4)
    p.add_argument("--llrd", type=float, default=0.75, help="Factor de decaimiento de LR por bloque desde la última capa")
    p.add_argument("--lr-cabeza", type=float, default=2.0e-3)
    p.add_argument("--weight-decay", type=float, default=0.05)
    p.add_argument("--peso-l2sp", type=float, default=1e-3)
    p.add_argument("--peso-oov", type=float, default=1.2)
    p.add_argument("--peso-unk", type=float, default=1.6)
    p.add_argument("--peso-mix", type=float, default=0.5)
    p.add_argument("--peso-kl", type=float, default=0.25)
    p.add_argument("--margen-ood", type=float, default=-1.5)
    p.add_argument("--margen-cosface", type=float, default=2.0)
    p.add_argument("--label-smoothing", type=float, default=0.05)
    p.add_argument("--dropout-parches", type=float, default=0.35)
    p.add_argument("--dropout-feat", type=float, default=0.10)
    p.add_argument("--ema", type=float, default=0.985)
    p.add_argument("--sin-lp-init", action="store_true")
    p.add_argument("--sin-refit-final", action="store_true")
    p.add_argument("--solo-ema", action="store_true", help="Evaluar únicamente los pesos EMA cuando --ema > 0")
    p.add_argument("--semilla", type=int, default=17)
    p.add_argument("--hilos", type=int, default=2)
    p.add_argument("--max-segundos", type=int, default=460, help="Pausa y guarda estado tras N segundos (0 = sin límite)")
    p.add_argument("--eval-cada", type=int, default=0, help="Evaluar progreso cada N pasos (0 = solo al final)")
    a = p.parse_args()

    t_inicio = time.monotonic()
    fijar_semilla(a.semilla)
    torch.set_num_threads(a.hilos)

    cache_dir = Path(a.cache)
    filas, vocabulario_lista, excluir = cargar_lote_t2x(permitir_desarrollo_final=False)
    vocabulario = np.array(vocabulario_lista)
    criterios_t1 = leer_json(RAIZ / "fabrica/evaluacion/criterios.json")["T1"]
    plan_f2 = leer_json(ENTRENAMIENTO / "laboratorio/plan-f2.json")

    filas_tr = [f for f in filas if f["particion"] == "entrenamiento"]
    filas_cal = [f for f in filas if f["particion"] == "calibracion"]
    filas_busq = [f for f in filas if f["particion"] == "piloto_maestros"]

    meta_tr = metadatos_filas(filas_tr, vocabulario_lista)
    meta_cal = metadatos_filas(filas_cal, vocabulario_lista)
    meta_busq = metadatos_filas(filas_busq, vocabulario_lista)

    vistas = [v.strip() for v in a.vistas.split(",") if v.strip()]
    caches_tr = [np.load(cache_dir / f"entrenamiento_{v}.npy", mmap_mode="r") for v in vistas]
    cache_cal = np.load(cache_dir / "calibracion_original.npy", mmap_mode="r")
    cache_busq = np.load(cache_dir / "piloto_maestros_original.npy", mmap_mode="r")

    assert len(caches_tr[0]) == len(filas_tr), "Tamaño de caché entrenamiento no coincide"
    assert len(cache_cal) == len(filas_cal), "Tamaño de caché calibración no coincide"
    assert len(cache_busq) == len(filas_busq), "Tamaño de caché búsqueda no coincide"

    backbone, _ = cargar_dinov2s_oficial(con_pesos=True, usar_sdpa=True)
    modelo = ColaDINOv2S(
        backbone,
        n_cache=a.n_congelados_cache,
        n_entrenables=a.bloques_entrenables,
        n_clases=len(vocabulario_lista),
        extraccion=a.extraccion,
        cabeza_coseno=a.cabeza_coseno,
        dropout_parches=a.dropout_parches,
        dropout_caracteristica=a.dropout_feat,
    )

    estado_dir = LOCAL / "t3-estado"
    estado_dir.mkdir(parents=True, exist_ok=True)
    ruta_estado = estado_dir / f"{a.id}.estado.pt"
    reanudando = ruta_estado.is_file()

    # 1. Warm-start LP-FT (con caché de vectores base congelados para reutilizar en toda la búsqueda)
    if not a.sin_lp_init and not reanudando:
        print(f"[{a.id}] Calculando warm-start LP-FT sobre características preentrenadas...", flush=True)
        ruta_lp_vec = cache_dir / f"lp_base_{a.extraccion}_s{a.semilla}.npz"
        if ruta_lp_vec.is_file():
            datos_lp = np.load(ruta_lp_vec)
            idx_lp = datos_lp["idx"]
            x_lp = datos_lp["x"]
        else:
            rng_lp = np.random.default_rng(a.semilla)
            n_lp = min(len(filas_tr), 9000)
            idx_lp = rng_lp.choice(len(filas_tr), size=n_lp, replace=False)
            idx_lp.sort()
            x_lp = extraer_vectores_cola(modelo, caches_tr[0], indices=idx_lp, lote=64)
            np.savez(ruta_lp_vec, idx=idx_lp, x=x_lp)
        meta_lp = {k: (v[idx_lp] if isinstance(v, np.ndarray) and len(v) == len(filas_tr) else v) for k, v in meta_tr.items()}
        w0, b0 = ajustar_cabeza_lp(
            x_lp,
            meta_lp,
            vocabulario,
            pasos=350,
            peso_oov=a.peso_oov,
            peso_unk=a.peso_unk,
            margen_ood=a.margen_ood,
            semilla=a.semilla,
        )
        modelo.inicializar_cabeza(w0, b0)
        print(f"[{a.id}] Cabeza inicializada por LP-FT en {time.monotonic()-t_inicio:.1f} s.", flush=True)

    # Preparar índices y probabilidades de muestreo equilibrado
    idx_id = np.flatnonzero(meta_tr["estrato"] == 0)
    idx_oov = np.flatnonzero(meta_tr["estrato"] == 1)
    idx_unk = np.flatnonzero(meta_tr["estrato"] == 2)
    p_id = pesos_muestreo_equilibrado(meta_tr["clase"][idx_id], meta_tr["grupo"][idx_id])
    p_oov = pesos_muestreo_equilibrado(meta_tr["origen"][idx_oov], meta_tr["grupo"][idx_oov])
    p_unk = pesos_muestreo_equilibrado(meta_tr["origen"][idx_unk], meta_tr["grupo"][idx_unk])

    # Optimizador con tasa diferencial por bloque (layer-wise LR decay suave)
    grupos_opt = []
    n_ent = len(modelo.bloques_entrenables)
    for i, bloque in enumerate(modelo.bloques_entrenables):
        escala_capa = a.llrd ** (n_ent - 1 - i)
        grupos_opt.append(
            {
                "params": list(bloque.parameters()),
                "lr": a.lr_backbone * escala_capa,
                "weight_decay": a.weight_decay,
            }
        )
    grupos_opt.append(
        {"params": list(modelo.norm.parameters()), "lr": a.lr_backbone, "weight_decay": 0.0}
    )
    grupos_opt.append(
        {"params": modelo.parametros_cabeza(), "lr": a.lr_cabeza, "weight_decay": 1e-4}
    )

    total_pasos = a.pasos + a.pasos_pulido
    warmup = max(10, int(round(total_pasos * 0.1)))
    opt = torch.optim.AdamW(grupos_opt)

    def factor_lr(paso: int) -> float:
        if paso < warmup:
            return float(paso + 1) / float(warmup)
        prog = float(paso - warmup) / float(max(1, total_pasos - warmup))
        return 0.05 + 0.95 * 0.5 * (1.0 + math.cos(math.pi * prog))

    sched = torch.optim.lr_scheduler.LambdaLR(opt, factor_lr)

    ema_estado = None
    if a.ema > 0:
        ema_estado = {k: v.detach().clone() for k, v in modelo.state_dict().items()}

    rng = np.random.default_rng(a.semilla + 101)
    historial = []
    paso_inicio = 1
    segundos_previos = 0.0

    if reanudando:
        est = torch.load(ruta_estado, map_location="cpu", weights_only=False)
        modelo.load_state_dict(est["modelo"])
        opt.load_state_dict(est["opt"])
        sched.load_state_dict(est["sched"])
        if ema_estado is not None and est.get("ema") is not None:
            ema_estado = est["ema"]
        rng.bit_generator.state = est["rng_state"]
        historial = est["historial"]
        paso_inicio = int(est["paso"]) + 1
        segundos_previos = float(est.get("segundos_acumulados", 0.0))
        if paso_inicio > a.pasos and a.pasos_pulido > 0:
            modelo.dropout_parches = 0.0
            modelo.dropout_caracteristica = 0.0
        print(f"[{a.id}] Reanudando desde paso {paso_inicio}/{total_pasos} ({segundos_previos/60:.1f} min previas).", flush=True)

    n_vistas = len(caches_tr)

    if paso_inicio <= total_pasos:
        print(
            f"[{a.id}] Entrenamiento: bloques={a.bloques_entrenables}, extraccion={a.extraccion}, "
            f"perdida={a.perdida}, pasos={paso_inicio}..{total_pasos}, vistas={vistas}",
            flush=True,
        )

    for paso in range(paso_inicio, total_pasos + 1):
        # En la fase de pulido, desactivamos dropout de parches para alinear con los 257 tokens de inferencia.
        if paso == a.pasos + 1 and a.pasos_pulido > 0:
            modelo.dropout_parches = 0.0
            modelo.dropout_caracteristica = 0.0
            print(f"[{a.id}] Entrando en fase de pulido ({a.pasos_pulido} pasos, 257 tokens completos).", flush=True)

        modelo.train()
        b_id = rng.choice(idx_id, size=a.lote_id, p=p_id)
        b_oov = rng.choice(idx_oov, size=a.lote_oov, p=p_oov)
        b_unk = rng.choice(idx_unk, size=a.lote_unk, p=p_unk)
        todos_idx = np.concatenate([b_id, b_oov, b_unk])

        # Carga de vistas aumentadas desde memmap fp16.
        lote_np = np.empty((len(todos_idx), 257, 384), dtype=np.float32)
        if n_vistas == 1:
            lote_np[:] = caches_tr[0][todos_idx]
        else:
            v_sel = rng.integers(0, n_vistas, size=len(todos_idx))
            for vi in range(n_vistas):
                m_v = v_sel == vi
                if m_v.any():
                    lote_np[m_v] = caches_tr[vi][todos_idx[m_v]]

        x_lote = torch.from_numpy(lote_np)
        n1 = a.lote_id
        n2 = n1 + a.lote_oov

        # Mixup / CutMix sintético en espacio de tokens: mitad ID+OOD y mitad entre dos clases ID distintas.
        if a.lote_mix > 0:
            m1 = a.lote_mix // 2
            m2 = a.lote_mix - m1
            partes_mix = []
            if m1 > 0:
                i_a = rng.integers(0, n1, size=m1)
                i_b = rng.integers(n1, len(todos_idx), size=m1)
                if a.cutmix_parches:
                    # Reemplazo de 40-60% de los parches espaciales (preserva norma natural de tokens ViT)
                    masc = torch.from_numpy((rng.random((m1, 257, 1)) < rng.uniform(0.40, 0.60, size=(m1, 1, 1))).astype(np.float32))
                    masc[:, 0, :] = 0.5
                    partes_mix.append(masc * x_lote[i_a] + (1.0 - masc) * x_lote[i_b])
                else:
                    lam1 = torch.from_numpy(rng.uniform(0.35, 0.65, size=(m1, 1, 1)).astype(np.float32))
                    partes_mix.append(lam1 * x_lote[i_a] + (1.0 - lam1) * x_lote[i_b])
            if m2 > 0:
                y_lote_id = meta_tr["y_voc"][b_id]
                i_c = rng.integers(0, n1, size=m2)
                i_d = rng.integers(0, n1, size=m2)
                for k_m in range(m2):
                    if y_lote_id[i_c[k_m]] == y_lote_id[i_d[k_m]]:
                        i_d[k_m] = (i_d[k_m] + 1) % n1
                if a.cutmix_parches:
                    masc2 = torch.from_numpy((rng.random((m2, 257, 1)) < rng.uniform(0.45, 0.55, size=(m2, 1, 1))).astype(np.float32))
                    masc2[:, 0, :] = 0.5
                    partes_mix.append(masc2 * x_lote[i_c] + (1.0 - masc2) * x_lote[i_d])
                else:
                    lam2 = torch.from_numpy(rng.uniform(0.40, 0.60, size=(m2, 1, 1)).astype(np.float32))
                    partes_mix.append(lam2 * x_lote[i_c] + (1.0 - lam2) * x_lote[i_d])
            x_in = torch.cat([x_lote, *partes_mix], dim=0)
        else:
            x_in = x_lote

        logits, _ = modelo(x_in)
        s_id = logits[:n1]
        s_oov = logits[n1:n2]
        s_unk = logits[n2:len(todos_idx)]
        s_mix = logits[len(todos_idx):] if a.lote_mix > 0 else None
        y_id = torch.from_numpy(meta_tr["y_voc"][b_id])

        perdida, detalle = calcular_perdida(
            a.perdida,
            s_id,
            y_id,
            s_oov,
            s_unk,
            s_mix,
            peso_oov=a.peso_oov,
            peso_unk=a.peso_unk,
            peso_mix=a.peso_mix,
            peso_kl=a.peso_kl,
            margen_ood=a.margen_ood,
            margen_cosface=a.margen_cosface,
            label_smoothing=a.label_smoothing,
        )
        if a.peso_l2sp > 0:
            l2sp = modelo.perdida_l2sp()
            perdida = perdida + a.peso_l2sp * l2sp
            detalle["l2sp"] = float(l2sp.item())

        opt.zero_grad()
        perdida.backward()
        torch.nn.utils.clip_grad_norm_(
            [p for g in grupos_opt for p in g["params"]], max_norm=2.0
        )
        opt.step()
        sched.step()

        if ema_estado is not None:
            with torch.no_grad():
                dec = a.ema
                for k, v in modelo.state_dict().items():
                    if v.is_floating_point():
                        ema_estado[k].mul_(dec).add_(v, alpha=1.0 - dec)
                    else:
                        ema_estado[k].copy_(v)

        if paso % 20 == 0 or paso == 1 or paso == total_pasos:
            dt = segundos_previos + (time.monotonic() - t_inicio)
            acc_id = float((s_id.argmax(dim=1) == y_id).float().mean().item())
            m_id = float(s_id.max(dim=1).values.mean().item())
            m_oov = float(s_oov.max(dim=1).values.mean().item())
            m_unk = float(s_unk.max(dim=1).values.mean().item())
            info = {
                "paso": paso,
                "perdida": round(float(perdida.item()), 4),
                "acc_id": round(acc_id, 4),
                "smax_id": round(m_id, 3),
                "smax_oov": round(m_oov, 3),
                "smax_unk": round(m_unk, 3),
                "min": round(dt / 60.0, 2),
                **{k: round(v, 4) for k, v in detalle.items()},
            }
            historial.append(info)
            print(f"[{a.id}] {json.dumps(info)}", flush=True)

        guardar_ahora = (paso % 40 == 0) or (
            a.max_segundos > 0 and (time.monotonic() - t_inicio) >= a.max_segundos and paso < total_pasos
        )
        if guardar_ahora:
            dt_acum = segundos_previos + (time.monotonic() - t_inicio)
            tmp_est = ruta_estado.with_suffix(".pt.tmp")
            torch.save(
                {
                    "paso": paso,
                    "modelo": modelo.state_dict(),
                    "opt": opt.state_dict(),
                    "sched": sched.state_dict(),
                    "ema": ema_estado,
                    "rng_state": rng.bit_generator.state,
                    "historial": historial,
                    "segundos_acumulados": dt_acum,
                },
                tmp_est,
            )
            tmp_est.replace(ruta_estado)
        if a.max_segundos > 0 and (time.monotonic() - t_inicio) >= a.max_segundos and paso < total_pasos:
            print(
                json.dumps({"completo": False, "id": a.id, "paso": paso, "total_pasos": total_pasos, "min": round(dt_acum / 60.0, 2)}),
                flush=True,
            )
            return

    # Guardar estado al completar todos los pasos antes de evaluar (por si la evaluación se interrumpe)
    if paso_inicio <= total_pasos:
        dt_acum = segundos_previos + (time.monotonic() - t_inicio)
        tmp_est = ruta_estado.with_suffix(".pt.tmp")
        torch.save(
            {
                "paso": total_pasos,
                "modelo": modelo.state_dict(),
                "opt": opt.state_dict(),
                "sched": sched.state_dict(),
                "ema": ema_estado,
                "rng_state": rng.bit_generator.state,
                "historial": historial,
                "segundos_acumulados": dt_acum,
            },
            tmp_est,
        )
        tmp_est.replace(ruta_estado)
        # Si ya consumimos demasiado tiempo en este bloque, pausar antes de evaluar cal+busq+refit.
        if a.max_segundos > 0 and (time.monotonic() - t_inicio) >= max(60, a.max_segundos - 120):
            print(
                json.dumps({"completo": False, "id": a.id, "paso": total_pasos, "fase": "pendiente_evaluacion", "min": round(dt_acum / 60.0, 2)}),
                flush=True,
            )
            return

    # Evaluación en calibración y búsqueda (modelo final y EMA si aplica)
    umbrales = [0.95, 0.96, 0.97, 0.975, 0.978, 0.98, 0.982, 0.985, 0.988, 0.99]
    evaluaciones = []

    if a.solo_ema and ema_estado is not None:
        variantes_peso = [("ema", ema_estado)]
    else:
        variantes_peso = [("final", copy.deepcopy(modelo.state_dict()))]
        if ema_estado is not None:
            variantes_peso.append(("ema", ema_estado))

    mejor_variante = None
    mejor_res = None
    mejor_cabeza_pesos = None

    for nombre_var, estado_var in variantes_peso:
        modelo.load_state_dict(estado_var)
        x_cal = extraer_vectores_cola(modelo, cache_cal, lote=64)
        x_busq = extraer_vectores_cola(modelo, cache_busq, lote=64)

        w_dir, b_dir = modelo.pesos_efectivos_cabeza()
        w_dir_np, b_dir_np = w_dir.detach().numpy(), b_dir.detach().numpy()
        res_dir = evaluar_cabeza_en_busqueda(
            w_dir_np,
            b_dir_np,
            x_cal,
            x_busq,
            meta_cal,
            meta_busq,
            vocabulario,
            criterios_t1,
            umbrales_wilson=umbrales,
            calibradores=["sigmoide"],
            etiqueta_cabeza=f"{nombre_var}_directa",
        )
        evaluaciones.extend(res_dir)
        top_dir = mejor_fila(res_dir)
        print(
            f"[{a.id}] {nombre_var}_directa mejor: obj={top_dir['pasa_objetivo']} "
            f"prec={top_dir['precision']:.4f} (LI={top_dir['precision_li_conservador']:.4f}) "
            f"cob={top_dir['cobertura_correcta']:.4f} (LI={top_dir['ic95_cobertura_correcta'][0]:.4f}) "
            f"auroc={top_dir['auroc']:.4f} ece={top_dir['ece_top1']:.4f}",
            flush=True,
        )

        # Calibración OOF regularizada de sesgos por clase solo en `calibracion` (100% compatible con cabeza.schema.json)
        x_cal_l2 = l2(x_cal)
        x_busq_l2 = l2(x_busq)
        lc_cal = x_cal_l2 @ w_dir_np.T + b_dir_np
        peso_cal = pesos_presentes(
            np.isin(meta_cal["clase"], vocabulario),
            meta_cal["estrato"] == 2,
            MEZCLA_T2X,
        )
        delta_b, lc_oof = ajustar_sesgos_calibracion_oof(
            lc_cal, meta_cal, vocabulario, peso_cal, semilla=a.semilla
        )
        b_adj_np = (b_dir_np + delta_b).astype(np.float32)
        le_adj = x_busq_l2 @ w_dir_np.T + b_adj_np
        w_norm = l2(w_dir_np)
        dc = (x_cal_l2 @ w_norm.T).max(axis=1)
        de = (x_busq_l2 @ w_norm.T).max(axis=1)
        regla_cal = {"puntuacion": "maximo", "calibrador": "sigmoide", "abstencion": "global", "minimo_aceptadas": 10}
        res_adj = []
        for u in umbrales:
            crit = dict(criterios_t1, min_wilson_precision=u)
            politica = ajustar_politica(
                lc_oof, dc, meta_cal["clase"], meta_cal["grupo"], vocabulario, regla_cal, crit, peso_cal
            )
            pred = politica.aplicar(le_adj, de, vocabulario)
            m = medir(
                meta_busq["clase"], meta_busq["grupo"], vocabulario, pred, remuestreos=2000, mezcla=MEZCLA_T2X
            )
            res_adj.append(
                {
                    "cabeza": f"{nombre_var}_sesgos_oof",
                    "calibrador": "sigmoide",
                    "umbral_wilson_cal": u,
                    "umbral_puntuacion": politica.global_,
                    "parametros_calibrador": politica.parametros,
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
        evaluaciones.extend(res_adj)
        top_adj = mejor_fila(res_adj)
        print(
            f"[{a.id}] {nombre_var}_sesgos_oof mejor: obj={top_adj['pasa_objetivo']} "
            f"prec={top_adj['precision']:.4f} (LI={top_adj['precision_li_conservador']:.4f}) "
            f"cob={top_adj['cobertura_correcta']:.4f} (LI={top_adj['ic95_cobertura_correcta'][0]:.4f}) "
            f"auroc={top_adj['auroc']:.4f} ece={top_adj['ece_top1']:.4f}",
            flush=True,
        )

        # Reajuste de cabeza lineal sobre todas las características ajustadas (entrenamiento original)
        candidatos_locales = [
            (top_dir, nombre_var, estado_var, w_dir_np, b_dir_np, b_dir_np, False),
            (top_adj, nombre_var, estado_var, w_dir_np, b_adj_np, b_dir_np, True),
        ]
        if not a.sin_refit_final:
            x_tr_fin = extraer_vectores_cola(modelo, caches_tr[0], lote=64)
            # Refit 1: cabeza OvR-BCE+CE equilibrada
            w_ovr, b_ovr = ajustar_cabeza_lp(
                x_tr_fin,
                meta_tr,
                vocabulario,
                pasos=500,
                lr=0.05,
                peso_oov=a.peso_oov,
                peso_unk=a.peso_unk,
                margen_ood=a.margen_ood,
                semilla=a.semilla,
            )
            res_ovr = evaluar_cabeza_en_busqueda(
                w_ovr,
                b_ovr,
                x_cal,
                x_busq,
                meta_cal,
                meta_busq,
                vocabulario,
                criterios_t1,
                umbrales_wilson=umbrales,
                calibradores=["sigmoide"],
                etiqueta_cabeza=f"{nombre_var}_refit_ovr",
            )
            evaluaciones.extend(res_ovr)
            top_ovr = mejor_fila(res_ovr)
            print(
                f"[{a.id}] {nombre_var}_refit_ovr mejor: obj={top_ovr['pasa_objetivo']} "
                f"prec={top_ovr['precision']:.4f} (LI={top_ovr['precision_li_conservador']:.4f}) "
                f"cob={top_ovr['cobertura_correcta']:.4f} (LI={top_ovr['ic95_cobertura_correcta'][0]:.4f}) "
                f"auroc={top_ovr['auroc']:.4f} ece={top_ovr['ece_top1']:.4f}",
                flush=True,
            )
            candidatos_locales.append((top_ovr, nombre_var, estado_var, w_ovr, b_ovr, b_ovr, False))

            # Refit 2: método «lineal» clásico del laboratorio (ridge + hinge negativos) sobre características ajustadas
            sel = meta_tr["estrato"] == 0
            neg = ~sel
            mod_lin = ajustar(
                "lineal",
                x_tr_fin[sel],
                meta_tr["clase"][sel],
                meta_tr["grupo"][sel],
                a.semilla,
                plan_f2["ajuste"],
                negativos=(x_tr_fin[neg], meta_tr["origen"][neg], meta_tr["grupo"][neg]),
                regla_negativos=plan_f2["negativos_lineal"],
            )
            w_lin = mod_lin.parametros["w"].T  # [C, D]
            b_lin = mod_lin.parametros["b"]    # [C]
            res_lin = evaluar_cabeza_en_busqueda(
                w_lin,
                b_lin,
                x_cal,
                x_busq,
                meta_cal,
                meta_busq,
                vocabulario,
                criterios_t1,
                umbrales_wilson=umbrales,
                calibradores=["sigmoide"],
                etiqueta_cabeza=f"{nombre_var}_refit_lineal",
            )
            evaluaciones.extend(res_lin)
            top_lin = mejor_fila(res_lin)
            print(
                f"[{a.id}] {nombre_var}_refit_lineal mejor: obj={top_lin['pasa_objetivo']} "
                f"prec={top_lin['precision']:.4f} (LI={top_lin['precision_li_conservador']:.4f}) "
                f"cob={top_lin['cobertura_correcta']:.4f} (LI={top_lin['ic95_cobertura_correcta'][0]:.4f}) "
                f"auroc={top_lin['auroc']:.4f} ece={top_lin['ece_top1']:.4f}",
                flush=True,
            )
            candidatos_locales.append((top_lin, nombre_var, estado_var, w_lin, b_lin, b_lin, False))

        for cand in candidatos_locales:
            if mejor_res is None or mejor_fila([mejor_res, cand[0]]) is cand[0]:
                mejor_res = cand[0]
                mejor_variante = (cand[1], cand[2])
                mejor_cabeza_pesos = (cand[3], cand[4], cand[5], cand[6])

    # Guardar checkpoint local de la mejor variante y JSON en salida/t3/busqueda/
    ckpts_dir = LOCAL / "t3-ckpts"
    ckpts_dir.mkdir(parents=True, exist_ok=True)
    modelo.load_state_dict(mejor_variante[1])
    ruta_ckpt = ckpts_dir / f"{a.id}.pt"
    torch.save(
        {
            "id": a.id,
            "variante": mejor_variante[0],
            "n_entrenables": a.bloques_entrenables,
            "extraccion": a.extraccion,
            "vocabulario": vocabulario_lista,
            "cola_backbone": modelo.estado_cola_backbone(),
            "cabeza_w": torch.from_numpy(mejor_cabeza_pesos[0].astype(np.float32)),
            "cabeza_b": torch.from_numpy(mejor_cabeza_pesos[1].astype(np.float32)),
            "cabeza_b_cruda": torch.from_numpy(mejor_cabeza_pesos[2].astype(np.float32)),
            "cabeza_usa_sesgos_oof": bool(mejor_cabeza_pesos[3]),
            "mejor_busqueda": mejor_res,
            "args": vars(a),
        },
        ruta_ckpt,
    )

    duracion_min = (segundos_previos + (time.monotonic() - t_inicio)) / 60.0
    ruta_estado.unlink(missing_ok=True)
    informe = {
        "id": a.id,
        "particion": "piloto_maestros (búsqueda)",
        "mezcla": MEZCLA_T2X,
        "objetivo": OBJETIVO_T3,
        "excluidas_k3": len(excluir),
        "duracion_min": round(duracion_min, 2),
        "config": vars(a),
        "mejor": mejor_res,
        "checkpoint_local": str(ruta_ckpt.relative_to(RAIZ)),
        "historial": historial,
        "resultados": evaluaciones,
    }
    ruta_json = SALIDA_T3 / "busqueda" / f"{a.id}.json"
    escribir_json(ruta_json, informe)
    print(
        f"[{a.id}] Terminado en {duracion_min:.2f} min. Informe: {ruta_json} · "
        f"MEJOR: {mejor_res['cabeza']} obj={mejor_res['pasa_objetivo']} "
        f"prec={mejor_res['precision']:.4f} LI={mejor_res['precision_li_conservador']:.4f} "
        f"cob={mejor_res['cobertura_correcta']:.4f} LI_cob={mejor_res['ic95_cobertura_correcta'][0]:.4f} "
        f"auroc={mejor_res['auroc']:.4f} ece={mejor_res['ece_top1']:.4f}",
        flush=True,
    )


if __name__ == "__main__":
    principal()
