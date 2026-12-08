# Estado del trabajo (relevo técnico · 2026-12-08)

> **Documento de entrada para cualquier sesión nueva (sin contexto previo).**  
> **Rama principal y única fuente de producción:** `main` (Etapa 16 por Claude Code sobre `28bd775`).  
> **App publicada:** `https://alvarodesigns34.github.io/AXIOM-/`  
> **Borde Cloudflare en vivo:** `https://axiom.alvarodesigns34.workers.dev/`

---

## 0. Etapa 16 (Claude Code, 2026-12-08): estética, HUD, Grabar, noche e inteligencia verificada

- **Visor estilo Cámara de iOS:** selector **Identificar · Grabar · Medir**, disparador contextual, contador de grabación e interruptor Personal/Agregado; tipografía del sistema, paleta agrupada de iOS y controles de 44 px.
- **Modo Grabar:** graba el vídeo real (solo modo personal, solo en el dispositivo), lo enlaza a la sesión y al detener abre el Informe de esa grabación. En Calle agregada nunca se guarda vídeo.
- **Poca luz:** realce nocturno automático (`src/perception/lowlight.ts`) en detector, reconocimiento, enseñanza, Preguntar, Escena/OCR, análisis de vídeo y fotogramas de informes; aviso «Poca luz» y ajuste para desactivarlo. Resultado de la simulación en [`experiments/resultados/poca-luz-v1.json`](../experiments/resultados/poca-luz-v1.json) (pendiente de medir en hardware real).
- **Inteligencia verificada:** el agente Mistral parte de evidencia local previa (0 USD), verifica cada cifra y cita y corrige en 1 paso si hace falta; los informes IA retiran métricas inventadas, descartan citas a sesiones inexistentes y usan fotogramas nítidos del vídeo grabado.
- **Auditoría de HUD** (`test/e2e/hud.spec.ts`): detectó y se corrigieron 6 fallos reales (portada desplazable en iPhone, pestañas de Investigar aplastadas, barra inferior bajo Medir, carril de iPad desbordado, avisos sobre títulos, Investigar inaccesible desde la cámara).
- **Servidor:** Edge Function `axiom` **v11** (`axiom-edge-3`) desplegada el 2026-12-08 con instrucciones de Mistral mejoradas (poca luz, evidencia previa, cifras literales y corrección del verificador) y los mismos esquemas JSON; verificada en vivo (CORS 204, sin sesión 401, origen ajeno 403). Base de datos y Cloudflare sin cambios; 0 USD gastados en esta etapa.
- **Hallazgo de seguridad resuelto:** el único usuario de Supabase era la cuenta temporal `axiom-pruebas@axiom-test.local`, que seguía con acceso a Mistral (tope propio 0,25 USD, 0,0806 USD gastados) en contra de lo documentado. Con la confirmación del propietario se le retiró el acceso el 2026-12-08 (`external_enabled = false`, sin borrarla). Ese mismo día se generó un **código de alta nuevo de un solo uso** para el correo del propietario (solo se guarda su hash SHA-256 en `axiom_private.config`; intentos a 0). **Pendiente:** que el propietario cree su cuenta en Ajustes › Crear con código; el disparador `axiom_enroll_owner` la inscribe con el tope global de 1,00 USD (0,9194 USD disponibles).

## 1. Dónde estamos hoy (Etapas 1–15 completadas)

Entre el 2026-12-03 y el 2026-12-08, AXIOM evolucionó desde AXIOM 2.0 + fábrica multiagente de modelos hasta una **plataforma experimental de inteligencia visual y de datos** completa para **iPad A16 de 11" en horizontal** e **iPhone 13** ([`docs/axiom3/hoja-de-ruta.md`](axiom3/hoja-de-ruta.md)):

### Lo que ya está construido, probado y publicado en vivo

1. **Identidad visual y rediseño Apple claro minimalista:**
   - Nueva paleta clara HIG (`#f5f5f7` fondo, `#ffffff` tarjetas elevadas, `#0066cc` azul óptico, `--accent-text: #004ea2`, barras translúcidas con desenfoque) en [`src/ui/styles.css`](../src/ui/styles.css).
   - Nuevo logotipo óptico geométrico ([`public/icons/axiom.svg`](../public/icons/axiom.svg), `axiom-512.png`, `axiom-192.png`, `apple-touch-icon.png`, [`AxiomMark`](../src/ui/icons.tsx)).
   - **0 infracciones WCAG 2.2 AA (`axe-core`)** y 0 desbordamiento horizontal en iPhone 13 (`390×844`), iPad 11" horizontal (`1180×820`) y WebKit iPhone.

2. **Mesa de trabajo `Investigar` (`src/ui/InvestigateSheet.tsx`, 3 paneles en iPad horizontal):**
   - **Explorar:** sesiones de cámara o vídeos importados persistentes tras recargar en IndexedDB v4 (`media`, hasta 120 MB) con reproductor cuadro a cuadro (`−0,1 s` / `+0,1 s`), re-análisis de tramos/zonas, **editor táctil de zonas y líneas de cruce** ([`ZoneCanvas.tsx`](../src/ui/ZoneCanvas.tsx)) y gráfica de tendencia con punto de cambio (`CUSUM`).
   - **Informe y grafo (`BriefingPanel.tsx`, `OntologyGraph.tsx`):**
     - Informe local instantáneo (`0 USD`) con dinámica de flujo (`analyzeFlowDynamics`), dirección dominante, ráfagas/congestión (CV), anomalías e hipótesis rivales (`src/intelligence/briefing.ts`).
     - Botón **«Elaborar informe con Mistral Large 4»** (`mode: 'briefing'`): combina métricas locales + hasta 2 fotogramas JPEG con limpieza binaria EXIF/ICC/COM (`cleanJpegSegments`). En **`Calle agregada`** nunca envía imágenes (0 fotogramas garantizados).
     - Citas temporales tocables que saltan al segundo exacto del vídeo, exportación **HTML/PDF** y **Markdown**, y **Grafo Ontológico interactivo** (Escenas, Sesiones, Objetos, Fuentes CSV, Reglas, Hipótesis).
   - **Comparar, Preguntar (14 herramientas + Agente Mistral Large 4), Mediciones (reglas sin código) y Datos (CSV, hipótesis rivales y aprendizaje real con rollback en `RuntimePolicy`).**

3. **Motor visual local dual + filtro multiobjeto de reflejos:**
   - **Rápido (por defecto):** `dinov2s-t3-q8.onnx` (`23,1 MB`, Apache-2.0) + cabeza `t4-cabeza-v3@3.0.0` (90 categorías, 384D).
   - **Alta precisión (selector en Ajustes):** **`SigLIP 2 ViT-B/16 Q4`** (`63,21 MB`, Apache-2.0, **0 bytes en git**, **0 USD**) dividido en `.part0` (`32 MB`) + `.part1` (`31,2 MB`) en Supabase Storage público `models`, servido por Cloudflare Edge (`axiom.alvarodesigns34.workers.dev`) con caché inmutable de 1 año, ensamblado en un buffer con verificación SHA-256 en [`src/perception/models.ts`](../src/perception/models.ts) y cabeza [`t5-siglip2-cabeza-1.0.0.json`](../public/models/cabezas/t5-siglip2-cabeza-1.0.0.json) (768D, 90 clases; **79,3 %** cobertura fuerte, **93,6 %** precisión).
   - Memoria personal del usuario intacta en `dinov2s-q8-cls-v1`.
   - Detector de movimiento resistente a reflejos especulares, sombras y sacudidas (`updateAdaptiveBackground` + `extractMotionBlobs` + `frameShakeScore`, `MOTA 97,0 %` y `0 FP` en benchmark controlado).

4. **Infraestructura nube en vivo (Supabase + Cloudflare + Mistral Large 4):**
   - **Supabase (`waywemumfoperzdxzmxm`):** migración `20261208000001_axiom_v4_frontier_models.sql` aplicada y Edge Function **`axiom` v11** (`supabase/functions/axiom/handler.js`, `axiom-edge-3`, `verify_jwt: false`) desplegada. Enruta **todos los modos** (`identify`, `scene`, `chat`, `investigate`, `agent_step`, `briefing`) a **`mistral-large-4-0`** con `reasoning_effort` (`low`/`medium`) y esquema JSON estricto.
   - **Cloudflare Workers (`axiom`):** [`cloudflare/axiom-edge/worker.js`](../cloudflare/axiom-edge/worker.js) desplegado en `https://axiom.alvarodesigns34.workers.dev/`. Cachea la app, los ONNX locales y las partes de `SigLIP 2 Q4`.

---

## 2. Presupuesto, verificación y seguridad al día de hoy

- **Presupuesto Mistral:** tope acumulado autorizado de **1,00 USD** (`1 000 000` micro-USD en Supabase y `coordinacion/presupuesto.json`). Gasto acumulado real verificado el 2026-12-08: **`0,0806 USD` (`80 630` micro-USD)**; saldo disponible: **`0,9194 USD`**. Resto de servicios estrictamente a **0,00 USD**.
- **Seguridad / limpieza:** lo que se documentó como hecho (cuenta temporal `axiom-pruebas@axiom-test.local` deshabilitada) no se cumplía según la base de datos; se corrigió el 2026-12-08 (`external_enabled = false`). Ver la sección 0.
- **Pruebas automatizadas en verde:**
  - `node scripts/axiom3/validar.mjs` ✓
  - `npm run typecheck` ✓
  - `npm test` → **107/107** ✓
  - `node --test legacy/v03/test/*.test.js` → **12/12** ✓
  - `npm run test:e2e` (Chromium + WebKit) → **50/50 activas** (5 skipped de MediaRecorder en WebKit Linux / variantes cubiertas) ✓
  - Prueba en vivo [`experiments/verificar_salto_frontier.mjs`](../experiments/verificar_salto_frontier.mjs) ✓ (SigLIP 2 Q4 descargado desde Cloudflare Edge + vídeo real de tráfico urbano analizado con `mistral-large-4-0` + salto a cita `0,17 s` + grafo de 25 nodos).

---

## 3. Qué NO está medido ni cerrado todavía (importante no darlo por hecho)

1. **Validación física en hardware real de Apple (iPad A16 11" horizontal e iPhone 13):** la latencia real, consumo de RAM WASM (especialmente **SigLIP 2 Q4** de 63 MB en Safari iOS), estabilidad de cámara prolongada y contraste de **Medir (Laboratorio)** contra cronómetro/regla reales solo se conocen probando en el iPad e iPhone físicos del propietario (checklist en [`docs/validacion.md`](validacion.md)).
2. **Evaluación sellada independiente `S1–S3` de los últimos candidatos de Fase 2 (`t4-cabeza-v3` y `SigLIP 2 Q4`):** se midieron en escenas reales reservadas de Wikimedia/Open Images (`comparativa_candidatos_t5.json`), manteniendo intactos los conjuntos sellados de `fabrica/evaluacion/sellado/`.
3. **Fábrica local de datos (`local/`):** el directorio `local/` (ignorado por git) contiene las fotos/vídeos públicos descargados y pesos intermedios en esta máquina, pero no forma parte del repositorio Git; al trabajar desde un clon limpio, habrá que re-descargar con las recetas de `fabrica/` si se vuelve a entrenar o evaluar.

---

## 4. Nota histórica (diciembre 2026)

El historial detallado de las iteraciones iniciales (AXIOM 1.0, 2.0 y las entregas F0/F1 de los tres carriles) queda preservado en [`docs/axiom3/hoja-de-ruta.md`](axiom3/hoja-de-ruta.md), [`coordinacion/hitos.json`](../coordinacion/hitos.json) y [`coordinacion/estado/claude.md`](../coordinacion/estado/claude.md).
