# Nube de AXIOM: Supabase, Mistral Large 4, Cloudflare Edge y presupuesto

Proyecto Supabase dedicado `waywemumfoperzdxzmxm` (`axiom`, plan gratuito). La app solo conoce la URL y la clave publicable ([`src/cloud-config.json`](../src/cloud-config.json)); ninguna clave secreta existe en el cliente ni en el repositorio.

---

## 1. Acceso y seguridad

- **Sin registro público.** El alta del propietario usa un código de un solo uso (solo se almacena su hash) que la función `axiom` canjea una vez; un disparador inscribe al primer usuario como miembro. Cualquier otra cuenta recibe `403`. Recomendado comprobar en Supabase Auth › Providers que «Allow new users to sign up» esté desactivado.
- **RLS estricto** en todas las tablas públicas (`axiom_members`, `axiom_records`, `axiom_usage`): cada usuario solo lee sus propios datos y las escrituras pasan por funciones `security definer` validadas (`axiom_push`, `axiom_reserve`, `axiom_finish`, `axiom_service_status`).
- **Control de origen y validación previa:** [`supabase/functions/axiom/handler.js`](../supabase/functions/axiom/handler.js) (`axiom-edge-3`, desplegada como **Edge Function `axiom` v11** el 2026-12-08, `verify_jwt: false` porque valida el JWT manualmente vía `/auth/v1/user`) comprueba el origen (`https://alvarodesigns34.github.io`, `https://axiom.alvarodesigns34.workers.dev` y localhost de desarrollo), el tamaño del cuerpo (`maxBody = 1 650 000`) y el token de usuario antes de reservar saldo o contactar con Mistral.
- **Seguridad de imágenes JPEG:** `jpegInfo()` rechaza imágenes fuera de `[32, 1024]` px o que contengan segmentos de metadatos (`APP1–APP15` EXIF/XMP/ICC o comentarios `0xfe`). En cliente, `stripJpeg` y `cleanJpegSegments` eliminan esos segmentos antes de enviar nada.

---

## 2. Mistral (`mistral-large-4-0` · frontera en todos los modos)

- La clave `MISTRAL_API_KEY` reside únicamente en **Edge Functions › Secrets** de Supabase.
- **Migración v4 aplicada ([`20261208000001_axiom_v4_frontier_models.sql`](../supabase/migrations/20261208000001_axiom_v4_frontier_models.sql)):** registra `mistral-large-4-0` (tarifa conservadora `1.36 / 4.18` micro-USD/token, `max_input_tokens = 14000`, `max_output_tokens = 4000`), `mistral-medium-3-5` y `mistral-small-2603` en `axiom_private.models`.
- **Enrutado frontera actual (`chooseModel` en `handler.js`):** **todos los modos** de la aplicación usan **`mistral-large-4-0`** con `reasoning_effort` explícito (`'low'` para `identify`, `scene`, `chat`; `'medium'` para `investigate`, `agent_step` y `briefing`) y `response_format: json_schema` estricto:
  - **`identify` / `scene`:** recorte JPEG sin EXIF + contexto mínimo tras confirmar vista previa.
  - **`chat`:** continuación textual sobre la hipótesis actual.
  - **`investigate` / `agent_step`:** agente investigador multipaso con el índice de escenas y el catálogo de **14 herramientas locales** (sin imágenes); valida toda marca temporal contra `[0, durationSec]`.
  - **Instrucciones `axiom-edge-3` (v11, Etapa 16):** mismos esquemas JSON que v10 (compatible con la app publicada); añaden criterio de poca luz en `identify`/`scene` (forma y contexto antes que color, confianza más baja), uso de la evidencia local previa del paso 0 y corrección de cifras señaladas por `verificador_local` en `agent_step`, copia literal de cifras en `investigate` y `briefing`, y cautela explícita con capturas nocturnas en los informes. Cambiar la versión invalida la caché de respuestas anteriores.
  - **Verificación en el cliente (Etapa 16):** antes del primer `agent_step` la app ejecuta gratis las herramientas locales pertinentes y se las envía a Mistral; después contrasta cada cifra y cada cita de `agent_step` y `briefing` con los datos locales. Si una cifra no tiene respaldo, el agente gasta como mucho 1 paso más para corregirla (tope 4 pasos); los informes retiran las métricas inventadas y descartan citas a sesiones inexistentes. De noche, `identify`/`scene` reciben la imagen realzada y los informes de una grabación personal, 2 fotogramas del propio vídeo (≤ 640 px, sin EXIF).
  - **`briefing`:** nuevo modo de informes ejecutivos de vídeo/sesión (`src/intelligence/briefing.ts`); recibe la síntesis local + métricas de flujo + opcionalmente hasta **2 fotogramas JPEG limpios** (nunca en modo `Calle agregada`). En BD usa `dbMode = 'investigate'` para respetar `axiom_usage_mode_check`.
- **Presupuesto acumulado y gasto real medido (2026-12-08):**
  - Tope global autorizado por el propietario en aquella fecha: **1,00 USD** (`1 000 000` micro-USD). Vigente desde el 2026-12-09: ver la Etapa 19.
  - Reserva conservadora previa a cada llamada + liquidación real posterior en micro-USD (`axiom_reserve` / `axiom_finish`) + caché idempotente por hash sin coste en repeticiones. Límites de concurrencia: 2 peticiones simultáneas y 8/minuto.
  - **Gasto acumulado real verificado en Supabase (2026-12-08):** **`80 630` micro-USD (`0,0806 USD`)**, quedando **`919 370` micro-USD (`0,9194 USD`)** disponibles.
  - **Corrección (2026-12-08, Etapa 16):** la comprobación en la base de datos muestra que la cuenta temporal de pruebas (`axiom-pruebas@axiom-test.local`) **sigue siendo el único usuario y conserva `external_enabled = true`**, con un tope propio de `250 000` micro-USD; todo el gasto registrado (`80 630` micro-USD) es suyo. La cuenta del propietario aún no existe. Con la confirmación del propietario, ese mismo día se le retiró el acceso a Mistral (`external_enabled = false`, sin borrarla; `reserved_microusd = 0`).

---

### Etapa 17 (2026-12-09): `axiom-edge-5`, Edge Function v17

- **Informe (`briefing`):** hasta 6 imágenes (hojas de contacto con marca de tiempo y fotogramas), contexto de hasta 42 000 caracteres, salida de hasta **8000 tokens** y `reasoning_effort: low`. Esquema ampliado con `scene_description`, `chapters`, `object_inventory`, `visual_observations` y `data_gaps`. La reserva previa crece en proporción (`max_output_tokens = 8000` en `axiom_private.models`, migración `20261209000002_axiom_v6_informe_largo.sql`). Coste medido: 0,037 USD por informe.
- **Agente (`agent_step`):** 18 herramientas, hasta 4 fotogramas por paso (`view_frames`) y `reasoning_effort: medium`. Coste medido: 0,014 USD por paso con 3 fotogramas.
- **Fábrica:** ruta privada sin navegador (`x-axiom-action: fabrica` + token). Modos `vocabulario`, `etiquetar`, `informe` y `agente`, con tope propio de 0,60 USD y el tope global de 1,00 USD. Si falla, devuelve un diagnóstico (motivo de corte, longitud y extractos). Para retirarla basta con borrar `fabrica_token_hash` de `axiom_private.config`.

### Etapa 19 (2026-12-10): `axiom-edge-6`, Edge Function v19 y migración v7

- **Presupuesto reconciliado** (migración `20261209000003_axiom_v7_campana_auditoria.sql`, aplicada en producción):
  - `axiom_reserve` borraba las filas inciertas o fallidas al reintentar la misma consulta. Los contadores de miembro eran correctos, pero `axiom_usage` perdía 0,167007 USD.
  - Ahora cada reintento se archiva en `axiom_private.usage_archive` antes de borrarse, y una fila de reconciliación cubre el pasado.
  - `axiom_fabrica_status` suma también los reintentos archivados de la fábrica.
  - Gasto contado por el servidor antes de la campaña: **0,491184 USD** (incluye la reserva completa de las consultas inciertas, criterio conservador).
- **Topes vigentes:**
  - global **2,241184 USD**: lo gastado más los 1,75 USD que el propietario autorizó el 2026-12-09, sin recargas ni compras;
  - fábrica **1,948245 USD**;
  - propietario 2,160554 USD;
  - la cuenta de prueba sigue con `external_enabled = false`.
- **Fábrica con Large 4:** `reasoning_effort: low` y 2500 tokens de salida extra en `etiquetar` y `vocabulario`. El proveedor rechaza `none`; con el valor por defecto, Large 4 agotaba el máximo razonando y no devolvía JSON (cuatro intentos medidos, 0,051288 USD).
- **Cuenta del propietario:** inscrita y con `external_enabled = true`. El servidor registra llamadas reales suyas el 2026-12-09 (`identify` e `investigate`), terminadas con éxito.

## 3. Sincronización

`axiom_records` almacena las colecciones v1/v2/v3 (`example`, `concept`, `fact`, `evaluation`, `version`, `setting`, `experience`, `policy`, `session`, `rule`, `hypothesis`, `source`, `learning`) con control de conflictos compare-and-swap vía `axiom_push`.

- En `Calle agregada`, `stripLocal` elimina miniaturas y trayectorias individuales antes de replicar.
- El almacén IndexedDB v4 **`media`** (vídeos originales importados, hasta 120 MB) nunca sale del dispositivo ni se incluye en el JSON portátil; `videoMeta.persistedLocally` pasa a `false` al salir del dispositivo.

---

## 4. Alojamiento, Cloudflare Workers Edge y SigLIP 2 Q4 (`0 USD`)

- **GitHub Pages** (`https://alvarodesigns34.github.io/AXIOM-/`) publica automáticamente cada commit en `main` tras pasar todas las pruebas de `.github/workflows/axiom.yml`.
- **Cloudflare Workers Edge** (`https://axiom.alvarodesigns34.workers.dev/`, código en [`cloudflare/axiom-edge/worker.js`](../cloudflare/axiom-edge/worker.js)):
  1. Sirve la app desde un origen aislado con cabeceras de seguridad (`HSTS`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(self), microphone=(), geolocation=()`, `X-Frame-Options: DENY`).
  2. Cachea en el borde los modelos ONNX (`dinov2s-t3-q8.onnx`, `dinov2s-q8.onnx`, `depth/model.onnx` de 27,3 MB, etc.) y assets con hash inmutable, manteniendo `no-cache` en HTML y `sw.js`.
  3. **Alojamiento inmutable de `SigLIP 2 ViT-B/16 Q4` (63,21 MB, 0 bytes en git, 0 USD):** el modelo supera el límite de 25 MiB por archivo de Cloudflare Pages y 50 MB por objeto de Supabase Storage Free, por lo que está alojado en el bucket público read-only `models` de Supabase Storage en **2 partes inmutables** (`siglip2-b16-vision-q4.onnx.part0` de `32 000 000` B y `.part1` de `31 211 872` B) y servido por Cloudflare Edge con `Cache-Control: public, max-age=31536000, immutable` y CORS hacia `https://alvarodesigns34.github.io`. El navegador las ensambla sin copias extra y verifica el SHA-256 completo del ONNX antes de inicializar la sesión WASM.
  - Verificación real: la descarga completa, verificación SHA-256 e inferencia de `SigLIP 2 Q4` desde `axiom.alvarodesigns34.workers.dev` se probaron en vivo el 2026-12-08 en Chromium (`girasol · seguro`).
