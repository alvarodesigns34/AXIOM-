# A6 · Diseño de deduplicación frente a conjuntos sellados

Módulo del carril `antigravity` que garantiza cero fugas y cero casi duplicados entre los datos de entrenamiento
y los conjuntos sellados de `fabrica/evaluacion/sellado/` (S1 CORe50, S2 Open Images V7 test y futuro S3 ObjectNet).

## Arquitectura en tres capas

1. **Capa 1 · Coincidencia exacta (ID, prefijo, SHA-256)**
   - Carga todas las listas selladas de `fabrica/evaluacion/sellado/*.jsonl` (contrato `sellado.schema.json`).
   - Rechaza cualquier candidato que coincida por `(conjunto, id)`, prefijo sellado (p. ej. `s3/`, `s7/`, `s10/`,
     `s11/` en CORe50) o huella `sha256` exacta, en coherencia con `fabrica/comun/axiom3.py` y `fabrica/evaluacion/sellado.py`.
   - También elimina duplicados exactos internos dentro del propio lote candidato.

2. **Capa 2 · Hash perceptual (dHash de 64 bits)**
   - Reduce la imagen a escala de grises `9 × 8` con interpolación bilineal y calcula 64 bits de gradiente horizontal
     (`pixel[y, x] < pixel[y, x + 1]`).
   - Dos imágenes con distancia de Hamming `<= UMBRAL_HAMMING` (`6` bits por defecto, ≈ 90,6 % de coincidencia
     estructural) se consideran casi duplicados perceptuales (recompresión JPEG, reescalado, ajuste leve de brillo).
   - Permite detectar copias casi idénticas tanto frente a huellas perceptuales selladas como dentro del propio conjunto
     de entrenamiento (deduplicación intra-lote).

3. **Capa 3 · Similitud de vectores (`coseno >= 0,97`)**
   - Normaliza en L2 los vectores candidatos y los sellados y calcula el producto escalar por bloques (`bloque=4096`)
     para mantener el consumo de memoria acotado en CPU.
   - **Aislamiento de espacio vectorial:** exige explícitamente que ambos paquetes pertenezcan exactamente al mismo
     `espacio` (`dinov2s-q8-cls-v1`, etc.); lanza `ValueError` si se intenta comparar espacios distintos (§3.2).
   - Rechaza todo candidato con similitud coseno `>= 0,97` respecto a cualquier vector sellado (coherente con
     `fabrica/evaluacion/sellado.py::UMBRAL_DUPLICADO`).

## Separación de funciones (F0 / F1)

- En **F0**, el carril `antigravity` no descarga las imágenes selladas de S2 ni S3: valida las tres capas sobre datos
  sintéticos (`test_deduplicacion.py` y `humo.py`).
- En **F1**, `antigravity` aplica las capas 1 y 2 antes de entrenar (y deduplicación interna en capas 1–3); además, el
  integrador (`claude`, F1-K2) ejecuta la comprobación vectorial final de capa 3 contra los vectores sellados de S2 en
  su entorno aislado sin exponer las imágenes selladas al carril de datos.
