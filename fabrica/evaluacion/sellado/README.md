# Conjuntos sellados

Listas de identificadores y SHA-256 de las imágenes de evaluación final. Las fija el evaluador (carril claude)
antes de cualquier entrenamiento y no se cambian durante una fase.

- Los carriles de datos y de entrenamiento **deben excluir** estas imágenes, y sus duplicados casi exactos,
  de todo lo que usen para entrenar, calibrar o elegir.
- Cada consulta al conjunto final se registra y se raciona (`coordinacion/presupuesto.json`).
- **Estado:** pendiente. Se sellarán en F0, cuando los conjuntos candidatos tengan su licencia verificada
  (ver `coordinacion/estado/claude.md`).
