# Nube de AXIOM: Supabase, Mistral, seguridad y presupuesto

Proyecto Supabase dedicado `axiom` (plan gratuito). La app solo conoce la URL y la clave publicable
(`src/cloud-config.json`); ninguna otra clave existe en el cliente ni en el repositorio.

## Acceso

- **Sin registro público.** El alta del propietario usa un código de un solo uso (solo se guarda su hash)
  que la función `axiom` canjea una vez; un disparador inscribe al primer usuario como miembro. Cualquier
  otra cuenta recibe 403. Recomendado además: en Authentication › Sign In / Providers, desactivar
  «Allow new users to sign up».
- **RLS** en todas las tablas públicas: cada usuario solo lee sus registros, su uso y su ficha; las
  escrituras pasan por funciones `security definer` con validación. La configuración y los precios viven en
  un esquema privado sin acceso para `anon` ni `authenticated`.
- La función comprueba el origen (GitHub Pages y orígenes de `AXIOM_ALLOWED_ORIGINS`), el tamaño de la
  petición y el JWT contra Auth antes de nada.

## Mistral

- La clave está solo en **Edge Functions › Secrets** como `MISTRAL_API_KEY`.
- Modelos: `mistral-large-2512` para preguntas con imagen y `ministral-14b-2512` para seguir la
  conversación sin imagen. Coste medido en las pruebas: ≈ 0,001 USD por pregunta con imagen.
- **Enrutado (2.0).** La consulta de contraste de Evolución («¿Cómo distinguirlos?») solo lleva texto, así
  que va a Ministral 14B, el modelo más barato. Las preguntas con imagen siguen yendo a Large porque las
  pruebas reales mostraron errores de identificación con recortes pequeños incluso en Large. No se ha
  medido si Ministral 14B identifica imágenes igual de bien. Medirlo exige gastar crédito: unas 30
  consultas ≈ 0,03 USD de los 0,50 autorizados. Se hará solo si el propietario lo pide; hasta entonces el
  enrutado no cambia.
- **Presupuesto en micro-USD por cuenta y tope global de servidor (1,00 USD = 1 000 000 micro-USD):** antes de llamar se reserva el coste máximo posible (tokens de entrada estimados + máximo de salida al precio del modelo) comprobando tanto el saldo de la cuenta como el tope global (`global_budget_microusd`); al terminar se liquida con el uso real que devuelve Mistral. Si se supera cualquiera de los dos topes, la función responde sin llamar. Una reserva huérfana se libera a los 3 minutos.
- **Límites**: como máximo 2 consultas en curso y 8 por minuto por cuenta.
- **Idempotencia y caché**: la misma consulta (hash de imagen, pregunta y contexto) reutiliza la respuesta sin coste.
- **Interruptor general y estado**: `mistral_enabled` en la configuración privada y `external_enabled` por cuenta, expuestos mediante la RPC privada de servidor `axiom_service_status` y verificables sin coste desde Ajustes («Comprobar Mistral»).
- **Contra inyecciones**: las instrucciones del sistema declaran la imagen, el texto visible, el contexto
  local y el historial como datos no confiables; la respuesta se pide con esquema JSON estricto, que el
  servidor vuelve a validar y recortar antes de devolverla. Una respuesta
  malformada se descarta. Nunca se envía vídeo: una sola imagen JPEG recodificada sin metadatos, de tamaño
  limitado, solo tras confirmar la vista previa.
- Lo que propone Mistral es una **hipótesis**: solo se aprende la vista si el usuario confirma o corrige el
  nombre, y las relaciones quedan como hipótesis hasta que las confirme.

## Sincronización

Tabla `axiom_records` (colección, id, revisión, datos JSON validados). `axiom_push` aplica cada operación
con compare-and-swap bajo un bloqueo por cuenta y registra los identificadores de operación para que un
reenvío no duplique cambios. La app guarda un cursor de revisión y trae solo lo nuevo. Conflictos: gana la
edición más reciente; la otra se conserva en un registro exportable.

## Pruebas

- `test/backend.test.js` ejecuta la migración real en PostgreSQL embebido (PGlite) y la función con
  Mistral simulado: RLS, alta, presupuesto, reservas, límites, caché, validación de JPEG y de respuestas.
- `test/e2e/assistant.spec.ts` prueba la app contra un servidor simulado.
- Con el servidor real se hicieron consultas de prueba con una cuenta temporal dentro del presupuesto de
  pruebas autorizado (0,50 USD; gasto total de la cuenta de pruebas ≈ 0,007 USD, unas 0,0013 USD por
  pregunta con imagen y 8–11 s de respuesta).
- **Hallazgo:** con fotos de CORe50 de 128 px, Mistral Large identificó mal una taza (vaso, tijera,
  colgante), a veces con «confianza alta». Con una foto de 320 px acertó. Por eso la app envía al asistente
  más contexto alrededor del objeto (1,6×), amplía a 336 px los recortes pequeños y avisa en la vista previa
  cuando la resolución real es inferior a 200 px. Las respuestas del asistente son hipótesis: hay que
  confirmarlas mirando el objeto, no por la confianza que declaran.

## Alojamiento y Cloudflare Edge

- **GitHub Pages** (`https://alvarodesigns34.github.io/AXIOM-/`) publica automáticamente cada entrega verificada en `main` mediante GitHub Actions.
- **Cloudflare Workers Edge** (`https://axiom.alvarodesigns34.workers.dev/`, código reproducible en `cloudflare/axiom-edge/`) sirve la misma compilación en un **origen dedicado y aislado** (0 USD, plan gratuito) con tres mejoras reales sobre GitHub Pages:
  1. **Aislamiento de origen** para IndexedDB, caché de modelos y Service Worker.
  2. **Caché global en el borde (CDN)** para los pesos ONNX (incluido `depth/model.onnx` de 27,3 MB, sin el límite de 25 MiB de archivos estáticos de Pages), motores `.wasm`/`.tflite` y recursos con hash inmutable, manteniendo `no-cache` en HTML y `sw.js` para reflejar cada publicación de `main` automáticamente.
  3. **Cabeceras de seguridad** (`Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy: camera=(self), microphone=(), geolocation=()`, `X-Frame-Options: DENY`).
- **Supabase** (`waywemumfoperzdxzmxm`, Edge Function `axiom` v7) autoriza por CORS tanto `https://alvarodesigns34.github.io` como `https://axiom.alvarodesigns34.workers.dev`, soporta `mode: 'investigate'` y el agente multipaso `mode: 'agent_step'` sobre `ministral-14b-2512` con 12 herramientas componibles (incluidas `disentangle_causes` con criterio de calidad de captura/encuadre/comparabilidad y `compare_two_sessions` con sincronización por evento común `syncEvent`, validando toda cita contra la duración real y registrando cada envío en el registro auditable local, bajo el mismo tope global de 1,00 USD) y replica las colecciones v3 (`session`, `rule`, `hypothesis`, `source`, `learning`) mediante `axiom_push` con migración `axiom_v3_intelligence` y saneamiento estricto `stripLocal` (cero miniaturas ni trayectorias individuales en modo `Calle agregada`, y `videoMeta.persistedLocally = false` al salir del dispositivo: el almacén IndexedDB v4 `media` de vídeos importados nunca se sube a la nube ni entra en el JSON portátil). Ver también [validacion.md](validacion.md#alojamiento).
