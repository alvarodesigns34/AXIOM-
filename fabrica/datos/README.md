# Fábrica de datos — carril antigravity

Dueño exclusivo: **Google Antigravity** (rama `axiom3/antigravity`). Entrega a los demás carriles:

1. **Fichas de conjunto** en `coordinacion/registro/datos/antigravity-<id>.json`
   (contrato `coordinacion/contratos/conjunto.schema.json`). La licencia se marca como verificada solo tras
   leerla en la fuente primaria (web oficial o archivo LICENSE del repositorio oficial), con URL y fecha.
2. **Recetas de descarga** en `fabrica/datos/<conjunto>/descargar.py`. Descargan de la fuente oficial,
   comprueban hashes y escriben un manifiesto `manifiesto.jsonl` (id de imagen, ruta relativa, sha256,
   licencia por imagen si el conjunto la da).
3. **Correspondencias** `fabrica/datos/<conjunto>/taxonomia.json`: clase del conjunto → id de
   `coordinacion/taxonomia/objetos.json`, o `null` si no corresponde a ninguna.
4. **Filtros de privacidad** (`fabrica/datos/privacidad.py`): descartan recortes que solapan con personas,
   rostros, matrículas o pantallas, y registran cuántos se descartan y por qué.
5. **Paquetes de etiquetas** con el contrato `etiqueta.schema.json` (JSONL comprimido). Las etiquetas
   automáticas llevan su procedencia y una precisión estimada contra etiquetas humanas del propio conjunto.
6. **Deduplicación** frente a `fabrica/evaluacion/sellado/` antes de entregar cualquier conjunto de
   entrenamiento.

Los primeros encargos están en `coordinacion/estado/antigravity.md`.
