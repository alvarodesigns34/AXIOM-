# Evaluación independiente — carril claude

Quien entrena no evalúa y quien produce los datos no elige el conjunto final. Este carril:

- define los protocolos (sección 6 de la especificación) y los conjuntos sellados **antes** de que se entrene
  nada;
- guarda en `sellado/` solo **identificadores y hashes** de las imágenes selladas, nunca las imágenes;
- ejecuta las evaluaciones finales y publica los resultados en `coordinacion/registro/resultados/`;
- decide la promoción con los criterios G1–G10 en `coordinacion/registro/decisiones/`.

El protocolo CORe50 de AXIOM 2.0 (`experiments/core50_eval.py`, `experiments/core50_loop.ts`) sigue siendo la
prueba de regresión S1.
