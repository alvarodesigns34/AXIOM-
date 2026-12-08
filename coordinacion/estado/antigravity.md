# Estado del carril antigravity (Google Antigravity · Fase 1 y Fase 2 AXIOM)

Rama histórica de carril: `axiom3/antigravity` · Publicación en producción: `main`.

## Estado actual (2026-12-08 · Etapa 15 completada y publicada)

- **Fase 2 (Etapas 4–15) COMPLETADA Y PUBLICADA EN `main`:**
  - App en vivo: `https://alvarodesigns34.github.io/AXIOM-/` (commit `b670012`, CI `AXIOM` run `48064433466`: `verify` ✓ y `publish` ✓).
  - Borde Cloudflare en vivo: `https://axiom.alvarodesigns34.workers.dev/` (`worker.js` con caché inmutable para ONNX, incluido `SigLIP 2 Q4` en 2 fragmentos).
  - Backend Supabase en vivo: proyecto `waywemumfoperzdxzmxm`, migración `20261208000001_axiom_v4_frontier_models.sql`, Edge Function `axiom` v10 enrutada a **`mistral-large-4-0`** en los 6 modos (`identify`, `scene`, `chat`, `investigate`, `agent_step`, `briefing`) y bucket `models` público de solo lectura.
- **Resumen del salto de las Etapas 14 y 15:**
  - **Modelos visuales locales:** `t4-cabeza-v3@3.0.0` sobre `dinov2s-t3-q8.onnx` (23,1 MB, activo por defecto, 90 categorías) + **`SigLIP 2 ViT-B/16 Q4`** (`63,21 MB`, Apache-2.0, 0 bytes en git, SHA-256 verificado, servido vía Cloudflare Edge + `t5-siglip2-cabeza-1.0.0.json` 768D; **79,3 %** cobertura fuerte y **93,6 %** precisión en escenas reales).
  - **Reflejos y seguimiento multiobjeto:** filtro de bordes y fondo adaptativo enmascarado (`MOTA 97,0 %`, `0 FP` en benchmark controlado; −87,5 % falsas pistas en vídeo real de sombras).
  - **Plataforma de inteligencia (`Investigar`):** mesa de 3 paneles en iPad 11" horizontal e iPhone 13 sin desbordamiento; vídeo local persistente en IndexedDB v4 (`media`); privacidad `Calle agregada`; 14 herramientas componibles (incluidas `analyze_flow_dynamics` y `generate_intelligence_briefing`); Informes IA de vídeo locales y frontera con `mistral-large-4-0` + citas tocables al segundo exacto + exportación HTML/PDF y Markdown; Grafo Ontológico interactivo (`OntologyGraph.tsx`); ciclo de aprendizaje reversible (`RuntimePolicy` + `ciclo_autonomo.py`).
  - **Estética Apple claro minimalista + nuevo logo:** lienzo `#f5f5f7`, tarjetas `#ffffff`, azul óptico `#0066cc`, nuevo icono prisma óptico (`axiom.svg`/`axiom-512.png`/`apple-touch-icon.png`) y 0 infracciones WCAG 2.2 AA (`axe-core`).
- **Presupuesto y pruebas:** gasto acumulado Mistral verificado de **`0,0806 USD`** sobre tope de `1,00 USD` (`0,9194 USD` disponibles; `0,00 USD` en otros servicios). Cuenta de pruebas desactivada y credenciales temporales eliminadas. Suite verde: `validar.mjs`, `typecheck`, `107/107` unitarias, `12/12` legacy y `50/50` E2E.
- **Relevo de continuidad:** todo el detalle actualizado para continuar en un chat nuevo sin contexto está en [`docs/ESTADO-CLAUDE.md`](../../docs/ESTADO-CLAUDE.md).

---

## Resultado base de Fase 1 (`F2-T3`, `t3-s01-soup-e02-e07`)

- **Qué es:** Model Soup lineal (`0,45 × t3-e02-b3-focal + 0,55 × t3-e07-b3-focal-limpio`) de los últimos 3 bloques de DINOv2-S/14 (`media_parches`, Apache-2.0).
- **Artefacto ONNX:** `public/models/dinov2s-t3-q8.onnx` (`23 124 481` B, SHA-256 `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849`).
- **Desarrollo final (`F2-T3`, 4 383 filas, ONNX int8 lote 1):** precisión **0,9775** (LI **0,9661**), cobertura **0,4560** (IC 95 % `[0,4345, 0,4773]`), AUROC **0,9546**, ECE **0,0216**.
- **Pendiente compartido con Etapa 15:** medición física real en **iPad A16 11"** e **iPhone 13** (ver `docs/validacion.md`).
