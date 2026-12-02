# Comparación de reconocimiento en flores

Conjunto [TensorFlow Flower Photos](https://storage.googleapis.com/download.tensorflow.org/example_images/flower_photos.tgz), licencia CC BY 2.0. El [resultado íntegro](../experiments/resultados-flores-v1.json) contiene archivos y sus autores, además del plan de particiones y resultados por clase. El script reparte autores de Flickr usando un hash fijo antes de elegir fotos. Selecciona una foto por autor y clase para cada partición. Los tres tipos conocidos son margarita, rosa y girasol. Los desconocidos de calibración son dientes de león. Los desconocidos finales son tulipanes. Se evaluaron 36 conocidos y 18 desconocidos finales, sin reutilizar fotos de entrenamiento o calibración. Son fotos enteras de una colección floral, con variación de encuadre, perspectiva, iluminación y fondo sin anotaciones de esos atributos.

| Extractor y ejemplos por clase | Línea base conocidos / rechazo | Vecinos o prototipo conocidos / rechazo | Ridge conocidos / rechazo |
| --- | --- | --- | --- |
| Small · 1 | 0/36 · 18/18 | 1/36 · 17/18 | 1/36 · 17/18 |
| Small · 3 | 0/36 · 18/18 | 8/36 · 18/18 | 13/36 · 17/18 |
| Small · 8 | 0/36 · 18/18 | 16/36 · 16/18 | 15/36 · 16/18 |
| Large · 1 | 0/36 · 18/18 | 10/36 · 14/18 | 4/36 · 18/18 |
| Large · 3 | 0/36 · 18/18 | 6/36 · 18/18 | 6/36 · 18/18 |
| Large · 8 | 1/36 · 18/18 | 18/36 · 14/18 | 23/36 · 8/18 |

El 8/36 con Small a tres ejemplos conserva el rechazo medido y mejora la línea base en esas fotos. El resultado con ocho ejemplos reconoce más conocidos y pierde parte del rechazo. Ridge también puede ganar recall pagando con falsas aceptaciones, especialmente con Large y ocho ejemplos. La comparación confirma que calibrar mejora el comportamiento en este conjunto, y justifica mantener Small con vecinos/prototipos como punto de partida. El benchmark no estima rendimiento general en objetos domésticos, instancias concretas o vídeo. Los tiempos se midieron en Chromium Linux y no representan el iPhone.

## Reproducir

Descarga y extrae el conjunto en un directorio dedicado. Descarga el [peso público MobileNetV3 Large](https://storage.googleapis.com/mediapipe-models/image_embedder/mobilenet_v3_large/float32/1/mobilenet_v3_large.tflite). No necesitan autenticación. SHA-256 del archivo de imágenes `4c54ace7911aaffe13a365c34f650e71dd5bf1be0a58b464e5a7183e3e595d9c`. SHA-256 de Large `11af3c560dfeed7737cb4c03c23bf52a8403020784192d4dea0b74862a12828d`. [Tarjeta de pesos y licencia](https://huggingface.co/litert-community/MediaPipe-ImageEmbedder-MobileNet-V3-Large)

```sh
npm ci
npx playwright install chromium
npm run dev -- --host 127.0.0.1 --port 3100
```

En otra terminal, desde el mismo checkout:

```sh
node experiments/benchmark.mjs /ruta/flower_photos /ruta/mobilenet_v3_large.tflite /ruta/resultados.json
```

Cambia `AXIOM_BENCH_URL` si usas otro host. La latencia exacta varía con navegador y hardware.
