"""Exporta la torre visual de google/siglip2-base-patch16-224 (Apache-2.0) a ONNX fp32 e int8.

- Fuente primaria verificada en coordinacion/registro/modelos/antigravity-siglip2-base-patch16-224-1.0.0.json
- Revisión fijada: 75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2
- Salida en `local/siglip2/` (ignorado por git):
  - siglip2-b16-vision-fp32.onnx
  - siglip2-b16-vision-q8.onnx (pesos int8 compatibles con ONNX Runtime Web WASM 1 hilo)
  - paridad.json (coseno PyTorch <-> ONNX fp32 <-> ONNX q8 + tamaño y SHA-256)
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
import torch.nn as nn
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModel

RAIZ = Path(__file__).resolve().parents[3]
SALIDA = RAIZ / "local" / "siglip2"
HF_CACHE = RAIZ / "local" / "hf_cache"
REPO_ID = "google/siglip2-base-patch16-224"
REV = "75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2"


class Siglip2VisionWrapper(nn.Module):
    def __init__(self, vision_model: nn.Module) -> None:
        super().__init__()
        self.vision_model = vision_model

    def forward(self, pixel_values: torch.Tensor) -> torch.Tensor:
        out = self.vision_model(pixel_values=pixel_values)
        return out.pooler_output


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cos_sim(a: np.ndarray, b: np.ndarray) -> float:
    a = a.reshape(-1).astype(np.float64)
    b = b.reshape(-1).astype(np.float64)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))


def main() -> None:
    SALIDA.mkdir(parents=True, exist_ok=True)
    HF_CACHE.mkdir(parents=True, exist_ok=True)
    os.environ["HF_HOME"] = str(HF_CACHE)

    fp32_path = SALIDA / "siglip2-b16-vision-fp32.onnx"
    q8_path = SALIDA / "siglip2-b16-vision-q8.onnx"
    paridad_path = SALIDA / "paridad.json"

    t0 = time.monotonic()
    print(f"[siglip2] Cargando {REPO_ID}@{REV[:10]} ...", flush=True)
    model = AutoModel.from_pretrained(REPO_ID, revision=REV, cache_dir=str(HF_CACHE))
    model.eval()
    wrapper = Siglip2VisionWrapper(model.vision_model).eval()

    torch.manual_seed(17)
    x_dummy = torch.randn(1, 3, 224, 224, dtype=torch.float32)

    if not fp32_path.exists():
        print("[siglip2] Exportando torre visual a ONNX fp32 (opset 17) ...", flush=True)
        torch.onnx.export(
            wrapper,
            (x_dummy,),
            str(fp32_path),
            input_names=["pixel_values"],
            output_names=["pooler_output"],
            opset_version=17,
            do_constant_folding=True,
            dynamo=False,
        )

    if not q8_path.exists():
        print("[siglip2] Cuantizando a int8 dinámico (QUInt8) ...", flush=True)
        quantize_dynamic(
            model_input=str(fp32_path),
            model_output=str(q8_path),
            weight_type=QuantType.QUInt8,
        )

    # Verificación de paridad sobre 3 entradas deterministas
    opc = ort.SessionOptions()
    opc.intra_op_num_threads = 1
    opc.inter_op_num_threads = 1
    sess_fp32 = ort.InferenceSession(str(fp32_path), opc, providers=["CPUExecutionProvider"])
    sess_q8 = ort.InferenceSession(str(q8_path), opc, providers=["CPUExecutionProvider"])

    cos_fp32, cos_q8, lat_q8 = [], [], []
    with torch.no_grad():
        for seed in (17, 23, 31):
            torch.manual_seed(seed)
            inp = torch.randn(1, 3, 224, 224, dtype=torch.float32)
            ref = wrapper(inp).numpy()
            out_fp32 = sess_fp32.run(["pooler_output"], {"pixel_values": inp.numpy()})[0]
            ts = time.perf_counter()
            out_q8 = sess_q8.run(["pooler_output"], {"pixel_values": inp.numpy()})[0]
            lat_q8.append((time.perf_counter() - ts) * 1000)
            cos_fp32.append(cos_sim(ref, out_fp32))
            cos_q8.append(cos_sim(ref, out_q8))

    report = {
        "modelo": REPO_ID,
        "revision": REV,
        "licencia": "Apache-2.0",
        "dimension": int(out_q8.shape[-1]),
        "preprocesado": {
            "tamano": 224,
            "media": [0.5, 0.5, 0.5],
            "desviacion": [0.5, 0.5, 0.5],
        },
        "fp32_bytes": fp32_path.stat().st_size,
        "q8_bytes": q8_path.stat().st_size,
        "q8_sha256": sha256_file(q8_path),
        "coseno_min_fp32": round(min(cos_fp32), 6),
        "coseno_min_q8": round(min(cos_q8), 6),
        "latencia_cpu_1hilo_ms_q8": round(float(np.median(lat_q8)), 1),
        "tiempo_total_s": round(time.monotonic() - t0, 1),
    }
    paridad_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
