# F2-T2-P · Resultados del escalón residual con fixtures

Ejecutor `e1ed257`. Las cinco semillas (17, 29, 43, 61 y 89) se ajustaron sobre 384 vistas de 128 instancias artificiales. Se reservaron 64 instancias, cada una con una vista de memoria y otra de consulta. Cada semilla exportó 590.288 bytes de ONNX y un identificador de espacio distinto. Error máximo absoluto Python–ONNX 7,46 × 10⁻⁸. Se ejecutaron 256 inferencias unitarias por semilla con un hilo de ONNX Runtime CPU.

| Medición | Resultado |
| --- | ---: |
| CPU total para las cinco semillas y controles | 3,25 s |
| RSS de pico | 78.160 KiB |
| Disco máximo de exportaciones temporales | 3.541.728 bytes |
| p50 unitario, rango entre semillas | 0,0133–0,0136 ms |
| p90 unitario, rango entre semillas | 0,0137–0,0248 ms |
| p95 unitario, rango entre semillas | 0,0144–0,0285 ms |
| Inicialización, rango entre semillas | 0,92–3,35 ms |

La retención de categorías y la recuperación de instancia fueron 64/64 antes y después en las cinco semillas. El fixture tiene un techo de 100 % en la referencia y no estima una mejora. El control adverso colapsó la representación y redujo la exactitud de categorías de 64/64 a 8/64 y la recuperación de instancia a 1/64. Se detectaron 56 degradaciones y se rechazó la promoción simulada. Las cinco proyecciones principales conservaron la caché original y restauraron su identificador de espacio en el rollback de prueba.

La medición no incluye el extractor, el dispositivo, WASM ni un volumen de entrenamiento real. Se usaron únicamente vectores generados en memoria, con cero descargas. Los hashes, las diferencias y los tiempos por semilla se conservan en el JSON. [Medición agregada](medicion-t2-escalon1-fixtures.json) · [Borrador y migración](plan-t2-escalon1-borrador.md)
