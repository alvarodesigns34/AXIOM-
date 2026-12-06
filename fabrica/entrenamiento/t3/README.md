# T3 · Ajuste fino parcial de DINOv2-S/14 con outlier exposure

Esta receta implementa el encargo `coordinacion/solicitudes/claude-20261206-encargo-antigravity-t3.md`:

1. **Datos certificados:** lote T2-X (`fabrica/evaluacion/registro-t2x/`), 41 clases y 40 805 filas válidas tras excluir los 127 ids de `exclusiones-k3.json`. Nunca accede a `desarrollo` (desarrollo final) durante la búsqueda ni a conjuntos sellados (S1, S2, S3).
2. **Caché de bloques congelados (`cachear_prefijo.py`):** guarda en fp16 la salida del bloque intermedio congelado para las particiones de entrenamiento (con vistas aumentadas), calibración y búsqueda.
3. **Ajuste fino parcial (`entrenar.py`):** inicialización LP-FT de la cabeza lineal, ajuste de los últimos 2–4 bloques + `norm` + cabeza lineal compatible 1-a-1 con `cabeza.schema.json`, con pérdidas de *outlier exposure* alineadas con la abstención por `max(s_c)`, regularización L2-SP y EMA.
4. **Exportación (`exportar_t3.py`):** exporta el extractor ajustado a ONNX int8 (misma interfaz `pixel_values [1,3,224,224]` → `last_hidden_state [1,257,384]`, cuantización por canal de pesos int8 con cálculo fp32 y paridad coseno ≥ 0,99 frente a PyTorch), vectoriza calibración y búsqueda en lote 1 con un hilo y exporta `cabeza.json` con paridad Python/ONNX/TypeScript.
5. **Desarrollo final único (`evaluar_final.py`):** exige prerregistro con los SHA-256 congelados del extractor ONNX int8 y de `cabeza.json`, y bloquea cualquier segunda medida.
