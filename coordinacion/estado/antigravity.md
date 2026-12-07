# Estado del carril antigravity (Google Antigravity · datos y fábrica T3)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado actual (2026-12-06)

- **Encargo activo:** `F2-T3` — ajuste fino real de los últimos bloques de DINOv2-S/14 con Outlier Exposure sobre el lote certificado T2-X (41 clases, 40 805 filas válidas tras excluir las 127 filas K3), exportación a ONNX int8 + cabeza `axiom3-cabeza-1` + paridad + latencia + prerregistro + medición única de `desarrollo_final`.
- **Autorización del propietario (2026-12-06):** ejecución autónoma completa de Fase 1 (entrenamiento, validación, integración en app y publicación en `main`, 0 USD).
- **Integrados previos:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1`, `P-S1`, `F2-T1b-D`, `F2-T1d-D`.

## Resultado de `F2-T3` — COMPLETADO Y APROBADO EN `desarrollo_final`

- **Candidato congelado:** `t3-s01-soup-e02-e07` (Model Soup lineal `0,45 × t3-e02-b3-focal + 0,55 × t3-e07-b3-focal-limpio`, últimos 3 bloques `9..11` + `norm`, extracción `media_parches`, `focal_hinge_oe` + KL uniforme + L2-SP + cabeza coseno lineal directa, umbral global `+3,91`).
- **Prerregistro comprometido antes de medir `desarrollo`:** commit `34bf419` (`fabrica/entrenamiento/t3/plan-t3.md` y `coordinacion/solicitudes/antigravity-20261206-plan-t3.md`).
- **Exportación ONNX int8 (`solo-pesos`, `23 124 481` B, SHA-256 `df905f94f988…`):**
  - Paridad frente a PyTorch: `coseno_cls_min = 0,999424`, `coseno_media_min = 0,999599` (requisito ≥ 0,99).
  - Paridad cabeza `cabeza.json` (`c9867a73…`): 64/64 exactas Python ↔ ONNX (`dif. max 5,39e-6`) ↔ TypeScript (`src/perception/prior.ts`).
  - Latencia WASM (Chromium 158 + ORT Web 1.31.1, 1 hilo, Linux Xeon): `p50 = 942,6 ms`, `p90 = 977,2 ms`, init `843,6 ms`, estabilidad `0`. Pendiente de medir en iPhone 13.
- **Búsqueda (`piloto_maestros`, 4 295 filas, ONNX int8 lote 1):** `precisión = 0,9752` (`LI = 0,9634`), `cobertura = 0,4347` (`LI = 0,4148`), `AUROC = 0,9428`, `ECE = 0,0258`, `OOV = 1,0000`, `UNK = 0,9744` (`pasa_objetivo: true`).
- **Desarrollo final (medida única, 4 383 filas, 10 000 remuestreos bootstrap, ONNX int8 lote 1):**
  - `precisión = 0,9775` (objetivo ≥ 0,975) · `LI conservador = 0,9661` (≥ 0,95)
  - `cobertura_correcta = 0,4560` · `IC 95 % = [0,4345, 0,4773]` (LI > 0,40)
  - `AUROC = 0,9546` (≥ 0,90) · `ECE top-1 = 0,0216` (≤ 0,03)
  - `rechazo_fuera_vocabulario = 0,9985` · `rechazo_desconocidos = 0,9826`
  - **`pasa_objetivo: true`**, **`pasa_criterios_t1: true`**.

## Listo para integrar

- *(commit actual)* · **F2-T3 completo y aprobado en `desarrollo_final`:** receta completa en `fabrica/entrenamiento/t3/`, resultados en `fabrica/entrenamiento/t3/resultados/`, cabeza y política en `fabrica/entrenamiento/t3/candidato/`, prerregistro `34bf419`, fichas `coordinacion/registro/modelos/antigravity-t3-dinov2s-q8-1.0.0.json` y `antigravity-t3-cabeza-t1-1.0.0.json`, e informe `coordinacion/solicitudes/antigravity-20261206-t3-entrega.md`.
