# Relevo a Fase 2 · AXIOM (Antigravity autónomo)

> **Estado actualizado (2026-12-08 · Etapa 15 completada y publicada en `main`):** Todos los bloques de este relevo (2A–2E) y las ampliaciones posteriores solicitadas por el propietario han quedado implementados, verificados y publicados en `main` (commit `b670012`). Consulta [`docs/ESTADO-CLAUDE.md`](../ESTADO-CLAUDE.md) y [`docs/axiom3/hoja-de-ruta.md`](hoja-de-ruta.md) para el estado vigente y el relevo de continuidad hacia Claude Code.

**Fecha inicial del relevo:** 2026-12-07  
**Repositorio:** `alvarodesigns34/AXIOM-`  
**Rama principal publicada:** `main` → https://alvarodesigns34.github.io/AXIOM-/  
**Modo de trabajo histórico de Fase 2:** Google Antigravity de forma autónoma (Etapas 4–15), publicando por fases verificadas en `main` (GitHub Pages) con los conectores **GitHub**, **Supabase** y **Cloudflare**.

---

## 1. Estado real al cierre de la Fase 1 (todo publicado y verificado)

### Commits clave
- **Prerregistro congelado `F2-T3` (`axiom3/antigravity`):** `34bf4191576726241c65d057ad934aed2d73ce82` (`docs/axiom3/plan-t3.md`).
- **Entrega completa `F2-T3` (`axiom3/antigravity`):** `f664f9398b0055da3d1a331354e535aaeb285aec` (`coordinacion/solicitudes/antigravity-20261206-t3-entrega.md`).
- **Integración y publicación en `main`:** `af36f1f20dd634b59fb7a5f057e8f866946a3873` y `0056a4c4f36d3d7c2d0171f95b06d5ec1ddc11d1`.
- **CI y GitHub Pages en verde:** workflow `AXIOM` run `47726930153` (`verify` ✓ + `publish` ✓), verificado en vivo en `https://alvarodesigns34.github.io/AXIOM-/`.

### Modelo T3 publicado (`t3-s01-soup-e02-e07`)
- **Qué es:** ajuste fino real de los 3 últimos bloques (`9..11`) + `norm` de DINOv2-S/14 (`media_parches`) mediante *Model Soup* (`0,45 × t3-e02 + 0,55 × t3-e07`) con *outlier exposure* sobre el lote certificado T2-X (41 clases, 40 805 filas válidas tras excluir las 127 filas K3).
- **Artefactos publicados en `public/`:**
  - `public/models/dinov2s-t3-q8.onnx` (`23 124 481` B, SHA-256 `df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849`).
  - `public/models/cabezas/t3-cabeza-t1-1.0.0.json` (`85 515` B, SHA-256 `c9867a7376648558c3b07df442b5b52c45e727fafc742cdaed2232e59f6e97ff`, espacio `t3-dinov2s-q8-media-v1`, umbral `+3,91`).
  - `public/models/t3-clases-es.json` (41 nombres en español).
- **Medición única en `desarrollo_final` (4 383 recortes, 10 000 remuestreos por grupo, ONNX int8 lote 1):**
  - Precisión: **0,9775** (LI conservador **0,9661**).
  - Cobertura correcta: **0,4560** (IC 95 % **[0,4345, 0,4773]**).
  - AUROC: **0,9546** · ECE top-1: **0,0216**.
  - Rechazo fuera de vocabulario: **0,9985** · rechazo desconocidos: **0,9826** · emitidas: **979**.
- **Paridad y latencia:**
  - Paridad PyTorch ↔ ONNX int8: coseno mínimo `0,999424` (CLS) / `0,999599` (media); cabeza Python ↔ ONNX ↔ TypeScript `64/64` exacta (`Δ máx = 5,39e-6`).
  - Latencia en Chromium (ORT Web 1.31.1 WASM 1 hilo, Linux Xeon): init `843,6 ms`, `p50 = 942,55 ms`, `p90 = 977,15 ms` (`1,53×` ref).
  - **Pendiente:** medición real en iPhone 13 físico (no se afirma ninguna cifra de iPhone sin medirla).
- **Integración en la PWA:**
  - Carga perezosa detrás de **Ajustes → Preferencias → Modelos experimentales** (`src/perception/experimental.ts`, `src/perception/workers.ts`, `src/perception/live.ts`, `src/perception/models.ts`).
  - Memoria personal del usuario (`public/models/dinov2s-q8.onnx`, espacio `dinov2s-q8-cls-v1`) intacta y sin mezclar espacios.
  - Probado con `test/unit/experimental.test.ts` y `test/e2e/experimental.spec.ts`.

### Diagnóstico práctico al cierre de Fase 1
El propietario probó brevemente la app publicada y notó poca diferencia visible respecto a la versión anterior. Las causas técnicas son claras y guían directamente la Fase 2:
1. El ajuste **«Modelos experimentales»** empieza desactivado por defecto y oculto en Ajustes; en el arranque normal la app sigue corriendo solo AXIOM 2.0.
2. El umbral de T3 (`+3,91`) priorizó precisión ≥ 97,5 % a costa de cobertura (~45,6 %) sobre solo 41 categorías; cuando se abstiene, la interfaz vuelve a mostrar la etiqueta del detector clásico EfficientDet-Lite0.
3. El reconocimiento de la memoria personal sigue usando `dinov2s-q8.onnx` congelado y todavía no se ha aprovechado el salto del extractor ni se ha simplificado la interfaz.
4. Mistral todavía no está conectado de extremo a extremo con la cuenta del propietario y el flujo real de la app.

---

## 2. Mandato y presupuesto para la Fase 2 en adelante

Autorización expresa del propietario (2026-12-06 / 2026-12-07):
- **Autonomía total en solitario:** Antigravity lleva producto, UI/UX, backend (Supabase + Mistral), infraestructura (Cloudflare + GitHub Pages), datos, entrenamiento y evaluación.
- **Publicación iterativa en `main`:** ir entregando y publicando mejoras visibles por fases (no esperar a una versión final lejana), siempre con `typecheck`, pruebas unitarias, `validar.mjs`, `build` y E2E en verde en GitHub Actions antes de pasar al siguiente bloque.
- **Conectores autorizados:** GitHub, Supabase y Cloudflare.
- **Presupuesto Mistral:** tope ampliado a **1,00 USD** en créditos (antes 0,50 USD). No es obligatorio gastarlo todo; es un tope estricto para conectar Mistral en la app y usarlo de forma inteligente para mejorar el modelo (por ejemplo curado de casos difíciles, minería de errores, destilación o ampliación de vocabulario/etiquetado donde más retorno dé por céntimo).
  - La clave `MISTRAL_API_KEY` ya está guardada en los secretos de Supabase (`Edge Functions › Secrets`).
  - **Nota técnica importante:** si se habilita uso controlado de Mistral desde la fábrica de modelos, hay que actualizar conscientemente `coordinacion/presupuesto.json` (`economico.mistral.uso_permitido_fabrica_usd` + `economico.autorizacion_propietario`) y la comprobación fija de `scripts/axiom3/validar.mjs` (línea 233) junto con `test/axiom3.test.js`, registrando el gasto real exacto (nunca superar 1,00 USD).

---

## 3. Plan de trabajo por fases (orden recomendado)

Cada bloque se implementa, se verifica con pruebas y se publica en `main` antes de abrir el siguiente:

### Bloque 2A · Conectar Mistral de extremo a extremo (Supabase + App)
- Inspeccionar el proyecto Supabase real (`axiom`) con el conector de Supabase: tablas, migraciones aplicadas (`supabase/migrations/`), función Edge `supabase/functions/axiom`, secretos (`MISTRAL_API_KEY`), `src/cloud-config.json` y orígenes permitidos (`AXIOM_ALLOWED_ORIGINS` para `https://alvarodesigns34.github.io` y el dominio Cloudflare si se usa).
- Actualizar el tope de presupuesto por cuenta/servidor al nuevo límite de **1,00 USD** (`1_000_000` micro-USD) con control estricto en servidor, sin fugas de claves al cliente.
- Verificar el flujo real de alta/inicio de sesión del propietario y la consulta real a Mistral desde la app (foto + texto + respuesta estructurada + aprendizaje tras confirmación).
- Dejar claro en la interfaz cuándo Mistral está disponible y qué se envía, con experiencia fluida y limpia.

### Bloque 2B · Rediseño UX/UI minimalista e intuitivo
- Simplificar la superficie externa de la PWA sin perder potencia interna: la complejidad técnica (espacios vectoriales, umbrales, políticas, diagnóstico) debe quedar ordenada en capas secundarias o avanzadas, no estorbando al usuario en la pantalla principal.
- Experiencia de cámara/visor mucho más limpia, directa y obvia: encuadrar, reconocer al instante (combinando bien memoria personal + conocimiento previo + consulta rápida a Mistral cuando haga falta), enseñar en 1–2 toques sin fricción.
- Mantener accesibilidad (axe-core sin infracciones), soporte móvil (iPhone 13) y escritorio, modo sin conexión (SW) y pruebas E2E en verde.

### Bloque 2C · Salto de calidad en el modelo de reconocimiento
- **Diagnóstico del techo actual:** T3 logró 97,75 % de precisión con 45,6 % de cobertura en 41 clases usando solo CPU y Open Images. Para que el usuario note una mejora drástica al apuntar con la cámara en el mundo real:
  1. Ampliar cobertura y vocabulario útil (más categorías cotidianas + mejor calibración/temperatura y opcionalmente un modo de sugerencia más útil en UI manteniendo honestidad de confianza).
  2. Aprovechar Mistral de forma quirúrgica dentro del tope de **1,00 USD** (por ejemplo: auditar y limpiar falsos positivos/negativos difíciles del conjunto de entrenamiento, generar/validar etiquetas de alta calidad en clases con pocos datos, o destilar conocimiento visual a una cabeza/extractor local más fuerte, midiendo siempre la ganancia real en validación sin tocar los sellados).
  3. Evaluar si el extractor ajustado (o una versión v2 mejorada) aporta también mejora en la memoria personal (few-shot CORe50 / sesiones nuevas) y mejorar la propuesta de regiones/detector (sustituir o complementar EfficientDet-Lite0 si mejora claramente la detección de objetos cotidianos).
  4. Hacer que el modelo mejorado sea visible y fácil de usar por defecto (o con activación guiada clara) sin romper nunca la memoria guardada del usuario.

### Bloque 2D · Cálculo de velocidad y demás funciones de escena
- Revisar y elevar el laboratorio de velocidad/movimiento (`src/physics/`, `src/ui/LabSheet.tsx`): calibración más intuitiva y robusta, mejor seguimiento del objeto en movimiento, menos fricción al calibrar referencia métrica y presentación clara del resultado con incertidumbre honesta (sin inventar cifras sin escala).
- Mejorar las demás herramientas de escena (búsqueda en todo el encuadre, profundidad relativa, lectura de texto OCR y sincronización en la nube).

### Bloque 2E · Cloudflare (alojamiento, caché o aceleración si aporta valor)
- Evaluar con el conector de Cloudflare si conviene publicar también (o migrar/espejar) en **Cloudflare Pages** con cabeceras óptimas de caché/CORS para los modelos `.onnx` (23 MB) y aislamiento de origen, manteniendo siempre `main` y GitHub Pages sanos o coordinados con `AXIOM_ALLOWED_ORIGINS` en Supabase.

---

## 4. Reglas que siguen sin negociarse

1. **Idioma:** todo en **español** (código, comentarios, interfaz, documentación y commits).
2. **Conjuntos sellados intocables:** nunca entrenar, calibrar ni seleccionar mirando `fabrica/evaluacion/sellado/`, `fabrica/evaluacion/local/`, sesiones 3/7/10/11 de CORe50 ni Open Images V7 `test` (S2).
3. **Honestidad estricta:** nunca inventar métricas, licencias ni cifras de iPhone 13. Lo no medido se marca como pendiente.
4. **Sin secretos en git:** nunca escribir API keys, tokens ni contraseñas en el repositorio, logs o mensajes. `MISTRAL_API_KEY` vive solo en los secretos de Supabase.
5. **Solo objetos no personales:** sin reconocimiento facial, biometría, seguimiento de personas, matrículas ni vigilancia.
6. **Presupuesto estricto:** no gastar nada fuera del tope de **1,00 USD** autorizado en Mistral; no activar planes de pago ni suscripciones.
7. **Calidad en cada publicación a `main`:** ejecutar siempre `node scripts/axiom3/validar.mjs`, `npm run typecheck`, `npm test`, `node --test legacy/v03/test/*.test.js`, `npm run build` y E2E, y comprobar que GitHub Actions (`AXIOM`) termina en verde.
