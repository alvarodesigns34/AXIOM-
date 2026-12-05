# Validación en dispositivos

## Verificado automáticamente (cada push, en CI)

- `npm run typecheck` y 40 pruebas unitarias. Cubren:
  - el motor, con paridad frente a Python;
  - la retroalimentación: una corrección cambia la decisión siguiente sin olvido; lo redundante no infla la
    memoria; se detectan las contradicciones;
  - la mejora controlada: rechaza políticas dañinas y vuelve atrás;
  - la captura guiada y la exploración de escena;
  - la migración desde 0.3;
  - el movimiento, con Kalman y cobertura estadística del intervalo;
  - el seguimiento y la profundidad;
  - el servidor, con PostgreSQL embebido.
- e2e con Playwright sobre la versión de producción, en Chromium (iPhone 13 emulado y escritorio) y en WebKit:
  - bucle de aprendizaje con el modelo real y recuerdo tras recargar;
  - confirmar, rechazar y corregir desde la etiqueta, con efecto en reconocimientos posteriores y en Evolución;
  - «Buscar lo que conoce» en una escena con dos objetos;
  - migración real desde la base de la 0.3 publicada, sin tocar la original;
  - asistente contra un servidor simulado;
  - profundidad y lectura de texto;
  - hojas y teclado;
  - accesibilidad (axe, WCAG 2.2 AA, incluidas Interpretación, Evolución y Escena);
  - arranque sin conexión.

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

### Novedades de la 2.0

| # | Prueba | Pasa si |
| --- | --- | --- |
| 14 | Enseñar girando la taza despacio durante 10–20 s | Cuenta las vistas nuevas y las descartadas por borrosas o repetidas. Avisa si todas tienen el mismo fondo y se detiene sola al tener suficientes. |
| 15 | Con la taza reconocida, tocar su etiqueta | Se abre «Interpretación» sin tapar la cámara: qué cree, el número de observaciones que coinciden y «¿Por qué?» con evidencias. |
| 16 | Apuntar a otro objeto que AXIOM afirme mal, tocar la etiqueta y pulsar «Es otra cosa…» con su nombre | Explica qué aprende y muestra «Ahora, esta misma vista: …» con el nombre corregido. Al volver a apuntar, lo reconoce. |
| 17 | Abrir Evolución (icono de pulso) | Muestra «Qué necesito aprender», el uso separado de la evaluación independiente, la política actual y los recursos. |
| 18 | Tras unas 10 respuestas, Evolución › «Intentar mejorar ahora» | Adopta una política o explica por qué ninguna cumplió los criterios. «Volver a la anterior» deshace el cambio. |
| 19 | Dos objetos enseñados en la mesa, separados; Escena › «Buscar lo que conoce» | Los nombra con su posición. Anotar cuánto tarda (lo indica la hoja) y si encuentra algo que no está. |
| 20 | Diagnóstico exportado tras 19 | Incluye los tiempos de `explore`, del detector y del extractor. |

Las cifras de rendimiento en iPhone que aparezcan en la documentación saldrán de estos diagnósticos. Hasta
tenerlos, ninguna optimización se presenta como mejora en el teléfono.

### Novedades de AXIOM 3.0 (laboratorio y modelos experimentales)

| # | Prueba | Pasa si |
| --- | --- | --- |
| 21 | Laboratorio: folio A4 plano en la mesa, teléfono fijo. Marca las 4 esquinas dos veces (ampliando la imagen) y el centro | Si los toques no coinciden, pide repetir. Si coinciden, anota el valor «toque ±X px» que muestra. |
| 22 | Empujar un objeto por encima del folio y medir | Da la velocidad con su intervalo y la etiqueta «experimental», o dice «poco precisa» o «falta escala». Nunca da metros sin el folio. |
| 23 | Repetir 22 con un cronómetro y una regla (referencia externa) | Anotar ambas cifras: es la primera comparación con una referencia real. |
| 24 | Ajustes › activar «Modelos experimentales» (solo cuando haya un modelo aprobado) | Indica cuántas categorías tiene; sin modelo aprobado, dice que todavía no hay ninguno. |
| 25 | Con el ajuste activo, apuntar a objetos de casa (taza, silla, botella, libro…) sin haberlos enseñado | Aparece «parece «…»» en cursiva con «experimental». Lo enseñado por ti tiene siempre prioridad. |
| 26 | Exportar el diagnóstico tras 21–25 | Adjuntarlo junto con las cifras anotadas. |

La medición física (13) no está validada contra una referencia externa: hasta compararla con un
cronometraje independiente, sus cifras son orientativas.

## Alojamiento

1. **GitHub Pages** (en uso). Primera opción para el repositorio público `alvarodesigns34/AXIOM-`. Su HTTPS cubre cámara y service worker. Se puede publicar `dist/` como artefacto con un workflow de GitHub Pages o copiar su contenido a una rama dedicada y usar la raíz de la rama como fuente. En el segundo caso, incluir `.nojekyll` en la raíz publicada. Todos los recursos de la app usan rutas relativas y se verificó la subruta `/AXIOM-/`. No hace falta Git LFS ni backend. [Límites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [fuente de publicación](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
2. **Cloudflare Pages Free**. Alternativa estática para un proyecto separado, con comando `npm ci && npm run build` y directorio `dist`. Su documentación fija un máximo de 25 MiB por archivo: DINOv2 (23,3 MiB) cabe, pero el modelo de profundidad (26,0 MiB) no, así que habría que servirlo desde otro sitio o partirlo. La elección de otro dominio crea un origen de almacenamiento distinto y requiere exportar e importar la memoria del usuario. [Límites de Cloudflare Pages](https://developers.cloudflare.com/pages/platform/limits/)
3. **Cloudflare Workers Free**. Se evaluó como proxy de Mistral; no hace falta porque la Edge Function de Supabase ya cumple ese papel con autenticación, RLS y presupuesto en la misma base de datos. [Límites de Workers](https://developers.cloudflare.com/workers/platform/limits/)
4. **Servidor local**. Útil para Windows en localhost y para experimentos reproducibles. Para servir al iPhone por red local, hace falta un origen HTTPS con certificado confiable por el teléfono. Un hostname HTTP de LAN no cumple los requisitos de cámara y service worker.

Si algún día se cambia de origen, el conocimiento se protege así:

1. **Antes**, en el origen antiguo, hacer Memoria › Exportar o activar la sincronización con la cuenta. La
   nube guarda conceptos, vistas, hechos, experiencias y políticas.
2. **Después**, en el origen nuevo, iniciar sesión con la misma cuenta, que trae todo lo sincronizado, o
   importar la copia.
3. El origen antiguo no se borra hasta comprobar que el nuevo tiene el mismo número de conceptos y vistas.

Para el límite de 25 MiB de Cloudflare Pages sin servicios de pago, basta con partir el modelo de profundidad
en trozos de 24 MiB. Después se reúnen en el cliente y se verifica el SHA-256 completo antes de usarlo, el
mismo control que ya se hace hoy. No se ha implementado porque no hace falta mientras se use GitHub Pages
(límite de 100 MB por archivo).

Recomendación: seguir en GitHub Pages. Un origen dedicado solo compensa si otras apps propias se publican bajo el mismo dominio `alvarodesigns34.github.io`, porque compartirían almacenamiento; cambiar de origen obliga a exportar e importar la memoria.
