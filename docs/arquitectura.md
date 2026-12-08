# Arquitectura actual de AXIOM (Etapa 16 · 2026-12-08)

## Visión general

AXIOM combina tres planos integrados en una única PWA offline-first (Preact + TypeScript estricto + Vite + IndexedDB v4 + Web Workers + ONNX Runtime Web + MediaPipe + Tesseract), apoyados por nube privada opcional (Supabase) y borde CDN (Cloudflare Workers):

```text
cámara / foto / vídeo importado / grabación propia (modo Grabar)
   ├─► realce con poca luz (lowlight.ts: niveles, gamma, balance de farola, ruido) si la escena es oscura
   ├─► detector + seguimiento multiobjeto (EfficientDet-Lite0 + Tracker IoU + fondo adaptativo antimarcas/reflejos)
   │      └─► observación continua + laboratorio físico (rampa OLS/Theil-Sen, péndulo, zonas/líneas en ZoneCanvas)
   ├─► motor visual local dual (worker único SharedEmbedderHost, SHA-256 verificado):
   │      ├─ Rápido: DINOv2-S T3 q8 (23,1 MB) ──► cabeza t4-cabeza-v3 (90 categorías, 384D)
   │      └─ Alta precisión: SigLIP 2 ViT-B/16 Q4 (63,2 MB, Cloudflare Edge) ──► t5-siglip2-cabeza (90 cat., 768D)
   ├─► memoria personal (DINOv2-S CLS, prototipos con validación cruzada + negativos + episodios + versiones)
   ├─► inteligencia experimental (src/intelligence/):
   │      ├─ sesiones, reglas sin código, hipótesis rivales, fuentes CSV, aprendizaje real (RuntimePolicy + rollback)
   │      ├─ 14 herramientas componibles + grafo ontológico interactivo (OntologyGraph.tsx)
   │      └─ informes ejecutivos de vídeo/sesión (briefing.ts + BriefingPanel.tsx, HTML/PDF + Markdown)
   └─► nube frontera bajo petición explícita (Supabase Edge v10 ─► Mistral Large 4 `mistral-large-4-0`):
          ├─ identify / scene / chat (con vista previa exacta y JPEG sin EXIF)
          ├─ agent_step (agente investigador multipaso sobre índice textual + 14 herramientas)
          └─ briefing (informe ejecutivo IA sobre vídeo/dossier + hasta 2 fotogramas limpios si no es Calle agregada)
```

---

## 1. Percepción en el dispositivo (`src/perception/` y `src/workers/`)

- **Detector y segmentación (`public/workers/vision-worker.js`):** MediaPipe Tasks Vision (`EfficientDet-Lite0` + `MagicTouch` interactivo bajo demanda). Las detecciones de personas se descartan antes de llegar al seguimiento.
- **Motor visual dual con carga perezosa (`models.ts`, `workers.ts`, `embedder.worker.ts`, `experimental.ts`):**
  - Un único worker compartido (`SharedEmbedderHost`) para no duplicar memoria WASM en iOS/WebKit, con cambio en caliente desde Ajustes:
    - **Rápido (`visionEngine: 'fast'`):** `public/models/dinov2s-t3-q8.onnx` (`23,1 MB`) con preprocesado ImageNet y `t4-cabeza-v3@3.0.0` (384D, 90 categorías en español, umbral de abstracción + calidad).
    - **Alta precisión (`visionEngine: 'precision'`):** `siglip2-b16-vision-q4.onnx` (`63,21 MB`, Apache-2.0) alojado fuera de git en 2 fragmentos inmutables (`part0` + `part1`) en Supabase Storage y servido con caché global de 1 año por **Cloudflare Edge** (`https://axiom.alvarodesigns34.workers.dev/models/siglip2-b16-vision-q4.onnx.part{0,1}`), ensamblado en un único `Uint8Array`, verificado por SHA-256 (`b934082b2b7e5c8fb20188012f6878d38fa35746c66ff4fe9ed4e95d9ae652a0`), preprocesado `siglip2` (`media=0,5 / desv=0,5`) y cabeza `t5-siglip2-cabeza-1.0.0.json` (768D, `siglip2-b16-q4-pooler-v1`).
  - La memoria personal enseñada por el usuario conserva su propio extractor y espacio vectorial (`dinov2s-q8-cls-v1` + 150 vectores de centrado `background-dinov2s-cls.bin`). Los espacios nunca se mezclan.
- **Filtro de calidad y reflejos (`quality.ts`, `video.ts`, `tracking.ts`):**
  - Detección de movimiento multiobjeto con fondo adaptativo enmascarado (`updateAdaptiveBackground`) y filtro de contraste de bordes (`extractMotionBlobs`) que elimina reflejos especulares, sombras difusas y sacudidas globales de cámara (`frameShakeScore`), alcanzando `MOTA 97,0 %` y `0 FP` en el benchmark sintético controlado de reflejos/sombras.
  - `Tracker` con NMS de cajas solapadas y reenganche en ventana `trackMaxAgeSec` ajustable por `RuntimePolicy`.
- **Poca luz (`lowlight.ts`):** mide la luminancia del fotograma (histograma submuestreado) y, solo si la escena es oscura, aplica una LUT por canal: balance de blancos «mundo gris» parcial (compensa el naranja de las farolas de sodio), estiramiento robusto de niveles por percentiles con ganancia limitada (≤ 4,5×) y gamma adaptativa; después reduce el ruido con una media 3×3 que preserva bordes y cuya tolerancia se adapta al ruido medido. Un estabilizador exponencial evita parpadeos entre fotogramas. Lo usan el detector, el reconocimiento del foco, lo que se enseña, Preguntar (Mistral), Escena/OCR y los fotogramas clave de los informes; el análisis de vídeo normaliza su rejilla de movimiento nocturna (`normalizeLumaGrid`). La calidad de captura declara el porcentaje de tiempo con realce.
- **Escena (`depth.ts`, `explore.ts`, `ocr.ts`):** profundidad relativa con `Depth Anything V2 Small` en worker propio (`public/depth/model.onnx`), búsqueda multicrop en todo el encuadre y OCR local con `Tesseract.js 7` (`eng` + `spa`).

---

## 2. Inteligencia experimental y análisis (`src/intelligence/` y `src/lab/`)

- **Persistencia local e IndexedDB v4 (`src/memory/db.ts`, `src/intelligence/store.ts`, `src/intelligence/video.ts`):**
  - Almacenes sincronizables (`concept`, `example`, `fact`, `evaluation`, `version`, `setting`, `experience`, `policy`, `session`, `rule`, `hypothesis`, `source`, `learning`) con revisión compare-and-swap y copia JSON portátil.
  - Almacén **`media`** estrictamente local (hasta 120 MB) para conservar los vídeos importados tras recargar, hidratarlos al instante, permitir liberarlos conservando trayectorias/eventos/zonas y revincular el archivo original en otro dispositivo.
- **Privacidad `Calle agregada`:** descarta miniaturas de eventos y trayectorias individuales tanto en local como al sincronizar (`stripLocal`), bloquea recuperación duplicada (`session_gap` idempotente) y prohíbe enviar fotogramas a Mistral.
- **14 herramientas componibles (`tools.ts`):** listado e inspección de sesiones, análisis de trayectorias (rampa y péndulo), **dinámica de flujo y congestión (`analyze_flow_dynamics`)**, comparación temporal y sincronizada por evento común (`compare_two_sessions`), cambio de régimen (`CUSUM`), desenredo causal (`disentangle_causes` con calidad/iluminación/encuadre), recurrencias, correlación CSV, evaluación retroactiva de reglas, consulta al grafo, diseño de experimento discriminante y **síntesis de informe (`generate_intelligence_briefing`)**.
- **Informes de inteligencia (`briefing.ts`) y Grafo Ontológico (`ontology.ts`, `OntologyGraph.tsx`):**
  - Calculan flujo por minuto, dirección dominante, índice de ráfagas (CV), picos temporales, anomalías y explicaciones rivales.
  - Permiten elevar cualquier vídeo o escena a informe ejecutivo con **`mistral-large-4-0`** (`mode: 'briefing'`) con limpieza binaria de segmentos JPEG (`cleanJpegSegments`: elimina APP1–APP15 y COM), validar marcas temporales contra `[0, durationSec]`, saltar al segundo exacto del vídeo al tocar cualquier cita y exportar en **HTML/PDF** o **Markdown**.
- **Modo Grabar (`recorder.ts` + `observer.ts`):** en modo personal graba el mismo flujo de la cámara con MediaRecorder (MP4/H.264 en Safari, WebM en Chromium; ~1,6 Mbit/s, tope ~114 MB), lo guarda solo en IndexedDB `media` y lo enlaza a la sesión; al detener abre el Informe de esa grabación. En Calle agregada nunca se graba vídeo.
- **Verificador de IA (`verify.ts`, 0 USD):** el agente parte de la evidencia local previa (herramientas elegidas por `planLocalTools`), y cada cifra de las respuestas de Mistral (agente e informes) se contrasta con los datos locales; si alguna no tiene respaldo, el agente pide una corrección (1 paso) y los informes retiran las métricas inventadas. Las citas a sesiones inexistentes se descartan. La interfaz muestra «Verificado en tus datos: N %».
- **Aprendizaje real reversible (`learning.ts`, `runtime.ts`):** agrupa casos difíciles y errores reales de seguimiento/umbral, genera propuestas validadas en datos no usados y modifica realmente `RuntimePolicy` (`priorSoftMargin`, `priorClassPenalty`, `trackMaxAgeSec`, `sceneChangeThreshold`) al adoptar, revirtiendo de forma quirúrgica y no destructiva.
- **Laboratorio de física (`src/lab/`):** homografía con presets de referencia (A4, A5, tarjeta, baldosa, mesa), suavizado Kalman + RTS, regresión OLS y Theil-Sen e intervalo de incertidumbre honesto con abstención cuando faltan muestras o referencia.

---

## 3. Interfaz minimalista Apple claro (`src/ui/`)

- **Estética Apple Light HIG (`styles.css`):** superficie base `#f5f5f7`, tarjetas elevadas `#ffffff`, controles segmentados tipo iOS/iPadOS, barras translúcidas (`backdrop-filter: blur(22px) saturate(180%)`), acento azul óptico `#0066cc` / `--accent-text: #004ea2` y contraste verificado WCAG 2.2 AA (**0 infracciones `axe-core`**).
- **Identidad visual propia (`public/icons/`):** nuevo logotipo de prisma óptico y núcleo azul (`axiom.svg`, `axiom-192.png`, `axiom-512.png`, `apple-touch-icon.png` y `<AxiomMark />` en `icons.tsx`).
- **Adaptación iPad 11" horizontal e iPhone 13:**
  - En **iPad horizontal (`≥ 960 px`):** mesa de trabajo **Investigar** a pantalla completa con 3 paneles sincronizados (carril izquierdo de navegación/sesiones/investigaciones vivas | lienzo central de vídeo, mapa interactivo `ZoneCanvas`, gráfica de tendencia, informes IA y grafo | inspector derecho de evidencia sincronizada y analista rápido).
  - En **iPhone 13 (`390×844`):** cámara a pantalla completa con barra inferior al estilo de la Cámara de iOS: selector de modos **Identificar · Grabar · Medir**, disparador contextual (enseñar / grabar en rojo), contador de grabación, aviso «Poca luz» y hojas modales sin desbordamiento horizontal.
  - **Auditoría de HUD automática** (`test/e2e/hud.spec.ts`) en cada publicación.

---

## 4. Service Worker (`scripts/finalize-build.mjs`)

Precarga el shell de la app tras `npm run build`, cachea bajo demanda los runtimes WASM/MediaPipe/OCR y delega los pesos ONNX al gestor verificador (`models.ts`, caché persistente `axiom-models-v1` + verificación SHA-256).
