# Componentes de terceros

## Reconocimiento en dispositivo (AXIOM 1.0 → 3.0)

| Archivo / Origen | Artefacto | Licencia | SHA-256 |
| --- | --- | --- | --- |
| `models/dinov2s-q8.onnx` (`24 446 700` B) | [DINOv2 ViT-S/14](https://github.com/facebookresearch/dinov2), exportación ONNX cuantizada [`onnx-community/dinov2-small`](https://huggingface.co/onnx-community/dinov2-small) (`onnx/model_quantized.onnx`) | Apache-2.0 | `c179f8f7f592449c4c1bca4cd124a7538021428c5ffb89afde9503935b197efb` |
| `models/dinov2s-t3-q8.onnx` (`23 124 481` B) | Ajuste fino local AXIOM 3.0 (`F2-T3`, Model Soup de los últimos 3 bloques de DINOv2 ViT-S/14 + *outlier exposure*, media de parches) + cabeza `models/cabezas/t4-cabeza-v3-3.0.0.json` (90 categorías, 384D) | Apache-2.0 | `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849` |
| `siglip2-b16-vision-q4.onnx` (`63 211 872` B, fuera de git vía Cloudflare Edge / Supabase Storage `.part0`+`.part1`) | [SigLIP 2 ViT-B/16](https://huggingface.co/google/siglip2-base-patch16-224) (rev. `75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2`), cuantizado a 4 bits (`MatMul4BitsQuantizer`, bloque 32) + cabeza `models/cabezas/t5-siglip2-cabeza-1.0.0.json` (90 categorías, 768D) | Apache-2.0 | `b934082b2b7e5c8fb20188012f6878d38fa35746c66ff4fe9ed4e95d9ae652a0` |
| `models/background-dinov2s-cls.bin` | 150 vectores DINOv2-S (CLS, float32) calculados por AXIOM a partir de fotogramas de [CORe50](https://vlomonaco.github.io/core50/) (sesiones 8, 9 y 11, un fotograma por objeto). Solo se usan para centrar los vectores. | CC BY 4.0 (CORe50, Lomonaco y Maltoni 2017) | `6bd9b5df04355deb3c38bfb3266a6cb2691d5cdde1ca5c35bb3994e14166095f` |

[ONNX Runtime Web](https://github.com/microsoft/onnxruntime) 1.31.1 (MIT) ejecuta DINOv2, SigLIP 2 y la profundidad; su WASM lo empaqueta el build. Avisos en `depth/`.

## Detección, segmentación y extractor de 0.3

MediaPipe Tasks Vision 0.10.22-rc.20250304 se empaqueta desde npm con una envoltura para poder usar el bundle en un worker clásico y en la página. Distribuido bajo [Apache-2.0](./LICENSE-MediaPipe.txt). [Repositorio](https://github.com/google-ai-edge/mediapipe)

| Archivo | Artefacto | SHA-256 |
| --- | --- | --- |
| `models/detector.tflite` | [EfficientDet-Lite0 INT8 v1](https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite) | `0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb` |
| `models/embedder.tflite` | [MobileNetV3 Small float32 v1](https://storage.googleapis.com/mediapipe-models/image_embedder/mobilenet_v3_small/float32/1/mobilenet_v3_small.tflite) | `bbbb4c51a55a53905af1daec995ca1aae355046f8839bb8c9f5ce9271394bc40` |

Los pesos redistribuidos conservan sus metadatos y se documentan como Apache-2.0. [Tarjeta de EfficientDet](https://huggingface.co/litert-community/MediaPipe-ObjectDetector-EfficientDet-Lite0), [tarjeta de MobileNet](https://huggingface.co/litert-community/MediaPipe-ImageEmbedder-MobileNet-V3-Small)

OCR local con [Tesseract.js 7](https://github.com/naptha/tesseract.js) y [tesseract.js-core](https://github.com/naptha/tesseract.js-core), ambos Apache-2.0. Pesos de idioma [tessdata_best/int para Web](https://github.com/naptha/tessdata), empaquetados con sus enlaces de procedencia en los paquetes `@tesseract.js-data/eng` y `@tesseract.js-data/spa`. Licencias de distribución en `ocr/`.

Segmentación interactiva bajo demanda con [MagicTouch v1](https://storage.googleapis.com/mediapipe-models/interactive_segmenter/magic_touch/float32/1/magic_touch.tflite), 6.227.884 bytes, SHA-256 `e24338a717c1b7ad8d159666677ef400babb7f33b8ad60c4d96db4ecf694cd25`. [Uso oficial en MediaPipe](https://developers.google.com/edge/mediapipe/solutions/vision/interactive_segmenter/web_js), [tarjeta MagicTouch del equipo MediaPipe](https://huggingface.co/litert-community/MediaPipe-InteractiveSegmenter-MagicTouch).

La máscara de MagicTouch v1 se solicita con el modelo y los metadatos de selección del paquete MediaPipe legado. Los archivos de licencia del motor se distribuyen en la raíz y los de OCR en su carpeta.

**Profundidad relativa.** [Depth Anything V2 Small](https://github.com/DepthAnything/Depth-Anything-V2), Apache-2.0 para los pesos Small. El [artefacto ONNX cuantizado](https://huggingface.co/onnx-community/depth-anything-v2-small/blob/main/onnx/model_quantized.onnx) se distribuye con ONNX Runtime Web 1.31.1 (MIT), bajo `depth/`.

SHA-256 del ONNX: `fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d`.
