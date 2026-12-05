# T1b 0.4.0 · Ensayo con fixtures

Prerregistro `0cf0faa`. Los entornos, métricas, hashes y la paridad Python/ONNX/TypeScript están en el informe generado por `ensayo_t1.py`. Se ejecutaron 13 configuraciones y cinco semillas por vocabulario. El ajuste lineal recibió ocho negativos Open Images sintéticos por fixture. Los negativos de calibración y desarrollo se generaron en grupos distintos. El caso CORe50 fuera del vocabulario se excluyó del ajuste.

| Control | Resultado |
| --- | --- |
| Negativo sintético confundible, puntuación máxima ridge | 1,13119 |
| Mismo caso al incluir la penalización | −0,00478 |
| 9 aciertos y 1 emisión fuera del vocabulario, precisión observada | 90,00 % |
| Las mismas predicciones con mezcla 35/49/16 | 41,67 % de precisión, ECE 0,65 |
| Fixture de 3 clases, 42 filas de desarrollo | Lineal, 100 % de cobertura correcta y precisión, ECE 0,01655, AUROC 1 |
| Fixture de 5 clases, 62 filas de desarrollo | Lineal, 100 % de cobertura correcta y precisión, ECE 0,01614, AUROC 1 |

La cobertura perfecta refleja la separación artificial entre los vectores del fixture de exportación. El control de emisiones erróneas muestra el efecto de la prevalencia y conserva el resultado negativo ponderado. El ensayo consumió 3,66 s de CPU y hasta 100.304 KiB de RSS Python. El informe ocupa 10.321 bytes. Los artefactos temporales del humo se eliminan al terminar. Descargas de datos y modelos: 0 bytes. No hay candidato entrenado.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 fabrica/entrenamiento/local/venv/bin/python \
  fabrica/entrenamiento/laboratorio/ensayo_t1.py
```

## Comprobación sintética a escala

El banco de 40.000 × 384 incluyó 5.600 negativos de ajuste en ocho clases artificiales fuera del vocabulario, 32 clases del vocabulario y ambos tipos de negativos en calibración cruzada. Consumió 35,55 s de CPU y 471.204 KiB de RSS. La matriz ocupó 61.440.000 bytes y las salidas locales 73.195.683 bytes. Se guardan los costes y hashes, sin vectores ni pesos. [Medición](medicion-escala-t1b-fixtures.json)

La cabeza lineal rechazó todos los ejemplos de las ocho clases artificiales fuera del vocabulario, pero solo el 82,06–82,36 % de los desconocidos explícitos. Tuvo una precisión reponderada de 92,42–92,54 % y falló el filtro interno en las cinco semillas. El benchmark solo comprueba el filtro cruzado y el coste. Ninguna configuración exportable superó el filtro interno en las cinco semillas. El ensayo contractual anterior sí completa exportación y desarrollo con un fixture diseñado para ese fin.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 fabrica/entrenamiento/local/venv/bin/python \
  fabrica/entrenamiento/laboratorio/benchmark.py --salida fabrica/entrenamiento/salida/benchmark-t1b-040
```
