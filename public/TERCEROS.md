# Componentes de terceros

MediaPipe Tasks Vision 0.10.22-rc.20250304 se empaqueta desde npm con una envoltura para poder usar el bundle en un worker clásico y en la página. Distribuido bajo [Apache-2.0](./LICENSE-MediaPipe.txt). [Repositorio](https://github.com/google-ai-edge/mediapipe)

| Archivo | Artefacto | SHA-256 |
| --- | --- | --- |
| `models/detector.tflite` | [EfficientDet-Lite0 INT8 v1](https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite0/int8/1/efficientdet_lite0.tflite) | `0720bf247bd76e6594ea28fa9c6f7c5242be774818997dbbeffc4da460c723bb` |
| `models/embedder.tflite` | [MobileNetV3 Small float32 v1](https://storage.googleapis.com/mediapipe-models/image_embedder/mobilenet_v3_small/float32/1/mobilenet_v3_small.tflite) | `bbbb4c51a55a53905af1daec995ca1aae355046f8839bb8c9f5ce9271394bc40` |

Los pesos redistribuidos conservan sus metadatos y se documentan como Apache-2.0. [Tarjeta de EfficientDet](https://huggingface.co/litert-community/MediaPipe-ObjectDetector-EfficientDet-Lite0), [tarjeta de MobileNet](https://huggingface.co/litert-community/MediaPipe-ImageEmbedder-MobileNet-V3-Small)
