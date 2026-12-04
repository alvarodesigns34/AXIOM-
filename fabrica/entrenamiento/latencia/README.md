# C4 · Latencia en Chromium WASM

Desde la raíz usa Node 24, `npm ci` y un Chromium del sistema. Con el ONNX y la política del [humo T1](../t1/README.md):

```sh
base=fabrica/entrenamiento
node "$base/latencia/medir.mjs" --chromium /usr/bin/chromium \
  --cabeza "$base/salida/t1-humo/cabeza.onnx" \
  --politica "$base/salida/t1-humo/politica.json" > "$base/salida/latencia-t1-humo.json"
```

Para otro extractor usa `--extractor RUTA` una o dos veces. El banco exige artefactos en `salida/`; arranca un servidor temporal de loopback y lo cierra al terminar. Usa ORT Web 1.31.1 WASM con un hilo, la referencia verificada por SHA-256, lote 1 y seis dibujos deterministas. Replica el redimensionado directo con Canvas de calidad alta y la normalización RGB de la app. Rota el orden y ejecuta los modelos en serie, en una misma página y proceso de Chromium.

Los tiempos incluyen preprocesado Canvas, inferencia, extracción del CLS y, para T1, la cabeza y su decisión. Excluyen iniciar Chromium, descargar y compilar el modelo y los calentamientos. Guarda el p50 y p90 por interpolación lineal, p90 relativo a producción, muestras brutas, huellas, versiones y coseno de CLS. Trece milisegundos de diferencia en una sola sesión pueden reflejar carga compartida. Para evaluar G7, repite sobre el candidato exacto y reporta cada variante y sesión por separado. El banco utiliza Chromium Linux y no mide iPhone.

## Extensiones de F0

`--cabeza-json RUTA` añade la implementación TypeScript real al banco. Se puede combinar con `--cabeza` y `--politica` para medir la misma cabeza en ONNX y JSON. Además de p50/p90, el JSON informa p95, inicialización, muestras del coste de la cabeza aislada, diferencia temporal emparejada frente a referencia, estabilidad por dibujo repetido y hash/tamaño del artefacto. El delta de extremo a extremo incluye ruido de la máquina. Las muestras de memoria son heap CDP y RSS/pico por proceso Chromium en Linux, con infraestructura del navegador incluida.

`--lotes 1,2,8` ejecuta la referencia poniendo las mismas vistas en lotes, con seis rotaciones de compañeros. Publica el coseno completo, el máximo por componente, el coste por lote y las discrepancias de la cabeza JSON si está presente. `--captura-r8 RUTA_NUEVA` permite repetir los primeros dos dibujos en CPU con el tensor Canvas exacto. La prueba `humo.py` valida JSON contra ONNX y contrasta ORT CPU contra WASM, sin conservar tensores en Git. La latencia y la memoria se miden en Chromium Linux; no hay mediciones de iPhone en esta receta.
