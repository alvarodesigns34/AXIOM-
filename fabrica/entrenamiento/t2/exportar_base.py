"""Exporta facebook/dinov2-base a ONNX int8 con la cuantización de C2."""

import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import onnx
import torch
from safetensors.torch import load_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "paridad"))
from exportar import CAPAS_Q8, ENTRADA, FUENTE, SALIDA_ONNX, Exportable, cuantizar, extraer_fuente
from receta import (
    LOCAL, OPSET, RAIZ, REGISTRO, SALIDA, SEMILLAS, artefacto, entorno, escribir_json,
    exigir_ruta, leer_json, sesion_cpu, verificar_archivo,
)

FICHA = REGISTRO / "codex-dinov2b-oficial-1.0.0.json"
FUENTE_LOCAL = LOCAL / f"dinov2-{FUENTE}.tar.gz"
FORMA = (1, 257, 768)


def cargar_pesos(backbone, ruta):
    """Traslada los nombres de Transformers al backbone de Meta y reúne Q, K y V."""
    pesos = load_file(ruta, device="cpu")
    origen = {
        "cls_token": "embeddings.cls_token",
        "mask_token": "embeddings.mask_token",
        "pos_embed": "embeddings.position_embeddings",
    }
    for atributo in ("weight", "bias"):
        origen[f"patch_embed.proj.{atributo}"] = f"embeddings.patch_embeddings.projection.{atributo}"
        origen[f"norm.{atributo}"] = f"layernorm.{atributo}"
    destino = {}
    for i in range(len(backbone.blocks)):
        base = f"encoder.layer.{i}"
        bloque = f"blocks.{i}"
        for atributo in ("weight", "bias"):
            origen[f"{bloque}.attn.proj.{atributo}"] = f"{base}.attention.output.dense.{atributo}"
            for modulo in ("norm1", "norm2", "mlp.fc1", "mlp.fc2"):
                origen[f"{bloque}.{modulo}.{atributo}"] = f"{base}.{modulo}.{atributo}"
            destino[f"{bloque}.attn.qkv.{atributo}"] = torch.cat([
                pesos.pop(f"{base}.attention.attention.{proyeccion}.{atributo}")
                for proyeccion in ("query", "key", "value")
            ])
        for capa in (1, 2):
            origen[f"{bloque}.ls{capa}.gamma"] = f"{base}.layer_scale{capa}.lambda1"
    destino.update((clave, pesos.pop(nombre)) for clave, nombre in origen.items())
    if pesos:
        raise ValueError(f"Tensores del checkpoint sin trasladar: {sorted(pesos)}")
    backbone.load_state_dict(destino, strict=True)


def muestras():
    eje = torch.linspace(0, 1, 224)
    y, x = torch.meshgrid(eje, eje, indexing="ij")
    cuadros = ((x * 8).floor() + (y * 8).floor()).remainder(2) * 0.6
    disco = (((x - 0.6) ** 2 + (y - 0.4) ** 2) < 0.08).float() * 0.6
    media = torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1)
    desviacion = torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1)
    return [(pixeles - media) / desviacion for pixeles in (
        torch.rand(1, 3, 224, 224),
        torch.stack((x, y, (x + y) / 2))[None],
        torch.stack((cuadros + 0.2, disco + 0.1, x / 2 + 0.2))[None],
    )]


def coseno(a, b):
    a, b = a.astype(np.float64), b.astype(np.float64)
    return float(np.clip(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)), -1, 1))


def paridad(ruta, entradas, referencias):
    onnx.checker.check_model(str(ruta))
    sesion = sesion_cpu(ruta)
    filas = []
    for entrada, referencia in zip(entradas, referencias, strict=True):
        resultado, = sesion.run([SALIDA_ONNX], {ENTRADA: entrada.numpy()})
        if resultado.shape != FORMA or not np.isfinite(resultado).all():
            raise ValueError(f"{ruta.name}: salida incompatible con {FORMA}")
        filas.append({
            "error_absoluto_maximo": float(np.max(np.abs(resultado - referencia))),
            "error_l2_relativo": float(np.linalg.norm(resultado - referencia) / np.linalg.norm(referencia)),
            "coseno_cls": coseno(resultado[0, 0], referencia[0, 0]),
            "coseno_media": coseno(resultado[0, 1:].mean(0), referencia[0, 1:].mean(0)),
        })
    return filas


def exportar(destino, humo, modo_q8="solo-pesos"):
    destino = exigir_ruta(destino, SALIDA)
    ficha = leer_json(FICHA)
    checkpoint = ficha["artefactos"][0]
    pesos = exigir_ruta(RAIZ / checkpoint["ruta"], LOCAL)
    if not humo:
        if not all(ficha["licencias"][parte]["verificada"] for parte in ("pesos", "codigo")):
            raise PermissionError("La licencia del modelo debe estar verificada")
        verificar_archivo(pesos, checkpoint)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.manual_seed(SEMILLAS[0])
    destino.mkdir(parents=True, exist_ok=False)
    fp32 = destino / "dinov2b-fp32.onnx"
    q8 = destino / "dinov2b-q8.onnx"
    with tempfile.TemporaryDirectory() as temporal, torch.no_grad():
        extraer_fuente(FUENTE_LOCAL, temporal)
        from dinov2.hub.backbones import dinov2_vitb14

        backbone = dinov2_vitb14(pretrained=False).eval()
        if not humo:
            cargar_pesos(backbone, pesos)
        modelo = Exportable(backbone).eval()
        entradas = muestras()
        referencias = []
        for entrada in entradas:
            original = backbone.forward_features(entrada)
            esperado = torch.cat((original["x_norm_clstoken"][:, None], original["x_norm_patchtokens"]), dim=1)
            torch.testing.assert_close(modelo(entrada), esperado, atol=1e-6, rtol=1e-6)
            referencias.append(esperado.numpy())
        torch.onnx.export(
            modelo, (entradas[0],), str(fp32), input_names=[ENTRADA], output_names=[SALIDA_ONNX],
            opset_version=OPSET, dynamo=False,
        )
        parametros = sum(p.numel() for p in backbone.parameters())
        del modelo, backbone

    capas_q8 = cuantizar(fp32, q8, modo_q8)
    fp32_paridad = paridad(fp32, entradas, referencias)
    q8_paridad = paridad(q8, entradas, referencias)
    metricas = {
        "proyecciones_q8": capas_q8,
        "coseno_cls_q8_minimo": min(fila["coseno_cls"] for fila in q8_paridad),
        "coseno_media_q8_minimo": min(fila["coseno_media"] for fila in q8_paridad),
    }
    escribir_json(destino / "exportacion.json", {
        "sellado": False,
        "humo_pesos_aleatorios": humo,
        "checkpoint_sha256": None if humo else checkpoint["sha256"],
        "codigo_meta_commit": FUENTE,
        "parametros_pytorch": parametros,
        "opset": OPSET,
        "modo_q8": modo_q8,
        "metricas": metricas,
        "paridad": {"fp32": fp32_paridad, "q8": q8_paridad},
        "artefactos": [artefacto(fp32, "onnx", "fp32"), artefacto(q8, "onnx", "q8")],
        "entorno": entorno(("torch", "numpy", "onnx", "onnxruntime", "safetensors"), SEMILLAS[:1]),
    })
    if max(fila["error_l2_relativo"] for fila in fp32_paridad) > 2e-5:
        raise ValueError("El error L2 relativo del tensor ONNX fp32 frente a PyTorch supera 2e-5")
    if min(metricas["coseno_cls_q8_minimo"], metricas["coseno_media_q8_minimo"]) < 0.95:
        raise ValueError("La paridad q8 de CLS o media queda por debajo de un coseno de 0,95")
    print(json.dumps({"metricas": metricas}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("salida", type=Path)
    p.add_argument("--humo", action="store_true", help="Usa pesos inicializados y entradas sintéticas")
    p.add_argument("--q8", choices=CAPAS_Q8, default="solo-pesos")
    args = p.parse_args()
    exportar(args.salida, args.humo, args.q8)
