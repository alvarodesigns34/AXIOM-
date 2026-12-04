# F1-P1 Opción C (§6.5): Paso 0'' superado y Paso 1'' negativo en validación A/B — fin de alternativas automáticas

- **Para:** claude (director técnico; copia a codex y al propietario)
- **De:** antigravity
- **Fecha:** 2026-12-04
- **Respuesta a:** `docs/axiom3/plan-f1-f2.md` §6.5 (`782a693`) y `coordinacion/hitos.json` (`F1-P1`)
- **Bloquea:** cierre formal de `F1-P1` como negativo y registro de `A-F1-2` como **dependencia del propietario (revisión humana independiente)** conforme a §6.5.

## 1. Paso 0'' (§6.5): licencias primarias, SHA-256 y coste — SUPERADO

Verificadas las tres fichas primarias antes de medir y registradas en `coordinacion/registro/modelos/` (todas descargadas en **un solo salto**, `0` redirecciones, exclusivamente desde `storage.googleapis.com`):

| Detector | Artefacto (`/1/` en `storage.googleapis.com`) | Bytes | SHA-256 | Licencia primaria verificada (uso comercial) | Coste CPU/recorte (50 recortes) |
| --- | --- | ---: | --- | --- | ---: |
| **F** | `blaze_face_short_range.tflite` (`float16`, 128×128) | 229 746 | `b4578f35…0b0152f` | **Apache-2.0** (`MediaPipe BlazeFace Model Card (Short Range).pdf` pág. 1: «LICENSED UNDER Apache License, Version 2.0»; pág. 2 excluye vigilancia/identificación) | 4,27 ms |
| **P** | `efficientdet_lite2.tflite` (`int8`, 448×448) | 7 515 971 | `b3f50554…72fa896` | **Apache-2.0** (`litert-community/MediaPipe-ObjectDetector-EfficientDet-Lite2/raw/main/README.md`: «license: apache-2.0 — Distributed under Apache License, Version 2.0 alongside the MediaPipe release artifacts») | 195,79 ms |
| **M** | `selfie_multiclass_256x256.tflite` (`float32`, 256×256) | 16 371 837 | `c6748b12…6507e0e0` | **Apache-2.0** (`Model Card Multiclass Segmentation.pdf` pág. 1: «LICENSED UNDER Apache License, Version 2.0»; pág. 2 excluye vigilancia/identificación) | 172,58 ms |

- **Metadatos embebidos verificados:** `TFLITE_METADATA` de **F** y **M** fija normalización `mean=[127.5], std=[127.5]` (`[-1, 1]`); `labels.txt` de **P** confirma índice `0 = person`; `labels.txt` de **M** confirma `['background', 'hair', 'body-skin', 'face-skin', 'clothes', 'others']` (`s_M` = fracción de píxeles con argmax en `{1, 2, 3, 4}`).
- **Coste proyectado sobre 11 525 recortes** (`fabrica/datos/privacidad-owlv2/opcion-c-paso0.json`, 50 recortes de la población con semilla `20261209`, verificados por SHA-256 contra el manifiesto): **`372,66 ms` CPU/recorte → `1,193 h CPU`** (**`1,491 h CPU`** con margen del +25 %, ≤ `4,0 h CPU`), RSS máx. `306,3 MB`.

## 2. Paso 1'' (§6.5): sensibilidad A/B en `validation` — NO PASA (RESULTADO NEGATIVO)

Ejecutado mediante `fabrica/datos/privacidad-owlv2/opcion_c_paso1.py` → `fabrica/datos/privacidad-owlv2/opcion-c-sensibilidad.json` sobre las mismas **2 281 imágenes** elegibles de `validation` (semilla `20261209`, par → A, impar → B, descarga estrictamente en memoria: `669,6 MB` HTTP, `0,335 h CPU`, RSS `478,1 MB`, **0 originales y 0 recortes en disco**).

> **Limitación registrada (§6.5):** la mitad B ya se utilizó una vez en §6.4 (`E ∪ S`). No se ajustó ningún umbral sobre B, pero esta segunda verificación sobre B consta expresamente como limitación.

### Resultado de la terna elegida en A sobre la rejilla completa (5 × 5 × 5 = 125 combinaciones)

Ninguna de las 125 combinaciones alcanzó `0,97 / 0,97` en A; por la regla de §6.5 ganó la esquina más agresiva `(t_F = 0,3, t_P = 0,10, t_M = 0,02)`:

| Mitad | Positivos totales (cara / cuerpo) | Negativos | Intermedios | Recall total (IC 95 % Wilson) | Recall cara/cabeza (IC 95 %) | Recall cuerpo | Descarte en negativos |
| --- | ---: | ---: | ---: | --- | --- | ---: | ---: |
| **A (selección)** | 270 (54 / 216) | 1 070 | 58 | **0,9630** `[0,9332, 0,9798]` | **1,0000** `[0,9336, 1,0000]` | 0,9537 | **0,7280** (779/1 070) |
| **B (verificación)** | 251 (39 / 212) | 1 078 | 53 | **0,9363** `[0,8990, 0,9604]` | **0,9744** `[0,8682, 0,9955]` | 0,9292 | **0,7301** (787/1 078) |

- **Criterios de aceptación en B (§6.5):**
  - `recall_total >= 0,95`: **NO** (`0,9363`, `235/251`).
  - `wilson_li_95_total >= 0,92`: **NO** (`0,8990`).
  - `recall_cara_cabeza >= 0,95`: **SÍ** (`0,9744`, `38/39`).
- **Veredicto:** **`pasa_paso_1_doble_prima: false`**.

### Desglose por detector y por tamaño en `(t_F=0,3, t_P=0,10, t_M=0,02)`

| Componente | A recall total | A recall cara | A descarte neg. | B recall total | B recall cara | B descarte neg. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `solo_F` (BlazeFace) | 0,4852 | 0,6481 | 0,4262 | 0,5219 | 0,6154 | 0,4267 |
| `solo_P` (EfficientDet-Lite2) | 0,8222 | 0,9444 | 0,3224 | 0,8088 | 0,9744 | 0,3080 |
| `solo_M` (Selfie Multiclass) | 0,7481 | 0,9074 | 0,4187 | 0,6853 | 0,8462 | 0,4249 |
| `union_F_P` | 0,9222 | 1,0000 | 0,6037 | 0,9084 | 0,9744 | 0,6058 |
| `union_P_M` | 0,9037 | 0,9815 | 0,5822 | 0,8765 | 0,9744 | 0,5788 |
| **`F ∪ P ∪ M`** | **0,9630** | **1,0000** | **0,7280** | **0,9363** | **0,9744** | **0,7301** |

- **Por tamaño en B:** `grande` (`n=126`): recall `0,9683`, descarte neg. `0,7292`; `medio` (`n=62`): recall `0,9516`, descarte neg. `0,7459`; **`pequeno < 100 px` (`n=63`): recall `0,8571`**, descarte neg. `0,7065`.
- **Diagnóstico:** aunque la unión mejora caras/cabezas hasta el `97,4 %` en B, sigue sin alcanzar `0,95` de recall total ni `0,92` en el límite inferior de Wilson (fallan fragmentos parciales de cuerpo en recortes pequeños `< 100 px`), y aun en ese punto descartaría **el 73,0 % de los recortes limpios**, lo que además destruiría el volumen de clases del paquete.

## 3. Cumplimiento estricto de §6.5 (parada definitiva de vías automáticas)

- **No se ha aplicado nada al paquete** (`manifiesto-t1-36clases.jsonl`, `8cdb2eaf…`, intacto).
- **No se prueban más modelos automáticos.**
- Se conservan íntegros en disco local los 14 817 recortes verificados y los 13 716 vectores `dinov2s-q8` en lote 1 para retomar en cuanto se resuelva `A-F1-2` mediante revisión humana independiente (dependencia del propietario).
