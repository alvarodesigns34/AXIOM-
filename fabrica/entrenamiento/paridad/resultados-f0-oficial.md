# C2 · Paridad de desarrollo con DINOv2-S oficial

El entorno Cloud permitió descargar el checkpoint Apache-2.0 de Meta. La ficha fija sus 88.283.115 bytes y el SHA-256 `b938bf1bc15cd2ec0feacfe3a1bb553fe8ea9ca46a7e1d8d00217f29aef60cd9`. Las dos repeticiones finales, desde el commit `1c110b5` y con el árbol limpio, regeneraron los ONNX byte por byte. [Origen y licencia](../../../coordinacion/registro/modelos/codex-dinov2s-oficial-1.0.0.json)

## Protocolo y resultado

Se procesaron seis dibujos de objetos con el preprocesado Canvas de producción. Cada ensayo ejecutó la referencia identificada por su SHA-256, fp32 y una variante de q8 en la misma sesión de Chromium Linux 156, ORT Web 1.31.1 WASM con un hilo, lote 1, 3 calentamientos y 12 repeticiones. La exportación en CPU fijó la semilla 17, el opset 17 y la forma de entrada `[1,3,224,224]`. La salida completa de fp32 coincidió con PyTorch con tolerancia absoluta 0,0001.

| Variante q8 | Bytes ONNX | Coseno mínimo con producción | Coseno mínimo con fp32 | Umbrales de C2 |
| --- | ---: | ---: | ---: | --- |
| Dinámica completa | 23.221.892 | 0,963412 | 0,925002 | Falla frente a fp32 |
| Dinámica sin QKV | 39.058.041 | 0,928324 | 0,872775 | Falla frente a fp32 |
| Dinámica solo MLP | 44.328.704 | 0,952485 | 0,923908 | Falla frente a fp32 |
| Dinámica simétrica | 23.242.900 | 0,967563 | 0,941194 | Falla frente a fp32 |
| Dinámica en los últimos ocho bloques | 44.362.847 | 0,910301 | 0,996768 | Pasa |
| Solo pesos int8, cálculo fp32 | 23.124.481 | 0,913070 | 0,999145 | Pasa |

El mínimo **fp32 frente a producción fue 0,911264** en todas las sesiones. Se mantuvieron los umbrales de 0,90 para fp32/producción, 0,85 para q8/producción y 0,95 para fp32/q8. Los cosenos altos con producción en algunas variantes convivieron con mayor distancia al fp32 oficial. Ambos contrastes son necesarios para detectar ese comportamiento.

La variante de los últimos ocho bloques tuvo un p90 de **1,20× y 1,36×** frente a sus respectivas referencias. La de solo pesos tuvo **1,94× y 2,27×**. Los ensayos exploratorios pudieron compartir carga. Las repeticiones finales se ejecutaron en serie. Los dos resultados de paridad permiten verificar la receta de C2. La latencia sigue abierta para G7 y la calidad de reconocimiento requiere una evaluación independiente. Cada ONNX experimental tiene su propio espacio vectorial.

Las fichas registran forma, licencia y huella de fp32 y de las dos variantes que pasaron. Los pesos quedan en directorios ignorados. La evidencia JSON incluye las mediciones de cada sesión, los tamaños, los SHA-256, la procedencia y las comprobaciones de umbral. [Evidencia de C2](resultados-f0-oficial.json)

## Preparación de C3

La entrega de CORe50 sigue pendiente del carril de datos. El flujo completo se ejecutó con vectores artificiales en un árbol limpio e incluyó cinco semillas, rechazo de las sesiones 10–11, verificación de archivos de entrada y comparación NumPy/ONNX. También se verificó la misma entrada con el manifiesto y los vectores reordenados, la elección del umbral en 200 casos por búsqueda exhaustiva y la decisión entre puntuaciones float32 adyacentes. La semilla exportada calibra y mide con las puntuaciones de ORT CPU. Chromium comprobó la ejecución del ONNX y su política junto al extractor de referencia. El modo real se detuvo al faltar `entrega.json` y no creó una salida. [Flujo de T1](../t1/README.md)

Tras sincronizar los contratos del integrador, T1 ajusta en sesiones 1, 2, 4, 5 y 6, calibra en 8 y mide desarrollo en 9. El humo también verifica el rechazo de las cuatro sesiones selladas (3, 7, 10 y 11) y de una ruta con prefijo sellado. Las cuatro carpetas de código tienen una receta auditable y T1 emite `cabeza.json` con el contrato de la app, fuera de producción.

## Reproducción de las recetas

Se ejecutó `auditar_receta` del integrador sobre `6fe53ec` con un entorno virtual Python nuevo por receta. Las cuatro pasaron con tolerancia 0,005. El humo consumió 1,14 s de CPU en plantilla, 1,48 s en T1, 18,64 s en paridad y 5,88 s en latencia según el auditor. También pasaron los dos validadores, 10 pruebas de Node y 6 pruebas de Python. La auditoría de C3 usó vectores artificiales.
