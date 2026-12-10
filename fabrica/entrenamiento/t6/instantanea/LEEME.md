# Instantánea de la fábrica T6 (2026-12-10)

Copia de ficheros pequeños de `local/t6/` (que no está en git) que serían caros o lentos de regenerar. Se guardó al cerrar
la sesión de la Etapa 20, para que la sesión nueva (Operación Horizonte) no los pierda.

- `vocabulario.json`: los 1449 conceptos finales, curados con Mistral (modo «vocabulario»). `datos.py`, `textos.py`,
  `exportar_vocab.py` y `profesor_activo.py` lo leen en `local/t6/vocabulario.json`: cópialo allí antes de usarlos.
- `descargar_modelos.sh`: descarga de SigLIP 2 (revisión fijada) y del ONNX Q4 en partes.
- `recuentos_clases.json`: recuentos de positivos por clase.
- `profesor/`: respuestas del piloto del profesor (Small y Large 4) sobre las 32 imágenes «cmp» de train de Open Images,
  más la selección. Sin personas: se aplicó el veto.
- `informes/`: informes de entrenamiento de las cabezas 1.2.0, las ablaciones de cajas y la v2 descartada.

No contiene tokens, claves ni imágenes. Lo grande (imágenes, CSV de Open Images, vectores) se regenera con `datos.py` y
`vectorizar.py`.
