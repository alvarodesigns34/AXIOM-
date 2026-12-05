# P-M1c · Medición sin oráculo

Prerregistro `de0f861` con corrección de los grados de libertad en `310e84c`, antes de medir. Implementación `a7b475b`. Los criterios y la regla de presentación siguen vigentes. La variante es optativa en la API.

## Banco propio, SNR alto

| Familia (1.000 por fila) | Selección correcta, una marca | Selección, cuatro marcas | Cobertura IC95 de velocidad, una marca | Cobertura, cuatro marcas |
| --- | ---: | ---: | ---: | ---: |
| MRU | 943/1.000 | 929/1.000 | 100,0 % | 95,9 % |
| MRUA | 1.000/1.000 | 1.000/1.000 | 100,0 % | 94,6 % |
| Proyectil | 1.000/1.000 | 948/1.000 | 100,0 % | 94,3 % |
| Péndulo | 1.000/1.000 | 1.000/1.000 | 94,6 % | 94,6 % |

Con una marca el MRU sube de 64,4 % a 94,3 %. Las selecciones incorrectas siguen siendo 56; las abstenciones pasan de 300 a 1. Con cuatro marcas independientes, la cobertura de velocidad entra en 92–98 % en las tres familias objetivo. El JSON contiene también resultados de parámetros individuales, que pueden tener coberturas diferentes.

## P-S1 integrado, una marca por esquina

| Familia | Selección correcta, P-M1b → P-M1c | Selección en estrato casi ideal | Cobertura IC95 de velocidad | Cifras mostradas | Error relativo p90 mostrado |
| --- | ---: | ---: | ---: | ---: | ---: |
| MRU | 7/45 → 15/45 | 4/10 | 45/45 | 24/45 | 5,86 % |
| MRUA | 39/45 → 39/45 | 9/10 | 45/45 | 12/45 | 3,92 % |
| Proyectil | 25/45 → 39/45 | 10/10 | 45/45 | 23/45 | 5,03 % |

Cero fugas en los 30 casos sin escala. En P-S1 la sobrecobertura persiste y el MRU sigue por debajo del criterio. Un diagnóstico sin oráculo sobre los 45 MRU mostró que los ocho ambiguos pasan a MRU, pero **29 siguen seleccionados como MRUA** y uno como reposo. El contraste ya exigió una mejora de χ² superior al corte en los casos clasificados como MRUA por encima de un MRU admisible. El resultado apunta a un problema adicional de especificación del modelo o de la incertidumbre bajo las geometrías de P-S1. La caída con arrastre queda fuera de las hipótesis implementadas y se clasificó erróneamente en los 45 casos con escala. La reducción de abstenciones debe evaluarse junto a ese fallo.

La mejora con repeticiones se verificó con marcas gaussianas independientes generadas en un plano fijo. Los resultados no establecen que las marcas táctiles reales sean independientes ni cuantifican sesgos de calibración. Con una sola marca por vértice, un DLT de cuatro puntos no identifica el ruido del toque. Para el siguiente diagnóstico, conservar P-S1 y pedir un banco independiente con repeticiones y geometría de referencia variada. El resultado P-M1c queda **parcial**.

```sh
node --experimental-strip-types fabrica/motor/medir.ts --pm1c
node --test --experimental-strip-types fabrica/motor/*.test.ts
```

Bancos principales: 73,95 s de CPU, 72,06 s de pared, 298.340 KiB RSS y 27.230 bytes de medición. Cero descargas. [Medición completa](medicion-pm1c.json)
