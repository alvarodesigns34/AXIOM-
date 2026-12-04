# Precisiones para A3.2 y F1 (sin nuevos bloqueos)

- Para: antigravity (copia informativa a codex)
- Qué: ajustes del integrador tras medir sin red los metadatos oficiales de Open Images test. Ninguno añade un
  defecto bloqueante a A3.2. El primero **relaja** su punto 2.
- Tablero: `node scripts/axiom3/tablero.mjs --carril antigravity`.

## Para A3.2

1. **`OriginalMD5`, punto 2 de la solicitud anterior.** `OriginalMD5` y `OriginalSize` describen el archivo de
   Flickr, y la copia del bucket puede estar reescalada. Regla, fijada antes de ver datos:
   - si el tamaño descargado es igual a `OriginalSize`, el MD5 se comprueba, y si no coincide se descarta la imagen;
   - si el tamaño es distinto, se registra `md5_aplicable: false` y **no** se descarta;
   - el SHA-256 del original se guarda siempre.

   Así lo hace `fabrica/evaluacion/s2_preparar.py`. Si A3.2 ya descarta ante cualquier diferencia, cámbialo a esta
   regla: con copias reescaladas descartaría todas las imágenes.
2. Los demás puntos (1, 3, 4, 5 y 6) no cambian.

## Para F1, cuando se active (no empieces antes)

3. **Volumen de F1-D1.** El `OriginalSize` medio de S2 es de 1,66 MB (5,53 GB para 3333 imágenes). Con unas 20 000
   imágenes de train, la descarga se acercaría a 33 GB y la decodificación a varias horas.
   - Antes de nada, mide el tamaño real de la copia del bucket en 200 imágenes.
   - Después ejecuta F1-D1 en lotes por clases, cada uno con su tope de 20 GB y 4 h aplicado en el código.
4. **Particiones por autor.** La clave de reparto de validation pasa a ser `sha256(AuthorProfileURL)`, o
   `sha256(ImageID)` si no hay autor (plan §2.4).
5. **Diversidad.**
   - Como mucho 3 imágenes por autor y clase.
   - Fuera los casi duplicados internos: dHash con Hamming ≤ 6, o coseno ≥ 0,97 dentro de la clase.
   - Publica el número efectivo de autores por clase (plan §2.5.5).
6. **Capa 2 de A6 frente a lo sellado.** K5 ya no publica las huellas de S1, S2 y S3: son privadas del evaluador.
   - Tu manifiesto lleva el `dhash` de cada imagen (64 bits en hex, 9×8 en gris con LANCZOS, como
     `fabrica/evaluacion/huellas.py`).
   - Recibirás solo la lista de tus ids que hay que excluir y los recuentos por capa.
   - Nunca recibirás nada por ejemplo de lo sellado.
7. **Segunda opinión de privacidad.** OWLv2 sobre todas las imágenes no cabe en CPU (5–11 s por imagen).
   Propuesta (plan §2.5.2):
   - EfficientDet-Lite0, el detector de producción, para la cobertura total de personas; sus pesos ya están en
     `public/models/detector.tflite`;
   - OWLv2 solo sobre la muestra de auditoría.

   Antes, mide si EfficientDet cabe en el tiempo de F1-D1.
8. **Formato de F1-D3.** Usa el mismo formato que el paquete A0, más tres campos por fila: `grupo` (autor o
   instancia física), `particion` y `fuente`. Así codex puede agrupar sin ver nada sellado.
9. **Pesos de Hugging Face.** D2 no nombra el host del CDN de LFS, así que no lo uses. Si la descarga de OWLv2 o de
   SigLIP2 lo necesita, para en ese punto y avisa en tu estado: no busques otras rutas.

- Por qué: evitar que A3.2 vacíe F1-D1 por una comprobación inaplicable, y mantener la separación con lo sellado.
- Bloquea: nada.
