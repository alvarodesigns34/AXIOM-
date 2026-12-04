# P-M1 · Verificación sintética

Motor `4d57ad6`, integración `6cededb`, Node 24.22.3 y Xeon Platinum 8573C. El ensayo completo consumió **30,77 s de CPU**, **28,70 s de reloj** y **279,5 MiB de RSS máxima**. Las siete pruebas unitarias y la comprobación estricta de tipos pasan. La prueba de Monte Carlo con 1.800 perturbaciones compara las varianzas de las dos coordenadas con el cálculo jacobiano. [Resultados numéricos](medicion-ps1.json)

## Simulaciones propias con SNR alto

1.000 simulaciones por modelo, semilla `20261204`. Cada caso usa 31 tiempos, una homografía perturbada, ruido en marcas de 0,15 px, ruido de observación de 0,75 px y *jitter* interior de 0,2 ms. La cobertura se mide para cada parámetro al ajustar la familia generadora, incluso cuando el selector se abstiene. Es una evaluación sintética separada de P-S1.

| Familia | Rango de cobertura 95 % por parámetro | Selecciones correctas / 1.000 | Incorrectas | Abstenciones | Acierto entre selecciones emitidas |
| --- | ---: | ---: | ---: | ---: | ---: |
| MRU | 93,7–95,2 % | 598 | 60 | 342 | 90,9 % |
| MRUA | 94,4–96,1 % | 990 | 0 | 10 | 100,0 % |
| Proyectil | 94,4–96,3 % | 632 | 38 | 330 | 94,3 % |
| Péndulo | 94,5–95,7 % | 993 | 0 | 7 | 100,0 % |

Los 20 parámetros cumplen el intervalo de cobertura 92–98 %. El mayor estadístico absoluto de sesgo es **2,19** en la amplitud A del péndulo, significativo de forma nominal a 0,05. Ninguno supera la corrección de Bonferroni para los 20 contrastes al 5 % familiar. Las cifras de sesgo y cobertura corresponden al supuesto de cámara plana y ruido conocido del generador.

**La selección queda por debajo del criterio global.** La tasa de aciertos sobre todos los casos de SNR alto es **80,3 %**. MRU y proyectil incumplen el 90 % sobre el total, a pesar de que la precisión entre las selecciones emitidas supera el 90 % en ambos. El mayor motivo de abstención es ΔAIC < 2 (335 y 325 casos, respectivamente). Cuando la familia simple es cierta y la alternativa añade dos parámetros, en el caso regular la diferencia de AIC se aproxima a 4 menos una χ² de dos grados de libertad. Elevar la SNR del movimiento por sí solo no elimina la ambigüedad entre familias anidadas. La regla se conserva.

## Comparación con los 300 casos P-S1

Se leyó el banco auditado con el índice SHA-256 `154e43840b0e971108034d6642e69c4ac8891815d40db53ad9a2033725f5793b`. La verdad interviene únicamente al medir. En los **30 casos sin escala** hubo **cero salidas métricas**. Los 270 restantes produjeron estadísticas diagnósticas. Eso incluye modelos que se abstienen de seleccionar y casos donde el laboratorio anterior prefería rechazar la medición.

| Caso P-S1 | Válidas base → motor | Cobertura base ±2σ → IC 95 % motor | P90 error relativo base → motor | Selección correcta / 45 con escala |
| --- | ---: | ---: | ---: | ---: |
| Reposo | 44 → 45 | 81,8 → 86,7 % | 6,4 → 6,4 % | 16 |
| MRU | 40 → 45 | **50,0 → 97,8 %** | **27,8 → 44,1 %** | 9 |
| MRUA | 38 → 45 | 50,0 → 97,8 % | 30,4 → 48,3 % | 33 |
| Proyectil | 8 → 45 | 50,0 → 97,8 % | 24,4 → 24,8 % | 22 |
| Péndulo | 42 → 45 | 100,0 → 93,3 % | 1,3 → 1,4 % | 35 |
| Caída con arrastre | 21 → 45 | 38,1 → 93,3 % | 32,1 → 218,2 % | Fuera del catálogo |

La columna de velocidad usa la misma magnitud que la línea base, la norma de las pendientes por eje a lo largo de toda la trayectoria. Los protocolos difieren en sus filtros y en las muestras que entran al ajuste, por lo que la tabla describe el mismo banco con denominadores distintos. En **MRU** la mediana del error relativo es 1,71 % frente a 1,6 %. El ajuste físico alternativo de MRU ponderado dio p90 de 17,6 % y cobertura 68,9 %. La velocidad media con propagación de esquinas supera la cobertura de referencia, con una cola de error peor. Por tanto **P-M1 cumple parcialmente** en P-S1 y aún no justifica cifras fiables de forma general.

La extrapolación con marcas pequeñas y ruido alto puede amplificar el error de perspectiva. Además, 33 caídas con arrastre obtuvieron un modelo aproximado del catálogo y solo 12 dieron abstención. Los resultados apuntan a validar el rango geométrico y el soporte del catálogo antes de mostrar la estimación en producto. Las métricas se obtuvieron en simulación, sin cámaras ni dispositivos físicos. [Línea base](../../docs/axiom3/medicion-laboratorio-ps1.md)
