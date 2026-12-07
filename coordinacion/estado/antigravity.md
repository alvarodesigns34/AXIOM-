# Estado del carril antigravity (Google Antigravity · ejecución autónoma AXIOM)

Rama de fábrica: `axiom3/antigravity` · Publicación autorizada: `main`.

## Estado actual (2026-12-07)

- **Fase 1 (`F2-T3`) COMPLETADA, INTEGRADA Y PUBLICADA EN `main` (GitHub Pages):**
  - App en vivo: `https://alvarodesigns34.github.io/AXIOM-/` (CI `AXIOM` run `47726930153`: `verify` ✓ y `publish` ✓).
  - Prerregistro congelado (`axiom3/antigravity`): `34bf4191576726241c65d057ad934aed2d73ce82` (`docs/axiom3/plan-t3.md`).
  - Entrega F2-T3 (`axiom3/antigravity`): `f664f9398b0055da3d1a331354e535aaeb285aec` (`coordinacion/solicitudes/antigravity-20261206-t3-entrega.md`).
  - Integración y publicación en `main`: `af36f1f20dd634b59fb7a5f057e8f866946a3873` y `0056a4c4f36d3d7c2d0171f95b06d5ec1ddc11d1`.
- **Integrados previos:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1`, `P-S1`, `F2-T1b-D`, `F2-T1d-D`.
- **Relevo a Fase 2 (nuevo chat con GitHub + Supabase + Cloudflare):** ver [`docs/axiom3/relevo-fase2.md`](../../docs/axiom3/relevo-fase2.md).

## Resultado publicado de `F2-T3`

- **Candidato congelado:** `t3-s01-soup-e02-e07` (Model Soup lineal `0,45 × t3-e02-b3-focal + 0,55 × t3-e07-b3-focal-limpio`, últimos 3 bloques `9..11` + `norm`, extracción `media_parches`, `focal_hinge_oe` + KL uniforme + L2-SP + cabeza coseno lineal directa, umbral global `+3,91`).
- **Artefactos publicados en producción (`public/models/`):**
  - `public/models/dinov2s-t3-q8.onnx` (`23 124 481` B, SHA-256 `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849`).
  - `public/models/cabezas/t3-cabeza-t1-1.0.0.json` (`85 515` B, SHA-256 `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff`).
  - `public/models/t3-clases-es.json` (41 categorías en español).
- **Paridad y latencia:**
  - PyTorch ↔ ONNX int8: `coseno_cls_min = 0,999424`, `coseno_media_min = 0,999599` (≥ 0,99).
  - Cabeza Python ↔ ONNX (`dif. max 5,39e-6`) ↔ TypeScript (`src/perception/prior.ts`): `64/64` exactas.
  - Latencia WASM (Chromium 158 + ORT Web 1.31.1, 1 hilo, Linux Xeon): init `843,6 ms`, `p50 = 942,6 ms`, `p90 = 977,2 ms`, estabilidad `0`. **Latencia en iPhone 13: pendiente.**
- **Desarrollo final (medida única, 4 383 filas, 10 000 remuestreos bootstrap, ONNX int8 lote 1):**
  - `precisión = 0,9775` (objetivo ≥ 0,975) · `LI conservador = 0,9661` (≥ 0,95)
  - `cobertura_correcta = 0,4560` · `IC 95 % = [0,4345, 0,4773]` (LI > 0,40)
  - `AUROC = 0,9546` (≥ 0,90) · `ECE top-1 = 0,0216` (≤ 0,03)
  - `rechazo_fuera_vocabulario = 0,9985` · `rechazo_desconocidos = 0,9826`
  - **`pasa_objetivo: true`**, **`pasa_criterios_t1: true`**, gasto: **0 USD**.

## Siguiente sesión (Fase 2)

Se inicia en un nuevo chat con los conectores de **GitHub**, **Supabase** y **Cloudflare** disponibles siguiendo `docs/axiom3/relevo-fase2.md`:
1. Conectar Mistral en Supabase + App (tope ampliado a 1,00 USD autorizado por el propietario).
2. Rediseño UX/UI minimalista e intuitivo.
3. Nueva iteración del modelo de reconocimiento (mayor cobertura, más clases y apoyo de Mistral dentro del tope de 1,00 USD).
4. Mejora del cálculo de velocidad y resto de funciones de la app.
5. Evaluación/uso de Cloudflare donde aporte ventaja real.
