# Infraestructura privada de AXIOM

La plataforma rechazó crear el proyecto independiente por el límite de dos proyectos gratuitos activos, incluso después de devolver una cotización de cero. No se modificaron los proyectos existentes. El sitio funciona con `src/cloud-config.json` vacío hasta provisionar AXIOM. Antes de activar la sesión privada, verifica qué otras aplicaciones comparten el origen de alojamiento. En GitHub Pages las distintas rutas de un mismo dominio comparten IndexedDB y acceso entre documentos. Si el mismo dominio sirve código que no está bajo tu control, usa un origen gratuito dedicado para AXIOM y actualiza la lista de orígenes permitidos. No se ha cargado ninguna clave ni se ha llamado a Mistral.

## Supabase

En un nuevo proyecto gratuito exclusivo para AXIOM, aplica `supabase/migrations/`, desactiva el registro público y el acceso anónimo desde Auth, y crea la única cuenta personal desde Authentication → Users. Inserta su UUID verificado en `public.axiom_members` sin habilitar el acceso de Mistral todavía. Despliega `supabase/functions/axiom-vision` usando `supabase/config.toml`. El gateway no verifica JWT legacy porque la función valida el token mediante el endpoint Auth del proyecto antes de usar la autorización de PostgreSQL. Revisa los asesores y comprueba Auth y RLS con dos cuentas de prueba en una instalación aislada antes de habilitar tráfico. Solo se publica la URL y la clave publicable, o legacy anon, en `src/cloud-config.json`. [Auth](https://supabase.com/docs/guides/auth), [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security), [autenticación de Edge Functions](https://supabase.com/docs/guides/functions/auth)

La sincronización usa un diario local de operaciones con UUID, revisión remota y borrados lógicos. Las escrituras son compare-and-swap bajo un bloqueo por cuenta. Las operaciones aceptadas se pueden reenviar sin repetir cambios. Los conflictos conservan el cambio remoto y dejan una copia exportable de la versión local. La migración usa JSON y un índice por cuenta/revisión. Un índice vectorial en el servidor aportaría poco en el volumen personal y duplicaría la clasificación local. El respaldo local y la cola permiten seguir durante una pausa del proyecto. Las relaciones semánticas y los ensayos todavía se conservan localmente.

## Mistral

- En **Edge Functions → Secrets** del nuevo proyecto, guarda la clave AXIOM como `MISTRAL_API_KEY`. Configura `AXIOM_ALLOWED_ORIGINS` con `https://alvarodesigns34.github.io`, el origen de Pages. El secreto `AXIOM_MISTRAL_ENABLED` y la marca `external_enabled` de la cuenta permiten cortar el acceso.
- La política inicial usa Ministral 8B para identificación y 14B para escenas. Sus tarifas de referencia son USD 0,15 y USD 0,20 por millón de tokens de entrada o salida. Se usan IDs versionados. El modelo 3B es candidato para clasificaciones sencillas y Small 4 para razonamiento más difícil. Quedan fuera del enrutamiento hasta comparar resultados reales con el mismo conjunto. [Modelos de visión](https://docs.mistral.ai/inference/conversations/vision), [tarifas](https://docs.mistral.ai/inference/pricing)
- Antes de habilitar créditos, fija un límite de lanzamiento conservador en USD inferior al equivalente verificado del importe autorizado en euros. Cada solicitud nueva reserva el coste de más de una ventana completa de contexto al precio fijado. El bloqueo serializa reservas, la caché usa un hash de la consulta y una respuesta malformada no se añade a la memoria. Ante timeout o error de liquidación se conserva el importe máximo. No se hace reintento automático sobre Mistral. El precio y los tokens del proveedor se deben verificar al activar la cuenta. Las cifras de AXIOM no consultan el saldo de Mistral Studio.
- La consulta envía un único JPEG re-encodeado y requiere confirmación del recorte. El contexto local se incluye únicamente si se activa en el diálogo. El servidor limita tamaño, analiza dimensiones JPEG, filtra modalidades y valida la respuesta estructurada. Las afirmaciones quedan etiquetadas como hipótesis. Una propuesta puede rellenar el campo de nombre de un nuevo ejemplo, que solo se guarda tras confirmación.

```sh
npm test
npm run test:e2e
```

Las pruebas de base ejecutan la migración en PostgreSQL embebido. La prueba web usa dos contextos distintos y simula la API para probar sincronización, recuperación y conflicto. Las pruebas de Edge usan una respuesta local representativa. Un despliegue en Supabase requiere verificar nuevamente los roles reales y la facturación del proveedor.
