# P-M1 · Motor de movimiento planar

Motor TypeScript sin DOM ni dependencias. Se ejecuta localmente sobre puntos y tiempos, y conserva la distinción entre observaciones de imagen y estimaciones en unidades SI. La integración con el laboratorio de la app corresponde a P-I1.

## Interfaz

- `geometria.ts` exporta `magnitud`, `coordenadas`, `calibrar`, `rectificar`, `incertidumbreLineal` e `incertidumbreMonteCarlo`. Cada marca contiene el punto en píxeles, sus coordenadas conocidas en metros y la desviación estándar de los clics en píxeles. DLT normaliza ambos conjuntos de puntos según Hartley, estima el autovector mínimo y desnormaliza. La covarianza corresponde a los nueve coeficientes por filas de `imagenAPlano` con un pivote de escala fijo. El error de reproyección se expresa como RMS en píxeles. Con cuatro marcas el DLT interpola, por lo que un RMS cercano a cero es compatible con error de calibración. Una marca de control ajena al ajuste permite una comprobación adicional.
- `movimiento.ts` exporta `analizar(calibracion, observaciones, ruido, opciones)`. Usa mínimos cuadrados generalizados. La covarianza combina ruido independiente de visión y tiempo con la perturbación compartida de las esquinas. La corrección de rango bajo de Woodbury evita formar la matriz completa de todos los fotogramas. Los parámetros se refieren al punto medio de los tiempos observados.
- Los candidatos son reposo, MRU, MRUA y, con `planoVertical: true`, un modelo parabólico para pelotas en un plano de gravedad conocida y un péndulo amortiguado de ángulo pequeño. El eje vertical métrico crece hacia arriba. La búsqueda inicial del péndulo cubre 1–20 rad/s, con resolución limitada por muestreo. El ajuste devuelve residuos, χ², grados de libertad, valor p orientativo, AIC, covarianza e IC al 95 %. Si ΔAIC < 2 se abstiene. También se abstiene de seleccionar si el mejor ajuste tiene p < 0,01.
- `velocidadMedia` es la norma de las pendientes por eje del ajuste lineal sin ponderación para toda la trayectoria. Permite cotejar la magnitud de PS‑1 con el laboratorio actual. Cada ajuste paramétrico que tiene componentes de velocidad devuelve además su propia `velocidad` instantánea en el tiempo de referencia. Para rapideces cercanas a cero, los límites usan un círculo conservador que contiene la elipse conjunta de las dos pendientes.
- La ausencia de escala produce `sin_escala`, sin salida métrica. Los tipos marcan `px`, `m`, `s`, `m/s`, `m/s²`, `rad/s` y `1/s`. El valor `seleccion` es una hipótesis estadística sobre la trayectoria observada. Los ajustes individuales son diagnósticos y pueden fallar la bondad o aproximar un fenómeno ausente del catálogo.

```sh
node --test --experimental-strip-types fabrica/motor/*.test.ts
node --experimental-strip-types fabrica/motor/medir.ts
```

El motor supone perspectiva plana, escala fija, cámara inmóvil y ruido de entrada estimado. El Monte Carlo perturba las marcas y el punto con la misma hipótesis de ruido que la aproximación lineal. La covarianza de los ajustes es local y la prueba χ² depende de la calibración del modelo de ruido. La extrapolación fuera de la zona calibrada y el movimiento fuera del plano pueden dar resultados inestables. La integración debe conservar una comprobación geométrica independiente y mostrar las condiciones de validez. [Protocolo de simulación](../simulaciones/README.md) · [Resultados](resultados.md)

## P-M1b · Entrada sin ruido conocido

La integración P-I1 puede llamar a `calibrarToques(toques)` y después a `analizarObservaciones(calibracion, observaciones, opciones)` desde `ruido.ts`. Un toque único usa la hipótesis de 2,5 px por eje y los toques repetidos estiman dispersión. El motor calcula el ruido de detección y de tiempo a partir de la serie. Puede recibir la cadencia nominal del vídeo como `fps`. Las coordenadas de toque se pasan en el sistema de píxeles de la imagen procesada.

Para la velocidad media usa `presentacion`. Si permite mostrar la cifra, presenta la unidad y el intervalo. Con escala inválida o insuficiente, usa el motivo devuelto por la calibración. Con un intervalo ancho, el texto es «medida poco precisa». La hipótesis de movimiento tiene su propia abstención. La cota de ruido para un toque es una hipótesis de ingeniería por comprobar en dispositivo. El valor p con escala estimada sobre los mismos residuos es orientativo.

```sh
node --test --experimental-strip-types fabrica/motor/*.test.ts
node --experimental-strip-types fabrica/motor/medir.ts --sin-oraculo
```

[Regla fijada antes de medir](protocolo-pm1b.md) · [Mediciones sin oráculo](resultados-pm1b.md)
