# Conjuntos sellados

Listas de identificadores, prefijos y SHA-256 de las imágenes de evaluación final, con el contrato
`coordinacion/contratos/sellado.schema.json`. Las fija el evaluador (carril claude) antes de cualquier
entrenamiento y no se cambian durante una fase.

- Los carriles de datos y de entrenamiento **deben excluir** estas imágenes, y sus casi duplicados, de todo lo
  que usen para entrenar, calibrar o elegir hiperparámetros. En Python: `fabrica/comun/axiom3.esta_sellado(conjunto, id, sha256)`, y
  para auditar un manifiesto, `python fabrica/evaluacion/sellado.py fugas <manifiesto>`.
- Cada consulta a un protocolo sellado se raciona (`coordinacion/presupuesto.json`) y se anota en
  `../consultas.jsonl`; el validador comprueba el racionamiento.

| Archivo | Contenido | Estado |
| --- | --- | --- |
| `s1-core50.jsonl` | CORe50 sesiones **3, 7, 10 y 11** (prueba de S1-K5 y final del bucle 2.0) | Sellado el 2026-12-03 |
| `s2-openimages.jsonl` | Final 3.0: 3361 imágenes de Open Images V7 test (`../s2/`, `s2_openimages.py`). Toda la partición test queda fuera del entrenamiento. | Sellado el 2026-12-03 |
| `s3-*.jsonl` | ObjectNet, clases comunes | Pendiente de la licencia (A1) |

Para entrenar o calibrar con CORe50 solo quedan las sesiones **1, 2, 4, 5, 6, 8 y 9**.
