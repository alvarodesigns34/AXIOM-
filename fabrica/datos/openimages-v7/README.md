# A3.1 · Receta endurecida de Open Images V7 (F0 sin red externa ni S3)

Receta del carril `antigravity` preparada para descargar submuestras autorizadas de `train` / `validation` de Open
Images V7 con topes estrictos de transferencia, validación HTTP/metadatos y minimización de datos.

**Estado en F0:** el servidor de imágenes (`open-images-dataset.s3.amazonaws.com`) **no está autorizado en F0** y
queda bloqueado por defecto en `descargar.py` (`HOSTS_AUTORIZADOS_F0 = {"storage.googleapis.com"}`). Las pruebas de
F0 (`humo.py` y `test_openimages.py`) verifican todo el flujo **sin red externa** mediante un servidor HTTP local
en `127.0.0.1` y datos sintéticos. La descarga real de imágenes corresponde a F1 tras la decisión D2 del propietario.

## Controles implementados en `descargar.py` (A3.1)

1. **Partición y red autorizada:** rechaza `test` con `PermissionError` (reservada a S2 sellado) y bloquea cualquier
   host fuera de `hosts_autorizados` (en F0 solo `storage.googleapis.com`).
2. **Lectura por rangos HTTP estricta (`206` obligatorio):**
   - tanto el prefijo de `oidv6-train-annotations-bbox.csv` (`MAX_BYTES_PREFIJO_CAJAS_F0 = 16 MB`) como
     `train-images-boxable-with-rotation.csv` (`MAX_BYTES_IMAGENES_CSV_F0 = 64 MB`, bloques de 4 MB) exigen
     HTTP `206` y `Content-Length <= rango pedido`, abortando sin leer el cuerpo si el servidor responde `200`;
   - la lectura del CSV de imágenes se detiene en cuanto encuentra todos los `ImageID` solicitados o alcanza
     `max_bytes_imagenes_csv`. Nota empírica verificada: a diferencia del CSV de cajas,
     `train-images-boxable-with-rotation.csv` no está ordenado alfabéticamente por `ImageID` (fila 1:
     `4fa8054781a4c382`, fila 2: `b37f763ae67d0888`), por lo que el tope `max_bytes_imagenes_csv` protege el
     presupuesto F0 y en F1 puede ampliarse hasta los 638 MB dentro del límite de 20 GB manteniendo streaming acotado.
3. **Presupuesto de transferencia e imágenes:**
   - tope por imagen: `MAX_BYTES_POR_IMAGEN = 20 MB`;
   - tope total compartido entre hilos (`PresupuestoBytes`): `MAX_BYTES_TOTAL_F0 = 250 MB` (<< 2 GB);
   - verificación obligatoria de `Content-Type: image/*`.
4. **Resiliencia ante errores de red (R5):** captura `HTTPError`, `URLError`, `TimeoutError`, `ConnectionResetError`,
   `http.client.IncompleteRead` y `OSError` sin derribar el `ThreadPoolExecutor`, contabilizando
   `imagenes_no_disponibles` y `errores_descarga_por_tipo`.
5. **Metadatos y coordenadas:** distingue `imagenes_sin_licencia_declarada`, `imagenes_sin_autor` e
   `imagenes_sin_cc_by_2`; valida y contabiliza `cajas_coordenadas_invalidas` (fuera de `[0, 1]`, invertidas o no
   numéricas).
6. **Privacidad A5 y minimización de datos:** clasifica `Human face` → `rostro`, `Human head` → `cabeza` y
   `Vehicle registration plate` → `matricula` (descarte ante **cualquier intersección > 0**) y el resto del subárbol
   humano → `persona` (solape ≥ 0,1). Cuando una imagen contiene cualquier caja sensible, nunca se guarda la imagen
   completa en disco: se recortan en memoria y se guardan **únicamente los recortes aceptados** (`solo_recortes`).
