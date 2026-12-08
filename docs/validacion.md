# Validación en dispositivos

## 1. Verificado automáticamente (cada push a `main` en GitHub Actions)

- **`node scripts/axiom3/validar.mjs`:** valida esquemas JSON, taxonomía `objetos.json`, `presupuesto.json`, `hitos.json` y fichas de modelos/datos.
- **`npm run typecheck`:** compilación estricta de TypeScript sin errores.
- **`npm test` (107/107 pruebas unitarias y de integración en verde):**
  - motor de prototipos y paridad numérica exacta Python ↔ TypeScript (incluido `T4 v3` 384D y `SigLIP 2 Q4` 768D);
  - retroalimentación, contradicciones y mejora controlada con rollback real y no destructivo (`RuntimePolicy`);
  - percepción multiobjeto con filtro de reflejos/sombras/sacudidas, Tracker con NMS y profundidad;
  - agente investigador multipaso (14 herramientas), dinámica de flujo (`analyze_flow_dynamics`), informes IA de vídeo (`buildLocalBriefing`, `generateFrontierBriefing` con recorte de marcas temporales fuera de duración, limpieza EXIF y exportación HTML/Markdown);
  - privacidad `Calle agregada` (sin miniaturas ni trayectorias en local, sincronización ni nube);
  - servidor Edge (`handler.js`, `mistral-large-4-0`, esquema `briefing`) con PostgreSQL embebido PGlite y Worker de Cloudflare Edge (`test/cloudflare-edge.test.js`).
- **`node --test legacy/v03/test/*.test.js`:** 12/12 pruebas legado 0.3.
- **E2E con Playwright (`npm run test:e2e`, 50 pruebas activas en verde)** sobre la compilación de producción (`npm run build`), en **Chromium** (iPhone 13 `390×844`, iPad 11" horizontal `1180×820` y escritorio) y **WebKit** (iPhone 13):
  - portada, hojas, teclado, giro iPad horizontal ↔ vertical ↔ Split View sin pérdida de foco ni desbordamiento;
  - bucle completo de aprendizaje y reconocimiento T4 real;
  - flujos completos de producto: vídeo importado persistente en IndexedDB v4 tras recarga, re-análisis de zonas/tramos, comparación sincronizada, liberación y revinculación del vídeo original;
  - fallo #2 `Calle agregada` tras interrupción + transferencia JSON portátil iPhone ↔ iPad;
  - accesibilidad **WCAG 2.2 AA (`@axe-core/playwright`) con 0 infracciones** en estética Apple claro;
  - **auditoría de HUD** ([`test/e2e/hud.spec.ts`](../test/e2e/hud.spec.ts) + [`hud.ts`](../test/e2e/hud.ts)) en iPhone 13, iPad 11" horizontal y WebKit: recorre portada, cámara (simulada), cámara de noche, modo Grabar, grabación en curso, informe de la grabación, Calle agregada sin vídeo, foto, cada hoja y cada pestaña de Investigar, y falla si algún control queda fuera de pantalla, tapado por otra capa, aplastado, con texto recortado, con scroll horizontal interno indebido o con objetivo táctil < 24 px (avisa por debajo de 44 px);
  - arranque y uso sin conexión mediante Service Worker.
- **Verificación real en vivo adicional (`experiments/verificar_salto_frontier.mjs`, ejecutada el 2026-12-08):**
  - descarga en vivo e inferencia real de **SigLIP 2 Q4 (63 MB)** desde Cloudflare Edge con verificación SHA-256 (`girasol · seguro`);
  - importación de vídeo real urbano (`local/commons/videos/trafico_calle_44dfca7f78.webm`, CC BY 4.0) → generación en vivo del informe ejecutivo con **`mistral-large-4-0`** (`0,0165 USD`) → salto tocable al fotograma exacto (`0,17 s`) y grafo ontológico interactivo (25 nodos).

> **Importante:** WebKit en Linux **no** equivale a Safari en iOS/iPadOS. La cámara real, memoria WASM disponible, caché persistente de IndexedDB y ciclo de vida de la PWA solo quedan validados al probar en los dispositivos físicos.

---

## 2. Protocolo físico pendiente en iPad A16 11" horizontal e iPhone 13

Anota versión de iOS/iPadOS, si se ejecuta en Safari o añadida a la pantalla de inicio, batería y temperatura aproximada. En **Ajustes › Opciones avanzadas › Exportar diagnóstico** se genera un JSON sin imágenes ni datos personales con tiempos (p50/p95), capacidades y errores.

| # | Prueba física | Criterio de aceptación |
| --- | --- | --- |
| 1 | Abrir en Safari en iPhone 13 e iPad 11" horizontal, añadir a pantalla de inicio | El icono nuevo del prisma óptico y el tema claro `#f5f5f7` lucen nítidos; arranca en modo avión con SW. |
| 2 | Abrir cámara, permitir acceso y enfocar un objeto enseñado con 5 giros | La retícula sigue fluida en azul óptico; la memoria personal persiste tras bloquear 1 min el teléfono. |
| 3 | Activar **Ajustes › Motor visual local › Alta precisión · SigLIP 2 (63 MB)** | Descarga completa desde `axiom.alvarodesigns34.workers.dev` con progreso visible, sin cierre de pestaña en Safari WebKit iOS; anotar latencia y estabilidad de memoria. |
| 4 | En **iPad 11" horizontal**, abrir **Investigar** y cargar ejemplo o vídeo grabado | Mesa de 3 paneles simultáneos cómoda y fluida; editar zonas con el dedo en `ZoneCanvas` y comparar dos sesiones. |
| 5 | Probar vídeo largo de calle en modo **Calle agregada** y abrir **Informe IA** | `Informe IA` local instantáneo; al pulsar **Elaborar informe con Mistral Large 4** indica claramente «0 fotogramas enviados»; al tocar un hito temporal el reproductor salta al segundo exacto. |
| 6 | Probar **Grafo ontológico** y **Exportar HTML / PDF** | Filtrado fluido por entidades y descarga/impresión limpia del informe en Safari iPad/iPhone. |
| 7 | Probar **Medir (Laboratorio)**: calibración con folio A4 y péndulo/coche real + cronómetro | Comparar la medida reportada (±2σ) frente a cronómetro/regla reales para calibrar el primer estudio físico externo. |
| 8 | Probar **Transferir datos** iPhone → iPad con copia JSON y revinculación | La copia JSON importa sesiones/reglas/CSV sin duplicados y avisa con claridad de los vídeos locales pendientes de revincular. |
| 9 | Exportar diagnóstico tras 10 min de cámara + SigLIP 2 | Guardar p50/p95 de detector, `T4 v3` y `SigLIP 2 Q4` en iPhone 13 e iPad A16 reales. |
| 10 | **Noche real** (calle con farolas o habitación con una lámpara tenue): cámara en Identificar | Aparece «Poca luz», el visor se aclara sin parpadeo y una taza, una botella o una silla se reconocen (o se abstiene con honestidad); anotar cuántos de 10 objetos se reconocen con y sin «Realce con poca luz» (Ajustes). |
| 11 | **Grabar** 1–2 min en modo Personal y detener | Se abre el Informe de la grabación; el vídeo se reproduce y tocar un hito salta al segundo exacto; tamaño del vídeo coherente (~12 MB/min). |
| 12 | **Grabar** en Calle agregada | El contador indica «sin vídeo»; la sesión no tiene vídeo ni miniaturas; solo recuentos agregados. |
| 13 | Informe IA de una grabación (con sesión iniciada) | Mistral recibe 2 fotogramas del vídeo (realzados si era de noche) y el informe muestra «Verificado en tus datos: N %». |
