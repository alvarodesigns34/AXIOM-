# P-M1b · Medición sin ruido conocido

La regla de presentación y el procedimiento quedaron fijados en `2df320d` antes de medir. Código del ensayo `a5705db`, integración `78bd439`. El comando `node --experimental-strip-types fabrica/motor/medir.ts --sin-oraculo` tardó **60,38 s de CPU**, **58,09 s de reloj** y alcanzó 279,0 MiB de RSS en Linux, Node 24.22.3 y Xeon Platinum 8573C. El motor recibió coordenadas, tiempos observados y las cuatro referencias métricas disponibles. La verdad se usó para puntuar. [Protocolo previo](protocolo-pm1b.md) · [Resultados numéricos](medicion-pm1b.json)

## P-S1

| Familia | IC 95 % cubre la velocidad verdadera | Cifras mostradas / con escala | Cobertura de las cifras mostradas | Error relativo p90 total | Error relativo p90 mostrado |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reposo | 36 / 45 | 0 / 45 | — | 6,4 % | — |
| MRU | 45 / 45 | 24 / 45 | 24 / 24 | 44,1 % | **5,9 %** |
| MRUA | 45 / 45 | 12 / 45 | 12 / 12 | 48,3 % | **3,9 %** |
| Proyectil | 45 / 45 | 23 / 45 | 23 / 23 | 24,8 % | **5,0 %** |
| Péndulo | 44 / 45 | 34 / 45 | 34 / 34 | 1,4 % | **1,2 %** |
| Caída con arrastre | 44 / 45 | 4 / 45 | 4 / 4 | 218,2 % | **8,6 %** |

Hubo 0 salidas métricas en 30 casos sin escala. En los 270 con escala, la regla mostró 97 cifras y marcó 173 como poco precisas. El percentil mostrado describe solo ese subconjunto. Con cuatro casos publicados de caída, el p90 aporta poca evidencia sobre esa familia y no valida un modelo de arrastre. El error relativo sigue la línea base, con denominador mínimo de 0,05 m/s.

El resultado de aceptación es **parcial**. En MRU, MRUA y proyectil la cobertura observada de 45/45 rebasa el límite del 98 %. Con solo 45 casos por familia ese resultado tiene incertidumbre: el intervalo de Wilson al 95 % para 45/45 es aproximadamente 92,1–100 %. En reposo la cobertura diagnóstica fue del 80 % y la regla suprimió todas las cifras. Las medianas de ruido estimado de MRU fueron 1,35 px y 1,41 ms. [Línea base PS‑1](../../docs/axiom3/medicion-laboratorio-ps1.md)

## Monte Carlo propia

El banco mantuvo las 1.000 simulaciones por familia, la semilla y el generador del ensayo anterior. Se midió cada parámetro al ajustar la familia generadora y la exactitud de selección sobre todas las simulaciones, incluidas las abstenciones.

| Familia | Cobertura de velocidad media | Cobertura por parámetro | Selección correcta | Abstenciones |
| --- | ---: | ---: | ---: | ---: |
| MRU | 100 % | 100 % | 64,4 % | 30,0 % |
| MRUA | 100 % | 98,8–100 % | 100 % | 0,0 % |
| Proyectil | 100 % | 100 % | 100 % | 0,0 % |
| Péndulo | 94,6 % | 94,8–100 % | 100 % | 0,0 % |

La selección global fue del 91,1 %, con MRU todavía por debajo del 90 %. Los errores de MRU fueron 5,6 % y el resto de sus casos sin acierto se abstuvo por AIC. Aquí el generador perturbaba las esquinas con 0,15 px y el flujo de uso manual asigna 2,5 px. Esa diferencia explica en parte la cobertura excesiva de parámetros sensibles a la escala y de la velocidad media en tres familias. Los bancos no cuantifican el error táctil real, variaciones de cadencia en un dispositivo ni sesgos por una cámara en movimiento. El valor p tras estimar el ruido con los mismos residuos debe interpretarse como orientativo. En una siguiente validación se puede recoger un conjunto independiente de toques repetidos y estimar la dispersión de la interfaz real antes de sustituir la hipótesis de 2,5 px. Se conserva el umbral de presentación y no se recalibró con PS‑1. [Resultados completos](medicion-pm1b.json)
