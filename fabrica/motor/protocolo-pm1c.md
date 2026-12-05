# P-M1c · Prerregistro experimental

Fecha 2026-12-05, base integrada `4b715bc`. El banco conserva los criterios de P-M1b: IC95 del 92–98 %, selección MRU ≥ 90 % en SNR alto, ninguna fuga métrica sin escala y cifra solo con el IC95 dentro de ±25 % de la estimación. No se modifica la integración existente.

## Método

- **Selección.** En ajustes anidados se exige una mejora de χ² mayor que 5,991464547 para dos parámetros extra y 9,487729037 para cuatro (nivel nominal 0,05) para mantener el modelo complejo frente a un submodelo admisible con p ≥ 0,01. Relaciones fijadas: reposo ⊂ MRU, reposo ⊂ MRUA, MRU ⊂ MRUA y proyectil de gravedad fija ⊂ MRUA. Se aplica a pares con la misma covarianza. Entre hipótesis supervivientes se conserva la diferencia de AIC de 2 y el veto de mal ajuste a 0,01. Es un contraste aproximado porque se ha estimado la covarianza. Se conservan todos los ajustes y sus diagnósticos.
- **Esquinas repetidas.** En el modo experimental de coordenadas continuas, con al menos dos marcas independientes por esquina y dispersión positiva, se usa la desviación agrupada de la media por eje. Se propaga la contribución por esquina con un factor t(ν,0,975)/1,95996, usando la aproximación de Cornish–Fisher de tercer orden y ν = 2Σ(nᵢ−1). El intervalo total sigue siendo una aproximación por propagación lineal. La corrección trata la incertidumbre de la escala estimada y retira el suelo arbitrario de la media cuando la dispersión es medible. Si las marcas coinciden por cuantización o faltan repeticiones, se usa la variante P-M1b. P-S1 tiene una marca por esquina, con 2,5 px por eje como prior. La homografía interpola esas cuatro marcas y no informa sobre la dispersión. Se mantiene la propagación conservadora cerca de velocidad cero.
- **Detección y tiempo.** Se conserva el estimador P-M1b. La estimación inicial y el refinamiento de residuos usan el ajuste de menor AIC de ambos métodos.

## Bancos congelados

- P-S1 original, una marca por esquina, sin parámetros de ruido en inferencia, con desglose por modelo y, aparte, el estrato casi ideal del generador (σ de detección ≤ 0,7 px, etiqueta usada solo para el informe). El 64,4 % de la auditoría se compara sobre los 45 MRU con escala.
- Banco propio de P-M1b, semilla 20261204, 1.000 simulaciones por familia, sin oráculo. Se informa también la variante con cuatro marcas por esquina. La primera es la del banco original y las tres añadidas son independientes con el mismo proceso de ruido, semilla separada 20261205. La inferencia recibe las marcas, sin σ verdadera. Se conservan resultados de cobertura, selección, presentación y coste de las dos variantes, incluso cuando fallan.
