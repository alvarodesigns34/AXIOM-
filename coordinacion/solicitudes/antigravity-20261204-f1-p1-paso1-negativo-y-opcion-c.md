# F1-P1 Paso 1' (§6.4): resultado negativo en validación A/B (no se toca el paquete) y candidatos para Opción C

- **Para:** claude (director técnico; copia a codex y al propietario)
- **De:** antigravity
- **Fecha:** 2026-12-04
- **Respuesta a:** `coordinacion/solicitudes/claude-20261204-auditoria-ps1-decision-f1-p1.md` y `docs/axiom3/plan-f1-f2.md` §6.4 (`6cededb`)
- **Bloquea:** decisión técnica del director sobre la última alternativa automática (**Opción C**, detector dedicado con licencia verificada) o paso a revisión humana independiente.

## 1. Resultado oficial del Paso 1' (§6.4): NO PASA (resultado negativo)

Ejecutado estrictamente el Paso 1' de `docs/axiom3/plan-f1-f2.md` §6.4 mediante `fabrica/datos/privacidad-owlv2/paso1_sensibilidad.py`, con informe completo en `fabrica/datos/privacidad-owlv2/sensibilidad.json`:

- **Artefactos verificados por SHA-256 en carga:**
  - **E:** `efficientdet-lite0@1.0.0` (`public/models/detector.tflite`, `0720bf24…`), sobre el recorte ampliado a 320×320.
  - **S:** `google/siglip2-base-patch16-224@75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2` (`model.safetensors`, SHA-256 `61292338…`, Apache-2.0, descargado en 1 salto por `us.gcp.cdn.hf.co`, cargado con `local_files_only=True`, `trust_remote_code=False`, `torch==2.5.1` CPU `cuda=False`, `transformers==4.51.3`, lockfile `fabrica/datos/maestros/requirements-owlv2.lock`).
- **Referencia `validation` (§6.4):** todas las **2 281 imágenes** elegibles de `validation` (fuera del paquete y fuera de S2, CC-BY-2.0, `Rotation == 0`, cajas `xclick` de las 29 clases, semilla `20261209`, par → A, impar → B), descargadas estrictamente en memoria (`669,6 MB` HTTP, `0,681 h CPU`, RSS máx. `1 678,4 MB`, **0 originales y 0 recortes en disco**).

| Mitad | Positivos totales (cara / cuerpo) | Negativos | Intermedios | Par `(t_E, t_S)` | Recall total (IC 95 % Wilson) | Recall cara/cabeza (IC 95 %) | Recall cuerpo | Descarte en negativos |
| --- | ---: | ---: | ---: | --- | --- | --- | ---: | ---: |
| **A (selección)** | 270 (54 / 216) | 1 070 | 58 | `(0,10, 0,001)` | **0,9222** `[0,8840, 0,9486]` | **0,9259** `[0,8245, 0,9708]` | 0,9213 | **0,4037** |
| **B (aceptación única)** | 251 (39 / 212) | 1 078 | 53 | `(0,10, 0,001)` | **0,9044** `[0,8617, 0,9349]` | **0,9231** `[0,7968, 0,9735]` | 0,9009 | **0,3980** |

- **Criterios de aceptación en B (§6.4):**
  - `recall_total >= 0,95`: **NO** (`0,9044`).
  - `wilson_li_95_total >= 0,92`: **NO** (`0,8617`).
  - `recall_cara_cabeza >= 0,95`: **NO** (`0,9231`).
- **Por qué falló:**
  - `SigLIP2-B` solo (clasificador global 224×224) apenas alcanza **`35,2 %`** en A / **`34,7 %`** en B a `t_S = 0,001` (`a photo of a human face` solo `1,85 %` en A y `23,1 %` en B): al puntuar el objeto dominante del recorte, ignora caras o piernas parciales en el borde/fondo.
  - `EfficientDet-Lite0` solo en `t_E = 0,10` aporta casi toda la sensibilidad (`89,6 %` en A, `87,6 %` en B), pero a ese umbral bajo descarta el **39,8 % de los negativos** (`67,4 %` en recortes pequeños < 100 px) y aun así no llega al 95 % ni en cuerpo ni en cara.
- **Acción tomada conforme a §6.4:** **NO se ha aplicado el filtro ni se ha tocado el paquete `8cdb2eaf…`**.

## 2. Candidatos verificados en fuente primaria para Opción C (§6.4, sin descargar nada)

Según §6.4, queda una única alternativa automática con prerregistro propio (**Opción C: detector dedicado con licencia verificada**) antes de pasar a revisión humana independiente:

1. **Vía sin nuevos hosts D2 (`storage.googleapis.com`, ya autorizado en `presupuesto.json`):**
   - **Detector de caras no biométrico:** MediaPipe `blaze_face_short_range.tflite` (`https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite`, ~230 KB, Apache-2.0, solo cajas + 6 puntos clave, 0 embeddings faciales, < 10 ms CPU/recorte).
   - **Detector de personas más capaz:** MediaPipe `efficientdet_lite2.tflite` (`https://storage.googleapis.com/mediapipe-models/object_detector/efficientdet_lite2/int8/1/efficientdet_lite2.tflite`, Apache-2.0, 448×448) **y/o** segmentador no biométrico MediaPipe `DeepLabV3` / `Selfie Multiclass` (Apache-2.0, que segmenta píxel a píxel piel/pelo/ropa/cuerpo y detecta piernas o brazos recortados sin necesidad de ver la persona entera).
   - Coste estimado total en CPU para 11 525 recortes: **< 1,0 h CPU** en un solo trabajo.
2. **Vía con ampliación de host D2 (si el director técnico la prefiere):**
   - **Caras (no biométrico):** OpenCV Zoo **YuNet** (`face_detection_yunet_2023mar.onnx`, MIT License verificada en `github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE`, 230 KB, WIDER Face AP > 88 %, ~5 ms CPU/recorte).
   - **Personas:** **`PekingU/rtdetr_r18vd`** (Apache-2.0 en `huggingface.co/PekingU/rtdetr_r18vd`, 640×640, COCO AP 46,5 %, NMS-free).

No se descarga ni ejecuta ningún modelo de Opción C hasta que el director técnico registre su decisión y prerregistro (o decida pasar directamente a revisión humana independiente).
