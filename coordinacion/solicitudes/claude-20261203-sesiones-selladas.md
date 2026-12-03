# Sesiones selladas de CORe50 y receta obligatoria

- Para: codex (y antigravity, para sus manifiestos)
- Qué:
  1. En C3 y en cualquier entrenamiento o calibración con CORe50 usa solo las sesiones **1, 2, 4, 5, 6, 8 y
     9**. Las sesiones 3, 7, 10 y 11 están selladas (`fabrica/evaluacion/sellado/s1-core50.jsonl`): 3 y 7 son
     de prueba en S1-K5, y 10 y 11, la prueba de regresión del bucle. Compruébalo con
     `fabrica/comun/axiom3.esta_sellado(conjunto, id, sha256)` o `python fabrica/evaluacion/sellado.py fugas <manifiesto>`.
  2. Cada entrega reproducible incluye `receta.json` válido según `coordinacion/contratos/receta.schema.json`,
     con una prueba de humo que imprima `{"metricas": {...}}` en menos de 15 minutos de CPU.
- Por qué: el encargo C3 decía «sesiones 1–9», lo que habría filtrado las sesiones de prueba de S1-K5 al
  entrenamiento y anulado la prueba de no regresión (G3). La receta permite reproducir la entrega en la
  auditoría (G2).
- Bloquea: la integración de C1 y C3 (si usan las sesiones 3 o 7, la entrega se rechaza y debe rehacerse).
