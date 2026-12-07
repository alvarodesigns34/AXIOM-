# Prerregistro del candidato T3 (`F2-T3`)

- **Fecha:** 2026-12-06
- **Agente:** Google Antigravity (`axiom3/antigravity`)
- **Estado de la medición final:** **pendiente** (este commit se publica **antes** de descargar los recortes de `desarrollo` y antes de ejecutar `evaluar_final.py`).
- **Nota de carril:** En `axiom3/antigravity` este prerregistro se compromete en `fabrica/entrenamiento/t3/plan-t3.md` y `coordinacion/solicitudes/antigravity-20261206-plan-t3.md` para cumplir `coordinacion/carriles.json`. En la integración final a `main` se copia intacto a `docs/axiom3/plan-t3.md`.

## 1. Candidato congelado

- **Experimento:** `t3-s01-soup-e02-e07` (Model Soup lineal en espacio de pesos: `0,45 × t3-e02-b3-focal + 0,55 × t3-e07-b3-focal-limpio`, sobre los últimos 3 bloques `9..11` y `norm` de DINOv2-S/14; bloques `0..8` idénticos al checkpoint oficial de Meta).
- **Extracción:** media de los 256 tokens de parche (`1..256`) de `last_hidden_state` (`[1, 257, 384]`).
- **Espacio vectorial:** `t3-dinov2s-q8-media-v1` (independiente de `dinov2s-q8-cls-v1` de producción; la memoria personal del usuario permanece en `dinov2s-q8.onnx`).
- **Cuantización:** `solo-pesos` (48 matrices lineales en int8 por canal con `DequantizeLinear` y cálculo fp32; opset 17; compatible con ONNX Runtime Web 1.31.1 en WASM con un hilo).
- **Cabeza:** lineal pura (`axiom3-cabeza-1`, sin reajuste adicional de sesgos en calibración), 41 clases del vocabulario T2-X, calibrador sigmoide ponderado en `calibracion` (`a = -1,3618238944442291`, `b = 1,332699532663647`), abstención global `max(s) >= 3,91`.
- **Commit del código de exportación:** `ee6307cfedd7ab1731a54c67a12010d8db817509`.

### Huellas SHA-256 congeladas

| Artefacto | Bytes | SHA-256 |
| --- | ---: | --- |
| `dinov2s-t3-q8.onnx` | 23 124 481 | `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849` |
| `dinov2s-t3-fp32.onnx` | 86 606 453 | `2821391275fe95e3d019d2553df6748f55a823afaba4e878ebba4b59280fab88` |
| `cabeza.json` | 85 515 | `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff` |
| `cabeza.onnx` | 63 471 | `c0d4f174791a9107f6316faff96b3c61e97f90dcd5f3a1966c607a1d302ed6fd` |
| `politica.json` | 838 | `9c6680215b7cea73e1ee6c99b36bf585e9727e896f80e0849edf74be06302b56` |

## 2. Paridad y búsqueda verificadas antes de congelar

- **Paridad ONNX int8 vs PyTorch (3 entradas sintéticas + 3 recortes reales de calibración):**
  - `coseno_cls_q8_minimo = 0,999424` (requisito ≥ 0,99)
  - `coseno_media_q8_minimo = 0,999599` (requisito ≥ 0,99)
  - `error_l2_relativo_fp32_max = 6,36 × 10^-6`
- **Paridad de cabeza (64 muestras reales de calibración):**
  - Python vs `cabeza.onnx`: diferencia máxima `5,39 × 10^-6`.
  - Python vs TypeScript (`src/perception/prior.ts` vía `paridad.mjs`): 64/64 exactas en clase, abstención, puntuación y confianza (`atol = 1e-6`).
- **Métricas en búsqueda (`piloto_maestros`, 4 295 filas, excluidas 127 de K3) medidas con `dinov2s-t3-q8.onnx` lote 1 + `cabeza.json`:**
  - `precision = 0,9752` · `precision_li_conservador = 0,9634`
  - `cobertura_correcta = 0,4347` · `IC95 = [0,4148, 0,4536]`
  - `auroc = 0,9428` · `ece_top1 = 0,0258`
  - `rechazo_fuera_vocabulario = 1,0000` · `rechazo_desconocidos = 0,9744` · `n_emitidas = 978`

## 3. Mezcla y criterios fijados para la medición única de `desarrollo` (`desarrollo_final`)

- **Lote:** T2-X certificado (`fabrica/evaluacion/registro-t2x/`), partición `desarrollo` (excluyendo las 127 filas de `exclusiones-k3.json`).
- **Mezcla ponderada (agregada de S2 para las 41 clases):**
  - `vocabulario`: `0,4476`
  - `fuera_vocabulario`: `0,3914`
  - `desconocido`: `0,1610`
- **Remuestreos bootstrap por grupo:** `10 000`.
- **Criterios de objetivo T3 (todos obligatorios para considerar superado el objetivo):**
  - `precision >= 0,975`
  - `precision_li_conservador >= 0,95`
  - `ic95_cobertura_correcta[0] > 0,40`
  - `auroc >= 0,90`
  - `ece_top1 <= 0,03`
- **Criterios T1 v2 mínimos (`fabrica/evaluacion/criterios.json`):**
  - `precision >= 0,95`, `precision_li_conservador >= 0,90`, `ic95_cobertura_correcta[0] > 0,30`, `auroc >= 0,85`, `ece_top1 <= 0,05`.
- **Regla de no reintento:** `desarrollo` se mide **una sola vez** con `fabrica/entrenamiento/t3/evaluar_final.py`. Si no cumple el objetivo T3, se informa con transparencia sin reajustar umbral ni pesos sobre `desarrollo`.
