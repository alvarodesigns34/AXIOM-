# Prerregistro del candidato T3 (`F2-T3`)

- **Para:** Integración / propietario (`main`)
- **Qué:** Prerregistro oficial del candidato congelado `t3-s01-soup-e02-e07` (`dinov2s-t3-q8.onnx` + `cabeza.json`), comprometido **antes** de descargar y medir la partición `desarrollo` (`desarrollo_final`).
- **Por qué:** Cumplir el requisito §2.5 del encargo T3 respetando `coordinacion/carriles.json` en `axiom3/antigravity` (que no permite escribir en `docs/axiom3/` desde la rama de carril). El texto completo coincide con `fabrica/entrenamiento/t3/plan-t3.md`.
- **Bloquea:** La medición única de `desarrollo_final` (autorizada tras este commit).

## Huellas SHA-256 congeladas

- `dinov2s-t3-q8.onnx` (`23 124 481` B): `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849`
- `dinov2s-t3-fp32.onnx` (`86 606 453` B): `2821391275fe95e3d019d2553df6748f55a823afaba4e878ebba4b59280fab88`
- `cabeza.json` (`85 515` B): `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff`
- `cabeza.onnx` (`63 471` B): `c0d4f174791a9107f6316faff96b3c61e97f90dcd5f3a1966c607a1d302ed6fd`
- `politica.json` (`838` B): `9c6680215b7cea73e1ee6c99b36bf585e9727e896f80e0849edf74be06302b56`

## Mezcla y criterios fijados

- Mezcla S2 (41 clases): `vocabulario = 0,4476`, `fuera_vocabulario = 0,3914`, `desconocido = 0,1610`.
- Objetivo T3: `precision >= 0,975`, `precision_li_conservador >= 0,95`, `ic95_cobertura_correcta[0] > 0,40`, `auroc >= 0,90`, `ece_top1 <= 0,03`.
- Criterios T1 v2: `precision >= 0,95`, `precision_li_conservador >= 0,90`, `ic95_cobertura_correcta[0] > 0,30`, `auroc >= 0,85`, `ece_top1 <= 0,05`.
- Política: `max(s) >= 3,91`, sigmoide `a = -1,3618238944442291`, `b = 1,332699532663647`, espacio `t3-dinov2s-q8-media-v1`.
