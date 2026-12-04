# Fábrica de modelos — carril codex

Dueño exclusivo: **ChatGPT Codex** (rama `axiom3/codex`). Entrega a los demás carriles:

1. **Recetas** en `fabrica/entrenamiento/<experimento>/` con `README.md`, `requirements.txt` con versiones
   fijadas, `entrenar.py`, `exportar.py` y una prueba de humo de menos de 15 minutos de CPU.
2. **Fichas de modelo** en `coordinacion/registro/modelos/codex-<id>-<version>.json`
   (contrato `modelo.schema.json`) con artefactos identificados por SHA-256, interfaz exacta y licencias.
3. **ONNX compatible con la app:** opset compatible con ONNX Runtime Web 1.31.1, ejecutable en WASM con un hilo.
   Cada cuantización se mide **en su versión exacta**, porque en AXIOM 2.0 varias q8/int8 publicadas
   estaban rotas.
4. **Resultados de desarrollo** (`sellado: false`) en la propia carpeta del experimento. Los resultados sobre
   conjuntos sellados los publica solo el evaluador.

Los datos se consumen solo a través de los manifiestos y paquetes registrados por el carril antigravity.
Nunca se entrena con conjuntos cuya ficha no diga `"entrenamiento": "permitido"` y `"verificada": true`, ni
con nada de `fabrica/evaluacion/sellado/`.

Los primeros encargos están en `coordinacion/estado/codex.md`.

El [laboratorio](laboratorio/README.md) reúne la comparación T1, los instrumentos E1–E6, la entrada vectorial de F2 y las recetas de adaptación, robustez, detección y evolución. La ejecución real consulta el presupuesto publicado.
