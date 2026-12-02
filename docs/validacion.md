# Validación y despliegue

## Verificado en este hito

- Siete pruebas automáticas cubren rechazo por umbral y ambigüedad, negativos, separación por sesión, rechazo de respaldos inválidos y asociación uno a uno de pistas. Ejecutar `npm test`.
- Compilación con dependencias fijadas y artefacto estático de unos 28 MiB en disco. La instalación offline incluye los dos pesos y los dos binarios WASM. El archivo individual más grande ronda 9,2 MiB.
- En Chromium Linux con viewport de 390 px se comprobó detección de una foto real, reconocimiento del mismo ejemplo, bloqueo de una etiqueta contradictoria, separación por sesión, corrección de etiquetas, exportación e importación y funcionamiento después de recargar con el contexto offline. Se repitió el recorrido con la ruta `/AXIOM-/` y se comprobó por separado el fallback al hilo principal forzando ausencia de OffscreenCanvas.
- La cámara se comprobó con la fuente de vídeo simulada de Chromium. Cambió de directo a una captura fija. Con un vídeo sintético que desplaza una foto de gato se observó la misma pista de detección en dos instantes separados. Eso comprueba integración, sin medir robustez del rastreador al cruzarse objetos ni el comportamiento de iOS.

### Resultado exploratorio de aprendizaje

Con un ejemplo de entrenamiento, usando la imagen completa de [dos gatos](https://huggingface.co/datasets/huggingface/documentation-images/blob/main/coco_sample.png) y la etiqueta «gatos», se evaluaron dos imágenes originales ajenas a esa captura. Un [gato distinto](https://storage.googleapis.com/mediapipe-assets/cat.jpg) recibió similitud 0,13 y fue rechazado indebidamente. Una [hamburguesa](https://storage.googleapis.com/mediapipe-assets/burger.jpg) recibió 0,03 y fue rechazada correctamente. La ejecución volvió a reconocer la imagen de entrenamiento sin conexión con 1,00 de similitud. El primer resultado revela que el encuadre y la representación pueden dominar en esta configuración. Hace falta repetir con recortes del mismo tipo y ejemplos variados, y comparar extractores antes de ajustar el umbral. Este conjunto tiene dos pruebas y no estima el rendimiento esperado en nuevas sesiones.

### Prototipo numérico de medición

`node experiments/planar-motion.mjs` simula un plano de 1 × 1 m con perspectiva, una marca de validación independiente y ocho tiempos irregulares en un segundo. Hace 500 perturbaciones reproducibles con error de anotación simulado de hasta 2 px por eje sobre una imagen de 768 px. Para una velocidad de referencia de 0,5852 m/s, el RMSE de velocidad fue 0,0040 m/s y los percentiles simulados 2,5 y 97,5 fueron aproximadamente 0,5782 y 0,5933 m/s. La marca reservada tuvo un RMSE de 0,0066 m. La prueba rechaza puntos colineales. Solo modela el ruido descrito y un movimiento sobre el plano. El prototipo queda fuera del visor hasta añadir validación con vídeo real, incertidumbre de referencia física y detección de movimiento de cámara.

## Pruebas pendientes en dispositivos objetivo

Registrar versión de SO y navegador, orientación, modo de ejecución, modelo, backend, temperatura ambiental aproximada y estado de batería cuando se conozca. Completar en iPhone 13 en Safari y pantalla de inicio, iPad A16 en ambos modos y Windows en Edge/Chrome.

| Prueba | Criterio u observación |
| --- | --- |
| Cámara y permisos | Permitir, denegar y volver a solicitar según el sistema. Abrir la cámara, capturar y repetir. Probar rotación, cambio de app, bloqueo y retorno. Confirmar liberación de la cámara y reanudación explícita. |
| Offline y datos | Instalar con red, cerrar, activar modo avión y relanzar. Cargar foto, reconocer y guardar, cerrar otra vez y verificar memoria. Comprobar qué datos comparten Safari y la PWA en cada versión. Probar exportación, restauración y falta de cuota. |
| Rendimiento | Medir arranque, duración por inferencia, intervalos entre fotogramas y tiempo visible hasta mostrar resultado, p50 y p95. Tomar muestras en frío y tras diez minutos. Registrar reinicios del proceso, caídas de velocidad y sobrecalentamiento percibido. Comparar worker y fallback. |
| Reconocimiento | Usar tres particiones por sesión para entrenamiento, calibración y prueba final. Incluir objetos parecidos, distintos fondos y objetos desconocidos. Congelar la partición final. Registrar aciertos por categoría, falsos desconocidos y falsos conocidos. Añadir una clase y repetir para medir retención. |
| Medición | Sujetar el iPhone y calibrar con marcas medidas sobre un tablero. Pasar juguetes con trayectoria conocida, usar marcas de validación independientes y contrastar el tiempo con un método externo. Repetir con giro, cambio de lente, oclusión, paralaje y trayectorias fuera del plano. Registrar error e invalidar cuando no se cumplan los supuestos. |
| Mistral opcional | Medir calidad de hipótesis confirmadas, coste real y consultas evitadas usando casos pareados. Distinguir cancelación del usuario, ahorro por caché y casos resueltos localmente. AXIOM todavía no emite consultas, así que este contador aún no es medible. |

El gate para avanzar a la siguiente versión es comprobar cámara y reconocimiento offline en la PWA instalada del iPhone 13. El gate para mostrar mediciones físicas es obtener resultados comparables con una referencia externa y comprobar el rechazo de calibraciones fuera de sus supuestos.

## Alojamiento

1. **GitHub Pages**. Primera opción para el repositorio público `alvarodesigns34/AXIOM-`. Su HTTPS cubre cámara y service worker. Se puede publicar `dist/` como artefacto con un workflow de GitHub Pages o copiar su contenido a una rama dedicada y usar la raíz de la rama como fuente. En el segundo caso, incluir `.nojekyll` en la raíz publicada. Todos los recursos de la app usan rutas relativas y se verificó la subruta `/AXIOM-/`. No hace falta Git LFS ni backend. [Límites de GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits), [fuente de publicación](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site)
2. **Cloudflare Pages Free**. Alternativa estática para un proyecto separado, con comando `npm ci && npm run build` y directorio `dist`. El tamaño máximo por recurso es 25 MiB, que los binarios actuales respetan. La elección de otro dominio crea un origen de almacenamiento distinto y requiere exportar e importar la memoria del usuario. [Límites de Cloudflare Pages](https://developers.cloudflare.com/pages/platform/limits/)
3. **Cloudflare Workers Free**. Relevante para un proxy autenticado cuando exista una integración opcional con Mistral. La documentación publica 100.000 solicitudes al día y 10 ms de CPU por petición en Free. Esos límites no administran el gasto en Mistral. [Límites de Workers](https://developers.cloudflare.com/workers/platform/limits/)
4. **Servidor local**. Útil para Windows en localhost y para experimentos reproducibles. Para servir al iPhone por red local, hace falta un origen HTTPS con certificado confiable por el teléfono. Un hostname HTTP de LAN no cumple los requisitos de cámara y service worker.

Se usa una vista previa personal de Cloud durante el desarrollo. El repositorio aún no tiene GitHub Pages activado.
