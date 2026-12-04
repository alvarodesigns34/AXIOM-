# Evidencia de preparación F0

Base sincronizada `65c4187`. Código de laboratorio `1b80266`, banco de Chromium `9b6a009`. Los resultados de C3 permanecen en su informe histórico. [C3 y reproducción independiente](../../../coordinacion/solicitudes/claude-20261203-c3-reproducido.md)

Se ejecutaron las dos recetas con el auditor del integrador y entornos virtuales Python nuevos. La tolerancia declarada se cumplió en todas las métricas de los dos humos. La última versión del laboratorio se volvió a reproducir tras añadir pares físicos, alineación por clase y fusión Q/V. Los tiempos CPU de la tabla son el cómputo de los procesos hijos registrado por el auditor; los tiempos de pared excluyen la instalación.

| Verificación | Resultado | CPU registrada | Pared |
| --- | --- | ---: | ---: |
| Laboratorio | 13 configuraciones, 5 semillas, E1–E6, 3 exportaciones, 3 pérdidas T2, 3 modos de cuantización, 1 región y lectura de 40.000×384 | 3,06 s | 3,01 s |
| Chromium | Huella de ONNX y política consistente, 0 cambios JSON/ONNX, 3 tamaños de lote, 2 pares nativo/WASM | 9,14 s | 47,54 s |

Pasaron los validadores global y de carril, 11 pruebas de Node y 6 de Python. El lanzador real de F2 rechazó la llamada en F0 antes de abrir el paquete de prueba inexistente o crear salidas. En F0 se cargaron fixtures de vectores y la referencia de producción registrada para inferencia sobre dibujos. El fixture de tamaño prueba carga y validación de 61,44 MB de matriz, sin entrenar a esa escala. Se usó CPU, 0 USD y ningún dato de candidatos o evaluaciones selladas.

## Observaciones del banco

Chromium Linux 156.0.8078.79, ORT Web 1.31.1 en WASM con un hilo, ocho mediciones por condición y un calentamiento. Las entradas representan dibujos procedurales. La cabeza T1 es de humo y el extractor es el exacto del registro.

| Condición | p50 (ms) | p90 (ms) | p95 (ms) |
| --- | ---: | ---: | ---: |
| Referencia | 366,45 | 371,77 | 375,94 |
| Referencia + ONNX | 357,30 | 381,60 | 381,60 |
| Referencia + JSON | 360,05 | 369,42 | 370,26 |

El p90 aislado de la cabeza fue 0,83 ms ONNX y 0,54 ms JSON; la inicialización de la cabeza fue 37,90 ms y 9,40 ms respectivamente en esta sesión. El máximo RSS de un proceso renderer fue 328.736 KiB e incluye el navegador y WASM, sin atribución a una sola cabeza. Las decisiones JSON y ONNX coincidieron en 8/8 y el mayor error en puntuación fue 8,99e-9. La diferencia de p90 total entre variantes está expuesta a la carga y al tamaño de la muestra; no permite inferir el rendimiento del iPhone.

En seis dibujos el coseno mínimo entre lote 1 y lote 2 fue 0,979167, y entre lote 1 y lote 8 fue 0,965903. Entre runtimes, para dos tensores Canvas idénticos en lote 1, el mínimo CPU/WASM fue 0,995446 y el máximo error L2 relativo 0,095781. Son diferencias observadas en el CLS completo. Por sí solas no predicen la calidad en datos reales ni equivalencia de un modelo candidato. [Muestras, hashes, RSS e inicialización](medicion-chromium-f0.json)

La apertura de datos reales y la promoción siguen el presupuesto y los criterios del integrador. [Plan y comando de arranque](README.md#arranque-de-t1-en-f2)
