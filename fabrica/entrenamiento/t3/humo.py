"""Prueba de humo rápida (< 2 min CPU) para la receta T3 con tensores sintéticos.

Verifica sin red y sin datos reales:
1. Carga del backbone DINOv2-S (pesos aleatorios si no está el checkpoint oficial, o reales si existe).
2. Ajuste fino de los últimos 2 bloques con pérdida OvR-BCE + CE + Outlier Exposure + L2-SP.
3. Exportación ONNX fp32 y q8 (solo pesos int8 por canal) con paridad coseno >= 0,99 frente a PyTorch.
4. Exportación de cabeza.json (contrato axiom3-cabeza-1), cabeza.onnx y paridad Python / ONNX / TypeScript.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import torch

from datos_t3 import ENTRENAMIENTO, SALIDA_T3, escribir_json
from entrenar import calcular_perdida, fijar_semilla
from exportar_t3 import (
    exportar_cabeza_contrato,
    muestras_sinteticas,
    verificar_paridad_extractor,
)
from modelo_t3 import ColaDINOv2S, RUTA_FUENTE, cargar_dinov2s_oficial

sys.path.insert(0, str(ENTRENAMIENTO / "plantilla"))
sys.path.insert(0, str(ENTRENAMIENTO / "paridad"))
sys.path.insert(0, str(ENTRENAMIENTO / "laboratorio"))
from calibracion import Politica  # noqa: E402
from exportar import ENTRADA, SALIDA_ONNX, Exportable, cuantizar  # noqa: E402
from receta import OPSET  # noqa: E402


def principal():
    fijar_semilla(17)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)

    if not RUTA_FUENTE.is_file():
        raise FileNotFoundError(f"Falta la fuente fijada de DINOv2: {RUTA_FUENTE}. Ejecuta paridad/obtener.sh")

    backbone, _ = cargar_dinov2s_oficial(con_pesos=False, usar_sdpa=False)
    clases = ["botella", "libro", "taza", "silla"]
    modelo = ColaDINOv2S(
        backbone,
        n_cache=10,
        n_entrenables=2,
        n_clases=len(clases),
        extraccion="media_parches",
        dropout_parches=0.25,
    )
    opt = torch.optim.AdamW(
        [p for p in modelo.parameters() if p.requires_grad], lr=5e-4, weight_decay=0.01
    )

    # 3 pasos sintéticos con ID, OOV y desconocidos
    perdida_inicial = None
    perdida_final = None
    for paso in range(3):
        x_id = torch.randn(4, 257, 384)
        y_id = torch.tensor([0, 1, 2, 3], dtype=torch.long)
        x_oov = torch.randn(2, 257, 384)
        x_unk = torch.randn(2, 257, 384)
        logits, _ = modelo(torch.cat([x_id, x_oov, x_unk], dim=0))
        perdida, _ = calcular_perdida(
            "ovr_bce_ce",
            logits[:4],
            y_id,
            logits[4:6],
            logits[6:],
            None,
            peso_oov=1.0,
            peso_unk=1.0,
            peso_mix=0.0,
            peso_kl=0.2,
            margen_ood=-1.0,
            margen_cosface=1.5,
            label_smoothing=0.05,
        )
        perdida = perdida + 1e-3 * modelo.perdida_l2sp()
        if paso == 0:
            perdida_inicial = float(perdida.item())
        perdida_final = float(perdida.item())
        opt.zero_grad()
        perdida.backward()
        opt.step()

    # Fusionar cola ajustada en el backbone y exportar ONNX fp32 + q8
    estado = backbone.state_dict()
    estado.update(modelo.estado_cola_backbone())
    backbone.load_state_dict(estado, strict=True)
    backbone.eval()

    destino = SALIDA_T3 / "humo"
    destino.mkdir(parents=True, exist_ok=True)
    fp32 = destino / "humo-fp32.onnx"
    q8 = destino / "humo-q8.onnx"
    modelo_exp = Exportable(backbone).eval()
    entradas = muestras_sinteticas()[:2]
    refs = []
    with torch.no_grad():
        for ent in entradas:
            orig = backbone.forward_features(ent)
            esp = torch.cat((orig["x_norm_clstoken"][:, None], orig["x_norm_patchtokens"]), dim=1)
            refs.append(esp.numpy())
        torch.onnx.export(
            modelo_exp,
            (entradas[0],),
            str(fp32),
            input_names=[ENTRADA],
            output_names=[SALIDA_ONNX],
            opset_version=OPSET,
            dynamo=False,
        )
    capas_q8 = cuantizar(fp32, q8, "solo-pesos")
    par_q8 = verificar_paridad_extractor(q8, entradas, refs)
    cos_cls = min(r["coseno_cls"] for r in par_q8)
    cos_med = min(r["coseno_media"] for r in par_q8)
    if min(cos_cls, cos_med) < 0.99:
        raise ValueError(f"Paridad humo q8 insuficiente: cls={cos_cls:.6f}, media={cos_med:.6f}")

    w_eff, b_eff = modelo.pesos_efectivos_cabeza()
    pol = Politica("maximo", "sigmoide", {"a": -0.5, "b": 1.2}, 0.0, None)
    muestras_v = np.stack([r[0, 1:].mean(axis=0) for r in refs], axis=0).astype(np.float32)
    info_cab = exportar_cabeza_contrato(
        destino,
        w_eff.detach().numpy(),
        b_eff.detach().numpy(),
        clases,
        pol,
        muestras_v,
        id_cabeza="t3-humo",
        version_cabeza="0.1.0",
        espacio="t3-humo-media-v1",
        extractor_clave="t3-dinov2s-q8@0.1.0",
        commit="0000000",
    )

    metricas = {
        "proyecciones_q8": capas_q8,
        "coseno_cls_q8_minimo": round(cos_cls, 6),
        "coseno_media_q8_minimo": round(cos_med, 6),
        "paridad_cabeza_filas": info_cab["paridad_filas"],
        "perdida_finita": 1.0 if np.isfinite(perdida_final) else 0.0,
    }
    escribir_json(
        destino / "humo.json",
        {
            "sellado": False,
            "perdida_inicial": perdida_inicial,
            "perdida_final": perdida_final,
            "metricas": metricas,
        },
    )
    print(json.dumps({"metricas": metricas}), flush=True)


if __name__ == "__main__":
    principal()
