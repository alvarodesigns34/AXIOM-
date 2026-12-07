# AXIOM · Hoja de ruta integrada

Desde el **2026-12-06**, por decisión del propietario, Google Antigravity conduce el proyecto de forma autónoma (Codex y Claude Code ya no participan), publicando por fases verificadas en `main`. El detalle de traspaso para la Fase 2 está en [`docs/axiom3/relevo-fase2.md`](relevo-fase2.md).

- El detalle operativo histórico está en `coordinacion/hitos.json`.
- La evidencia de cada capacidad se declara con los niveles de `gobernanza.md`.

| # | Etapa | Responsables | Sale cuando | Estado (2026-12-07) |
| --- | --- | --- | --- | --- |
| 1 | **Cerrar F1** | antigravity, Claude | Se cumple A-F1-2 con el plan §6.3 y se certifica el manifiesto de T1. | **Hecho.** F1 certificada el 2026-12-04, con el riesgo residual de privacidad aceptado por el propietario (§6.6). |
| 2 | **T1 / T3: entrenar, evaluar e integrar** | antigravity | Hay un candidato con ajuste fino real que supera precisión ≥ 0,975 y cobertura ≥ 0,40 en `desarrollo_final` con ONNX int8 y paridad. | **Hecho y publicado en `main` (`af36f1f`, `0056a4c`).** Tras 9 intentos congelados negativos (T1..T2-X), `F2-T3` (`t3-s01-soup-e02-e07`, ajuste fino de los 3 últimos bloques de DINOv2-S/14 + *outlier exposure*, 41 clases) logró **0,9775 de precisión** (LI 0,9661), **0,4560 de cobertura** (LI 0,4345), AUROC 0,9546 y ECE 0,0216 en `desarrollo_final` (0 USD). |
| 3 | **Percepción real en la app** | antigravity | El modelo T3 está publicado detrás de «Modelos experimentales», con carga perezosa, verificación SHA-256 y memoria personal intacta. | **Publicado en GitHub Pages** (`https://alvarodesigns34.github.io/AXIOM-/`). Pendiente: medición física en iPhone 13 y hacer más visible y útil el salto en la experiencia diaria (Fase 2). |
| 4 | **Mistral conectado (Supabase + App)** | antigravity | `MISTRAL_API_KEY` verificada en Supabase, presupuesto actualizado al tope de **1,00 USD**, consulta real funcionando desde la app y vista previa limpia. | **Hecho y verificado en vivo (2026-12-07).** Migración `axiom_v2_budget_1usd` aplicada (tope global e inicial de 1,00 USD), Edge Function `axiom` v2 desplegada, CORS verificado para GitHub Pages, `MISTRAL_API_KEY` y modelos verificados (`identify` 0,00132 USD, caché 0 USD, `chat` 0,000172 USD; saldo restante 0,9913 USD). |
| 5 | **Rediseño UX/UI minimalista e intuitivo** | antigravity | Interfaz sencilla y clara para el usuario final ocultando la complejidad técnica interna, manteniendo accesibilidad y E2E en verde. | **Hecho y verificado (2026-12-07).** Estética de instrumento óptico, barra superior unificada, visor limpio con sugerencias tocables en 1 toque, chips rápidos en Enseñar y Preguntar, capas avanzadas plegadas en Ajustes/Memoria/Evolución y 0 infracciones axe-core WCAG 2.2 AA. |
| 6 | **Salto de calidad del reconocimiento (v2)** | antigravity | Mayor cobertura y vocabulario, mejora visible en el visor sin tocar la memoria personal y evaluación limpia en `desarrollo`. | **Hecho y verificado (2026-12-07).** Cabeza `t4-cabeza-v2@2.0.0` (90 categorías cotidianas sobre `dinov2s-t3-q8.onnx`, 187 KB, 0 USD extra, paridad Python ↔ TS 64/64 exacta). En `desarrollo` único (917 recortes): **69,27 % de cobertura fuerte** (75,71 % con nivel suave) y **89,21 % top-1** frente al **22,79 %** de T3 en las 90 clases (y 70,12 % frente a 46,34 % en las 41 originales), con **90,94 % de precisión**, **94,00 % de rechazo a desconocidos**, AUROC **0,9101** y ECE **0,0302**. Activado por defecto con carga perezosa (0 MB en portada), votación temporal en vídeo y botón de guardado en 1 toque. |
| 7 | **Cálculo de velocidad y funciones de escena** | antigravity | Calibración y medición de velocidad más robustas e intuitivas, con incertidumbre honesta; mejoras en búsqueda, profundidad y OCR. | **Hecho y verificado (2026-12-07).** Laboratorio de movimiento con presets en 1 toque (A4, A5, tarjeta, baldosa, mesa), deshacer toque en calibración, repetición sin recalibrar verificando anclas de cámara, reenganche de pista en el plano calibrado, telemetría en vivo y resultado en `m/s` + `km/h` manteniendo intacto el criterio P-M1b (IC 95 % y abstención). Escena con cancelación en búsqueda, leyenda visual de profundidad (`Lejos ↔ Cerca`), selector de zona y progreso en OCR y acceso directo a Mistral. |
| 8 | **Infraestructura Cloudflare + plataforma** | antigravity | Origen dedicado, caché global de modelos ONNX y cabeceras de seguridad coherentes con Supabase y GitHub Pages (0 USD). | **Hecho y verificado en vivo (2026-12-07).** Worker `axiom` desplegado en **`https://axiom.alvarodesigns34.workers.dev/`** (`cloudflare/axiom-edge/`, 0 USD): origen aislado sincronizado automáticamente con GitHub Pages, caché global para modelos ONNX (incluido `depth/model.onnx` de 27,3 MB) y assets inmutables, cabeceras de seguridad (`HSTS`, `Permissions-Policy: camera=(self)`, `nosniff`, `DENY`), y CORS verificado (`204`) en Supabase Edge Function `axiom` v4. |
| 9 | **Estabilidad T4 en Safari/WebKit y filtro de sombras** | antigravity | T4 carga en WebKit sin fallo de memoria ni alucinaciones de «gato» en sombras, medido en escenas completas. | **Hecho y publicado (`e529b22`, CI verde Chromium + WebKit).** Un único worker ONNX compartido (ahorra ~150 MB de RAM), descarga sin triple copia con reintento + respaldo Cloudflare Edge + SHA-256, desacoplamiento de timeouts de MediaPipe en WebKit, migración única `settingsVersion: 2`, filtro de etiquetas alucinadas (`quality.ts`) y prueba `experiments/escena_completa.mjs`: **0/3 falsos positivos en sombras** y `taza_s2` reconocida en Chromium (6,0 s) y WebKit (7,1 s). Pendiente: medición física en iPhone 13. |
| 10 | **Plataforma de investigación experimental** | antigravity | Observación autónoma, física multimétodo (rampa y péndulo), preguntas retroactivas con citas, reglas sin código, fusión CSV, hipótesis/predicciones y aprendizaje recurrente con vuelta atrás. | **Hecho y verificado (`407cf08`).** Motor `src/intelligence/` + `src/lab/physics.ts`, IndexedDB v3, migración Supabase `axiom_v3_intelligence` y Edge Function `axiom` v4. |
| 11 | **Auditoría, agente con herramientas y aprendizaje real** | antigravity | Concurrencia T4 corregida, ciclos de aprendizaje que modifican el comportamiento real y revierten con exactitud, 10 herramientas componibles, agente multipaso Mistral v5 y evaluación en escenas nuevas. | **Hecho y verificado (2026-12-07).** Arreglada la carrera en `setPriorEnabled` (`experimental.ts`) y la escala 0..255 de `observer.ts` con filtro de sacudida de cámara (`frameShakeScore`) y modo agregado privado; Tracker con NMS y reenganche tras oclusiones cortas; `RuntimePolicy` real y reversible conectada a T4, Tracker, Observer, reglas y sesiones; 10 herramientas componibles (`tools.ts`), grafo de conocimiento y procedencia (`ontology.ts`), agente multipaso Mistral (`agent.ts` + Edge Function `axiom` v5 `mode: 'agent_step'`), gráficas de tendencia con punto de cambio e incertidumbre explícita. Pendiente: prueba en iPhone 13 físico. |

## Visión del propietario

A largo plazo, AXIOM debe combinar la potencia técnica de una plataforma de inteligencia visual y de datos con una experiencia externa **minimalista, intuitiva y fácil de usar**, con uso **exclusivamente civil**:

- inteligencia visual sobre objetos y escenas;
- integración y análisis de datos estructurados;
- una ontología versionada;
- mejora recursiva medida y auditada.

**Quedan excluidos:**

- el control o la identificación de personas;
- el seguimiento de vehículos y la lectura de matrículas;
- la vigilancia masiva;
- cualquier uso peligroso.

## Reglas de prioridad vigentes (2026-12-07)

1. Seguir el relevo de Fase 2 (`docs/axiom3/relevo-fase2.md`) empezando por conectar Mistral (Supabase) y el rediseño minimalista + salto de reconocimiento.
2. Publicar por fases en `main` con todas las pruebas y CI en verde en cada entrega.
3. No afirmar cifras de iPhone 13 sin medirlas en dispositivo físico ni tocar conjuntos sellados (`S1`, `S2`, `S3`, `fabrica/evaluacion/local/`).
4. Respetar el tope máximo de **1,00 USD** en Mistral y mantener 0 USD en cualquier otro servicio de pago.
