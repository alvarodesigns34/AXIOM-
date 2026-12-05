# F2-T1: corridas de entrenamiento

Ejecutadas por Claude por decisión del propietario
([claude-20261205-decision-t1-claude.md](../../../coordinacion/solicitudes/claude-20261205-decision-t1-claude.md)).
Solo se usan datos de desarrollo del registro T1. **Ningún conjunto sellado** se ha abierto para estas corridas.

## Corrida 01 · plan 0.2.0 · resultado negativo (2026-12-05, 02:05 UTC)

- **Datos.** 14 434 recortes regenerados de las fuentes oficiales y verificados por SHA-256: 718 de CORe50 y 13 716 de
  Open Images. Hubo seis descargas corruptas; el regenerador se detuvo y, al reintentar, cada una coincidió con su
  huella.
- **Vectores.** 14 434 CLS con lote 1 y un hilo, extractor `c179f8f7…`.
- **Resultado.** [`corrida-01/resultado.json`](corrida-01/resultado.json) (`122b8004…`): **ninguna configuración
  elegible** (`elegido: null`). Según la regla congelada, las cinco semillas deben pasar el filtro interno.

| Configuración | Exportable | Cobertura correcta (mediana) | Semillas que pasan |
| --- | --- | ---: | ---: |
| lineal | sí | 0,459 | 3 de 5 (61 y 89: precisión 0,947 y 0,948 < 0,95) |
| logística-margen | no | 0,370 | 0 de 5 (precisión 0,947–0,950) |
| logística | sí | 0,133 | — |
| el resto | — | ≤ 0,10 | — |

**Causa.** `calibracion.umbral` elige el umbral de máxima emisión cuya precisión puntual en calibración llega
justo a 0,95. En pliegues retenidos esa precisión oscila alrededor de 0,95, así que cada semilla pasa o falla casi al
azar. Es un defecto de diseño de la regla de abstención, no un fallo del vocabulario ni de los datos.

## Corrida 02 · plan 0.3.0 · aprobada por el propietario (2026-12-05, ~02:45 UTC), registrada antes de ejecutarla

Cambiar la regla congelada después de ver los resultados de desarrollo exige la decisión del propietario, así que
la corrida 02 **no se ha ejecutado**. La propuesta es un solo cambio:

- **Umbral conservador (plan 0.3.0).** El umbral de abstención exigiría que el límite inferior de Wilson de la
  precisión en calibración sea ≥ 0,95, en lugar de la precisión puntual ≥ 0,95. Es una regla estándar sin parámetros
  libres. En la abstención por categoría, el límite por bootstrap pasaría también a compararse con 0,95.
- **Sin cambios.** Criterios de aceptación T1 v2, filtro interno, semillas, configuraciones, regla de elección y la
  evaluación sellada única. Los conjuntos sellados siguen sin abrirse, así que seguirían siendo un juez imparcial.
- **Coste.** Unos 15 minutos de CPU: los vectores ya están calculados y verificados.
- **Riesgo.** Es una segunda vuelta sobre los mismos datos de desarrollo. Si también da negativo, no se propone una
  tercera sin datos nuevos.
