# Resultados de desarrollo F0 · 3 de diciembre de 2026

Este informe conserva la primera ejecución de humo. [Seguimiento con pesos oficiales y preparación de T1](paridad/resultados-f0-oficial.md).

Ejecución con código en `71284350ae757842cf8fae9393cc45609f08077f` y árbol limpio, Linux x86-64, CPU AMD EPYC 9V74, Python 3.12.14, Node 24.22.3 y Chromium 156.0.8078.79. Datos de prueba procedurales. `sellado: false`.

- **C1** Inferencia de humo ONNX frente a NumPy, comprobación del esquema, ficha con hash y registro de entorno. Menos de un segundo de CPU.
- **C2** Exportación con la arquitectura oficial de Meta, inicialización de semilla 17 y sin checkpoint. La salida completa fp32 coincidió con PyTorch con tolerancia absoluta 0,0001. El CLS de q8 obtuvo coseno 0,999746 frente a PyTorch en la entrada de humo. Ambas variantes corrieron en Chromium y el menor coseno fp32/q8 fue 0,999762 en los seis dibujos. La comparación con el extractor de producción usando el checkpoint oficial sigue pendiente. La descarga HTTPS registró un 403.
- **C3** La cabeza sintética ejecutó las semillas 17, 29, 43, 61 y 89. Verificó la separación de 54 filas sintéticas de ajuste, 12 de calibración y 12 de desarrollo, las comprobaciones de privacidad y los rechazos de las sesiones 10–11. El ONNX coincidió con NumPy en las similitudes de desarrollo en tolerancia absoluta 0,00001. Los números de la separación artificial son comprobaciones del código. La calidad sobre CORe50 queda pendiente del paquete autorizado.
- **C4** ORT Web 1.31.1 WASM, un hilo, lote 1, 3 calentamientos y 12 repeticiones por variante, con rotación de orden. Los tiempos incluyen la preparación del tensor. En la segunda sesión incluyen también la decisión T1.
- **C5** Comparativa de arquitecturas y costes, con operadores observados para DINOv2 y ruta de exportación propuesta para detectores. [Estudio](arquitecturas/README.md)

| Sesión | Variante | p50 (ms) | p90 (ms) | p90 frente a su referencia |
| --- | --- | ---: | ---: | ---: |
| Exportación | Producción q8 | 283,40 | 343,22 | 1,00× |
| Exportación | fp32 de humo | 495,75 | 612,53 | 1,78× |
| Exportación | q8 de humo | 268,00 | 315,94 | 0,92× |
| T1 | Producción q8 | 292,70 | 318,02 | 1,00× |
| T1 | Producción q8 + cabeza de humo | 299,05 | 315,00 | 0,99× |

Las pequeñas diferencias de latencia de esta sesión son compatibles con la variabilidad de la máquina compartida. La ejecución comprueba el banco y los grafos. Quedan pendientes G7 sobre candidatos exactos y toda medición en iPhone.

| ONNX | Bytes | SHA-256 |
| --- | ---: | --- |
| fp32 de humo | 86.346.186 | `721ca00a14930d1893e28227185686e875504b2a9db18dfdaa51c31b74fcf389` |
| q8 de humo | 22.967.264 | `6b921a6a9e95b8501f5c3c129a8cedeb2b503b9bc57d951156a7efb4880db25b` |

La exportación de humo consumió 12,15 s de CPU del proceso medido. Las dos sesiones de Chromium tardaron 31,33 s de pared en total. El validador de coordinación y carril, 7 pruebas de coordinación de Node y 3 pruebas de utilidades comunes de Python pasaron. La instalación de dependencias se verificó con `npm ci` y `pip check`. Las pruebas de producción de la PWA y S1–S4 quedan fuera de esta entrega.
