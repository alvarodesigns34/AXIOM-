# Validación en dispositivos

## Verificado automáticamente (cada push, en CI)

- `npm run typecheck`, 22 pruebas unitarias (motor con paridad frente a Python, migración desde 0.3,
  movimiento y Kalman con cobertura estadística del intervalo, seguimiento, profundidad, servidor con
  PostgreSQL embebido) y las 12 pruebas de 0.3 conservadas.
- e2e con Playwright sobre la versión de producción, en Chromium (iPhone 13 emulado y escritorio) y WebKit:
  bucle de aprendizaje con el modelo real, recuerdo tras recargar, asistente contra servidor simulado,
  profundidad, lectura de texto, hojas y teclado, accesibilidad (axe, WCAG 2.2 AA) y arranque sin conexión.

WebKit en Linux **no** equivale a Safari en iOS: cámara, memoria disponible, WASM, caché y ciclo de vida
de la PWA solo se validan en el teléfono.

## Protocolo en iPhone 13 (pendiente)

Anota versión de iOS, si es Safari o la app instalada, batería y temperatura aproximada. En Ajustes ›
Diagnóstico › Exportar diagnóstico se obtiene un informe con tiempos (p50/p95), capacidades y errores,
sin imágenes ni contenido de la memoria: adjúntalo.

| # | Prueba | Pasa si |
| --- | --- | --- |
| 1 | Abrir en Safari, **Abrir cámara**, permitir | La imagen aparece en < 3 s; los recuadros siguen a los objetos. |
| 2 | Denegar el permiso y volver a intentarlo | Mensaje claro con los pasos para activarlo; nada se bloquea. |
| 3 | Enseñar una taza: + con 5 ángulos distintos | Descarga del motor (24 MB) con progreso; termina sin cerrarse la app. |
| 4 | Apuntar a la taza desde otro sitio de la casa | La retícula se fija en ámbar y dice «Mi taza». |
| 5 | Apuntar a otra taza y a otros objetos | Dice «No lo conozco» o «No es Mi taza», no «Mi taza». |
| 6 | Bloquear el teléfono 1 min y volver | La cámara se reanuda o se puede reabrir; la memoria sigue ahí. |
| 7 | Compartir › Añadir a pantalla de inicio, abrir, modo avión, relanzar | Arranca sin red y sigue reconociendo la taza. |
| 8 | 10 minutos con la cámara abierta | Sin cierres; anotar si se calienta y los tiempos del diagnóstico. |
| 9 | Ajustes › Crear con código, luego Preguntar sobre un objeto | La vista previa muestra la imagen y los datos; la respuesta llega en < 15 s. |
| 10 | Confirmar o corregir la respuesta y volver a enfocar | Reconoce el objeto sin volver a preguntar. |
| 11 | Abrir AXIOM en otro dispositivo con la misma cuenta | Los conceptos aparecen tras sincronizar. |
| 12 | Escena › Calcular profundidad y Leer texto | Ordena bien lo cercano y lee una etiqueta impresa. |
| 13 | Medir: folio A4 en la mesa, teléfono fijo, empujar un coche de juguete | Da una velocidad con ±2σ, o se abstiene explicando por qué. |

La medición física (13) no está validada contra una referencia externa: hasta compararla con un
cronometraje independiente, sus cifras son orientativas.

## Alojamiento

1. **GitHub Pages** (en uso). Primera opción para el repositorio público `alvarodesigns34/AXIOM-`. Su HTTPS cubre cámara y service worker. Se puede publicar `dist/` como artefacto con un workflow de GitHub Pages o copiar su contenido a una rama dedicada y usar la raíz de la rama como fuente. En el segundo caso, incluir `.nojekyll` en la raíz publicada. Todos los recursos de la app usan rutas relativas y se verificó la subruta `/AXIOM-/`. No hace falta Git LFS ni backend. [Límites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [fuente de publicación](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
2. **Cloudflare Pages Free**. Alternativa estática para un proyecto separado, con comando `npm ci && npm run build` y directorio `dist`. Su documentación fija un máximo de 25 MiB por archivo: DINOv2 (23,3 MiB) cabe, pero el modelo de profundidad (26,0 MiB) no, así que habría que servirlo desde otro sitio o partirlo. La elección de otro dominio crea un origen de almacenamiento distinto y requiere exportar e importar la memoria del usuario. [Límites de Cloudflare Pages](https://developers.cloudflare.com/pages/platform/limits/)
3. **Cloudflare Workers Free**. Se evaluó como proxy de Mistral; no hace falta porque la Edge Function de Supabase ya cumple ese papel con autenticación, RLS y presupuesto en la misma base de datos. [Límites de Workers](https://developers.cloudflare.com/workers/platform/limits/)
4. **Servidor local**. Útil para Windows en localhost y para experimentos reproducibles. Para servir al iPhone por red local, hace falta un origen HTTPS con certificado confiable por el teléfono. Un hostname HTTP de LAN no cumple los requisitos de cámara y service worker.

Recomendación: seguir en GitHub Pages. Un origen dedicado solo compensa si otras apps propias se publican bajo el mismo dominio `alvarodesigns34.github.io`, porque compartirían almacenamiento; cambiar de origen obliga a exportar e importar la memoria.
