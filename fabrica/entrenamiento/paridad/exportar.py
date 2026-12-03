"""Exporta el backbone oficial DINOv2-S/14 a ONNX fp32 y q8 de un hilo."""
import argparse
import os
import re
import sys
import tarfile
import tempfile
from pathlib import Path

import numpy as np
import onnx
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plantilla"))
from receta import (
    LOCAL, OPSET, REGISTRO, SALIDA, SEMILLAS, artefacto, axiom3, entorno,
    escribir_json, exigir_ruta, leer_json, sesion_cpu,
)

FUENTE = "7764ea0f912e53c92e82eb78a2a1631e92725fc8"
SHA_FUENTE = "c27dcdaf50e9fb5bbdf2bb529da357716372e19c6afab17d5350f3f0094aed4b"
ENTRADA = "pixel_values"
SALIDA_ONNX = "last_hidden_state"


class Exportable(torch.nn.Module):
    def __init__(self, backbone):
        super().__init__()
        self.backbone = backbone
        # Fija la cuadrícula 16×16 con la interpolación bicúbica oficial en fp32.
        with torch.no_grad():
            vacio = torch.empty(1, 257, 384)
            self.register_buffer("posiciones", backbone.interpolate_pos_encoding(vacio, 224, 224))

    def forward(self, pixeles):
        parches = self.backbone.patch_embed(pixeles)
        tokens = torch.cat((self.backbone.cls_token, parches), dim=1) + self.posiciones
        for bloque in self.backbone.blocks:
            tokens = bloque(tokens)
        return self.backbone.norm(tokens)


def cargar(fuente, temporal, pesos):
    if axiom3.sha256_archivo(fuente) != SHA_FUENTE:
        raise ValueError("El archivo fuente de DINOv2 no coincide con la revisión fijada")
    with tarfile.open(fuente, "r:gz") as archivo:
        archivo.extractall(temporal, filter="data")
    os.environ["XFORMERS_DISABLED"] = "1"
    sys.path.insert(0, str(Path(temporal) / f"dinov2-{FUENTE}"))
    from dinov2.hub.backbones import dinov2_vits14

    modelo = dinov2_vits14(pretrained=False).eval()
    if pesos is not None:
        modelo.load_state_dict(torch.load(pesos, map_location="cpu", weights_only=True), strict=True)
    return modelo


def verificar_pesos(ruta, digest):
    ficha = leer_json(REGISTRO / "codex-dinov2s-oficial-1.0.0.json")
    if not ficha["licencias"]["pesos"]["verificada"]:
        raise PermissionError("Los pesos oficiales deben estar autorizados")
    if not re.fullmatch(r"[a-f0-9]{64}", digest or ""):
        raise ValueError("Indica el SHA-256 de los pesos oficiales obtenidos por HTTPS")
    if not 0 < ruta.stat().st_size <= 120_000_000 or axiom3.sha256_archivo(ruta) != digest:
        raise ValueError("El tamaño o SHA-256 del archivo de pesos es incorrecto")


def comprobar(ruta, muestra, esperado):
    onnx.checker.check_model(str(ruta))
    obtenido = sesion_cpu(ruta).run([SALIDA_ONNX], {ENTRADA: muestra.numpy()})[0]
    if obtenido.shape != (1, 257, 384) or not np.isfinite(obtenido).all():
        raise ValueError("La salida ONNX no cumple el contrato del extractor")
    original_cls, obtenido_cls = esperado[0, 0], obtenido[0, 0]
    coseno = float(original_cls @ obtenido_cls / (np.linalg.norm(original_cls) * np.linalg.norm(obtenido_cls)))
    return obtenido, min(1.0, max(-1.0, coseno))


def exportar(fuente, destino, pesos=None, digest=None):
    if pesos is not None:
        verificar_pesos(pesos, digest)
    torch.set_num_threads(1)
    torch.set_num_interop_threads(1)
    torch.manual_seed(SEMILLAS[0])
    destino.mkdir(parents=True, exist_ok=True)
    fp32 = destino / "dinov2s-fp32.onnx"
    q8 = destino / "dinov2s-q8.onnx"

    with tempfile.TemporaryDirectory() as temporal, torch.no_grad():
        backbone = cargar(fuente, temporal, pesos)
        modelo = Exportable(backbone).eval()
        muestra = torch.rand(1, 3, 224, 224)
        original = backbone.forward_features(muestra)
        esperado = torch.cat((original["x_norm_clstoken"][:, None], original["x_norm_patchtokens"]), dim=1)
        torch.testing.assert_close(modelo(muestra), esperado, atol=1e-6, rtol=1e-6)
        torch.onnx.export(
            modelo, (muestra,), str(fp32), input_names=[ENTRADA], output_names=[SALIDA_ONNX],
            opset_version=OPSET, dynamo=False,
        )

    cuantizar(fp32, q8)
    out_fp32, cos_fp32 = comprobar(fp32, muestra, esperado.numpy())
    np.testing.assert_allclose(out_fp32, esperado.numpy(), rtol=0, atol=1e-4)
    _, cos_q8 = comprobar(q8, muestra, esperado.numpy())
    if cos_q8 < 0.95:
        raise ValueError(f"El coseno CLS de q8 frente al backbone es {cos_q8:.6f}, menor que 0,95")
    escribir_json(destino / "exportacion.json", {
        "sellado": False,
        "humo_pesos_aleatorios": pesos is None,
        "origen_commit": FUENTE,
        "checkpoint_sha256": digest,
        "opset": OPSET,
        "coseno_cls_frente_a_pytorch": {"fp32": cos_fp32, "q8": cos_q8},
        "artefactos": [artefacto(fp32, "onnx", "fp32"), artefacto(q8, "onnx", "q8")],
        "entorno": entorno(("torch", "numpy", "onnx", "onnxruntime"), SEMILLAS[:1]),
    })


def cuantizar(fp32, q8):
    cuantizable = fp32.with_name("dinov2s-con-formas.onnx")
    try:
        # El optimizador de ORT suele fusionar LayerNorm y GELU. Aquí solo inferimos
        # formas para mantener el grafo portable entre runtimes.
        onnx.shape_inference.infer_shapes_path(str(fp32), str(cuantizable))
        quantize_dynamic(
            str(cuantizable), str(q8), weight_type=QuantType.QUInt8,
            op_types_to_quantize=["MatMul"], per_channel=True,
            extra_options={"MatMulConstBOnly": True},
        )
    finally:
        cuantizable.unlink(missing_ok=True)
    modelo = onnx.load(q8, load_external_data=False)
    if not any(nodo.op_type == "MatMulInteger" for nodo in modelo.graph.node):
        raise ValueError("La salida q8 no contiene ninguna multiplicación entera")


if __name__ == "__main__":
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("fuente", type=lambda ruta: exigir_ruta(ruta, LOCAL))
    analizador.add_argument("salida", type=lambda ruta: exigir_ruta(ruta, SALIDA))
    modalidad = analizador.add_mutually_exclusive_group(required=True)
    modalidad.add_argument("--humo", action="store_true", help="pesos inicializados, solo verifica la receta")
    modalidad.add_argument("--pesos", type=lambda ruta: exigir_ruta(ruta, LOCAL))
    analizador.add_argument("--sha256")
    args = analizador.parse_args()
    exportar(args.fuente, args.salida, args.pesos, args.sha256)
