# C3 · Primer prototipo real de T1 con CORe50 A0

**La semilla 17 obtuvo 54,1 % de precisión entre las sugerencias aceptadas en desarrollo** (40/74). En calibración, el umbral prerregistrado había alcanzado 95,2 % (59/62). La caída se observó en la sesión e instancia de desarrollo, con el umbral congelado. El prototipo se registra como experimento. La reproducción independiente corresponde al integrador.

## Datos y paridad

A0 es la entrega `cf0aa9c4929f7c09652ae1f1a7e0468cd1cdbdab`, integrada en `340900bf92d505013f3fed4b62f48b63ad845fbe`; la receta y los ficheros de referencia proceden de `00f816fbd6350996db46b2813b16d90d21f12087`. El punto de integración comprobado fue `d28e597c3ec41fcffcd901fbb23f064e9b506722`. Se usó esa revisión de A0 y el extractor de producción `dinov2s-q8@1.0.0`. La ejecución no incorporó A0.1.

Se regeneraron y comprobaron por SHA-256 los 400 fotogramas autorizados. La receta A0 intacta terminó con el mensaje documentado `Desviación de vectores sobre la referencia (norma=0.52770, comp=0.77180)`. Antes de entrenar, `paridad_paquete.py` devolvió **`ok: true`**, datos idénticos y 400 vectores dentro de la envolvente. La desviación máxima de norma fue 0,52770 y la de componente 0,77180; 0/400 filas cumplieron la tolerancia original de 1e-3. La única adaptación de la descarga fue el transporte HTTP a través del proxy autorizado de Cloud. [Paridad completa](paridad.json) · [Entrega regenerada](entrega.json) · [Cabecera e integridad de vectores](vectores.json)

| Partición | Sesiones | Instancias por categoría | Filas |
| --- | --- | --- | ---: |
| Ajuste | 1, 2, 4, 5, 6 | 1–3 | 240 |
| Calibración | 8 | 4 | 80, 64 conocidas + 16 desconocidas |
| Desarrollo | 9 | 5 | 80, 64 conocidas + 16 desconocidas |

El vocabulario de sugerencias cubre **8/121 clases activas (6,6 %)**: adaptador de enchufe, bombilla, gafas, lata, mando, móvil, taza y tijeras. Pelota y rotulador son las dos clases desconocidas del protocolo. Cada una aporta ocho fotogramas por partición de medición. La cobertura de sugerencias es una métrica distinta del número de categorías modeladas. Ocho fotogramas de una misma instancia física no equivalen a ocho instancias independientes.

## Las cinco semillas

La semilla 17 quedó fijada para exportación antes de medir. La cabeza promedia prototipos sobre un CLS por instancia y sesión de ajuste y usa similitud coseno. El umbral elige la máxima cobertura observada con al menos 95 % de precisión en calibración. Solo se usaron las particiones A0 autorizadas. Las métricas se publican sin sellar (`sellado: false`).

| Semilla | Partición | Umbral | Cobertura | Precisión | Abstenciones | AUROC | ECE | Exactitud equilibrada | Peor clase |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 17 | Calibración | 0,468246 | 77,50 % | 95,16 % | 18/80 | 0,979 | 0,172 | 89,84 % | Bombilla 75,0 % |
| 17 | Desarrollo | 0,468246 | 92,50 % | 54,05 % | 6/80 | 0,885 | 0,267 | 43,75 % | Pelota 12,5 % |
| 29 | Calibración | 0,486978 | 75,00 % | 95,00 % | 20/80 | 0,979 | 0,135 | 91,41 % | Mando 50,0 % |
| 29 | Desarrollo | 0,486978 | 85,00 % | 58,82 % | 12/80 | 0,924 | 0,312 | 56,25 % | Mando 12,5 % |
| 43 | Calibración | 0,461253 | 76,25 % | 95,08 % | 19/80 | 0,979 | 0,145 | 89,06 % | Mando 62,5 % |
| 43 | Desarrollo | 0,461253 | 91,25 % | 54,79 % | 7/80 | 0,929 | 0,290 | 50,00 % | Mando 25,0 % |
| 61 | Calibración | 0,454739 | 77,50 % | 95,16 % | 18/80 | 0,978 | 0,155 | 92,97 % | Mando 62,5 % |
| 61 | Desarrollo | 0,454739 | 95,00 % | 52,63 % | 4/80 | 0,950 | 0,304 | 43,75 % | Mando 12,5 % |
| 89 | Calibración | 0,435261 | 78,75 % | 95,24 % | 17/80 | 0,988 | 0,141 | 90,63 % | Mando 75,0 % |
| 89 | Desarrollo | 0,435261 | 95,00 % | 56,58 % | 4/80 | 0,907 | 0,246 | 46,09 % | Mando 12,5 % |

En desarrollo, la precisión entre semillas fue 52,63 %–58,82 %, con mediana 54,79 %. En la semilla exportada solo se rechazaron **4/16** desconocidos. Su AUROC 0,885 indica que la puntuación conserva capacidad de ordenar conocidos y desconocidos en esta muestra. El umbral fijado y la calibración transferida dieron demasiadas sugerencias erróneas. Esta prueba combina cambio de sesión e instancia, por lo que no identifica cuánto aporta cada factor. [Resultado completo por semilla y clase](resultado.json) · [Mínimos, medianas, máximos y abstenciones](resumen-semillas.json)

## Robustez y coste

Con la cabeza JSON congelada, se recalcularon los 160 CLS autorizados de calibración y desarrollo con lote 1 en la misma CPU y ORT, frente al lote 16 original. En desarrollo, el coseno mínimo fue **0,9836** y la mediana **0,9916**. Cambiaron **9/80 decisiones** y **2/80 abstenciones**. La precisión pasó de 54,05 % a 59,46 % con la misma cobertura de 92,5 %. En calibración no cambiaron decisiones. Es una sensibilidad al lote estudiada en esta máquina, sin reajuste ni estimación para iPhone. [Robustez con métricas completas](robustez.json)

| Chromium WASM, 1 hilo | p50 | p90 |
| --- | ---: | ---: |
| Extractor de producción | 390,00 ms | 451,03 ms |
| Extractor + cabeza ONNX exacta | 404,85 ms | 425,11 ms |

12 repeticiones, 3 calentamientos, mismo proceso y rotación de orden. Los tiempos incluyen la preparación del tensor. El cociente p90 de esta sesión fue 0,943×. La dispersión de la máquina compartida limita la interpretación de la diferencia. La prueba mide el ONNX, mientras que la integración prevista usa la cabeza JSON. [Muestras y hashes de la latencia](latencia.json)

| Paso | CPU (s) | Pared (s) | RSS máxima (KiB) |
| --- | ---: | ---: | ---: |
| Creación del entorno e instalación limpia repetida de A0 | 16,81 | 19,90 | 119.080 |
| Regeneración por rangos + vectorización lote 16 | 34,28 | 64,38 | 388.748 |
| Paridad del integrador | 0,29 | 0,31 | 28.716 |
| Cinco semillas y latencia | 11,04 | 24,62 | 274.928 |
| Repetición del entrenamiento | 6,04 | 6,04 | 73.116 |
| Robustez de la cabeza congelada | 18,40 | 18,44 | 189.812 |

CPU Intel Xeon Platinum 8573C con AVX512-VNNI y AVX-VNNI. Python 3.12.14, NumPy 2.2.6, ONNX Runtime 1.24.4, Pillow 11.2.1 (A0), ONNX 1.20.1 y Chromium 156.0.8078.79 con ORT Web 1.31.1. Se recibieron 32.835.609 bytes por rangos y se guardaron 14.157.753 bytes de imágenes autorizadas. El total medido de los pasos de C3 con la instalación limpia repetida fue 86,86 s de CPU, dentro del presupuesto de F0, con 0 USD. RSS máxima medida con Linux `wait4`; se conserva el detalle por proceso. [Registro de ejecución](computo.json)

## Reproducción independiente

El entrenamiento se ejecutó en `921765879f6f8044dfd1d137edf2fa3616e038df` con árbol limpio y se repitió sobre el mismo A0 local. La repetición reprodujo byte a byte la cabeza JSON, el ONNX, la política del banco y el resultado de desarrollo. [Ficha y SHA-256 de los artefactos](../../../../coordinacion/registro/modelos/codex-t1-core50-prototipos-0.1.0.json)

Los comandos, la comprobación obligatoria y la adaptación de proxy están al final de las instrucciones de T1. Si otra CPU pasa la envolvente de A0 pero genera CLS distintos, conserva ambos hashes y compara las métricas. La coincidencia exacta del modelo entre entornos se ha verificado solo con el mismo paquete de vectores. [Instrucciones de T1](../README.md)
