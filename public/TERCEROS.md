# Componentes de terceros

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
