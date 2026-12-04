# A3.2 · Receta endurecida de Open Images V7 (F0 sin red externa ni S3)

Receta del carril `antigravity` preparada para descargar submuestras autorizadas de `train` / `validation` de Open
Images V7 con topes estrictos vinculados a la fase, validación de redirecciones HTTP, trazabilidad criptográfica del
original, orientación verificada, privacidad conservadora A5 y guardado transaccional.

**Estado en F0:** el servidor de imágenes (`open-images-dataset.s3.amazonaws.com`) **no está autorizado en F0** y
queda bloqueado por defecto en `descargar.py` (`HOSTS_AUTORIZADOS_F0 = {"storage.googleapis.com"}`). Las pruebas de
F0 (`humo.py` y `test_openimages.py`) verifican todo el flujo **sin red externa** mediante un servidor HTTP local
en `127.0.0.1` y datos sintéticos. La descarga real de imágenes corresponde a F1 tras la autorización del propietario.

## Controles implementados en `descargar.py` (A3.2)

1. **Privacidad conservadora ante anotaciones sensibles inválidas:** si cualquier anotación del subárbol sensible
   (`Person`, `Human face`, `Human head`, `Vehicle registration plate` y sus descendientes en la jerarquía oficial)
   tiene coordenadas inválidas (fuera de `[0, 1]`, invertidas o no numéricas), se descarta la **imagen entera**
   (`imagenes_caja_sensible_invalida`, motivo `caja_sensible_invalida`) en lugar de ignorar la caja.
2. **Trazabilidad del original, `OriginalMD5` y `dhash` LANCZOS (`claude-20261204-precisiones-f1.md`):**
   - antes de decodificar o recortar, se calcula en memoria `sha256_original` sobre los bytes descargados y se
     conserva en la fila del manifiesto como `sha256` y `sha256_original` (incluso en modo `solo_recortes`), para
     que `sellado.fugas` pueda deduplicar contra los hashes sellados;
   - siguiendo la precisión 2026-12-04 (idéntica a `fabrica/evaluacion/s2_preparar.py`), si `OriginalSize` coincide
     con el tamaño descargado (o no consta) y `OriginalMD5` está informado, se comprueba el MD5 en base64 y se
     descarta (`md5_original_invalido`) si difiere; si el tamaño descargado difiere de `OriginalSize` (copia
     reescalada en el bucket), no se descarta la imagen y se registra `md5_aplicable: false`;
   - se calcula y guarda `dhash` (64 bits hex, 9×8 gris con LANCZOS, compatible con `fabrica/evaluacion/huellas.py`)
     sobre el original en memoria y en cada recorte, junto al `sha256` propio de cada recorte dentro de `recortes[]`.
3. **Protección frente a redirecciones HTTP 3xx:** todas las peticiones (`leer_rango_http`,
   `descargar_archivo_acotado`, `descargar_una_imagen`) usan `_ManejadorRedireccionSegura`, que resuelve la URL
   destino y valida su esquema y host contra `hosts_autorizados` antes de seguir cualquier 3xx (máximo 3 saltos).
   Una redirección hacia un host no autorizado lanza `PermissionError` de forma fatal sin reintentos.
4. **Presupuesto vinculado a `coordinacion/presupuesto.json`:** `resolver_topes_efectivos` lee la fase actual
   autorizada de `coordinacion/presupuesto.json` y aplica `min(parametro, tope_fase)` sobre `--max-bytes-total`,
   `--bytes-prefijo-cajas`, `--max-bytes-imagenes-csv` y `--max-bytes-imagen`. Ningún parámetro CLI puede superar
   los topes de la fase (pedir 10 GB en F0 queda acotado a `MAX_BYTES_TOTAL_F0 = 250 MB`, muy por debajo de los 2 GB
   de F0).
5. **Orientación verificada (`Rotation == 0.0`):**
   - **Fuente primaria oficial:** según el anuncio oficial de Open Images del 17 de mayo de 2018
     (`https://storage.googleapis.com/openimages/web/2018-05-17-rotation-information.html`) y la documentación de
     formatos V7 (`https://storage.googleapis.com/openimages/web/download_v7.html`), al almacenar los JPEG en CVDF
     se eliminó el EXIF sin rotar los píxeles del sensor, por lo que **las cajas se dibujaron sobre la imagen del
     sensor sin rotar** y el campo `Rotation` (`0`, `90`, `180`, `270`, o `nan`/vacío) indica los grados en sentido
     antihorario que imagen y cajas deben rotarse para recuperar la orientación prevista en Flickr;
   - en el piloto se acepta **exclusivamente `Rotation == 0.0`** y se descarta cualquier imagen con rotación 90/180/270
     o vacía/`nan` (`imagenes_rotacion_no_verificada`, motivo `rotacion_no_verificada`). Recuperar imágenes rotadas
     requeriría transformar imagen y cajas con verificación visual sobre una muestra.
6. **Escritura transaccional de recortes:** `_guardar_recortes_en_disco` escribe todos los recortes de una imagen en
   un directorio temporal dedicado (`.tmp_<ImageID>_<pid>_<tid>`) y solo los mueve atómicamente (`os.replace`) al
   completar todos los recortes; si falla el recorte `k`, borra cualquier archivo ya movido y el directorio temporal,
   dejando cero recortes huérfanos en disco.
7. **Lectura por rangos HTTP (`206` obligatorio), margen en vuelo y coste máximo:**
   - el prefijo de cajas (`MAX_BYTES_PREFIJO_CAJAS_F0 = 16 MB`) y el CSV de imágenes (`MAX_BYTES_IMAGENES_CSV_F0 = 64 MB`,
     bloques de 4 MB) exigen HTTP `206` y `Content-Length <= rango pedido`;
   - **Coste máximo del CSV de imágenes:** `train-images-boxable-with-rotation.csv` no está ordenado por `ImageID`
     (fila 1: `4fa8054781a4c382`), por lo que la parada temprana es válida pero el peor caso sin tope es leer el
     archivo entero (**638 MB**); en F0 queda acotado a 64 MB y en F1 cabe sobradamente dentro del tope de 20 GB;
   - **Margen del contador de bytes:** `PresupuestoBytes.registrar` comprueba y suma bajo un mismo cerrojo, pero con
     `MAX_WORKERS_DESCARGA = 4` y bloques de lectura de `64 KB` (`TAM_BLOQUE_LECTURA = 65536`), cada hilo lee como
     máximo 64 KB antes de registrarlos; el margen máximo en vuelo sobre el cuerpo es **≤ 4 × 64 KB = 256 KB** (sin
     contar cabeceras HTTP ni sobrecarga TLS).
8. **Privacidad A5 y minimización:** aplica intersección cero (`> 0`) para `Human face`, `Human head` y
   `Vehicle registration plate`, y solape `>= 0,1` para el resto del subárbol humano. Si una imagen contiene alguna
   caja sensible, nunca se guarda la imagen completa en disco (solo los recortes aceptados).
