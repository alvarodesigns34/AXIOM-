# A3 · Receta de descarga y manifiesto de Open Images V7 (humo F0)

Receta del carril `antigravity` para obtener una submuestra autorizada de la partición **`train`** de Open Images V7
dentro de los límites de F0 (≤ 200 imágenes y ≤ 2 GB). La descarga a escala queda reservada a F1 (`docs/axiom3/plan-f1-f2.md`).

## Garantías aplicadas en `descargar.py`

1. **Partición:** solo admite `train` y `validation`; rechaza `test` con `PermissionError` (reservada a S2 sellado).
2. **Licencia por imagen:** exige `base-openimages-v7.json` verificada y filtra fila a fila por
   `License == "https://creativecommons.org/licenses/by/2.0/"` en `train-images-boxable-with-rotation.csv`,
   conservando `autor` y `url_origen` para atribución.
3. **Privacidad (A5):** expande los subárboles sensibles oficiales en `bbox_labels_600_hierarchy.json` y descarta
   todo recorte con solape ≥ 0,1 (`fabrica/datos/privacidad.py`), registrando el recuento de descartes por motivo.
4. **Aislamiento de S2 (A6):** filtra los `ImageID` frente a `fabrica/evaluacion/sellado/s2-openimages.jsonl`
   (`deduplicar.filtrar_exactos`) y verifica el manifiesto final con `sellado.fugas`.
5. **Acotación F0 (≤ 2 GB):** en `train`, lee por rango HTTP solo los primeros 16 MB de
   `oidv6-train-annotations-bbox.csv` (descartando el último `ImageID` potencialmente truncado), procesa en streaming
   `train-images-boxable-with-rotation.csv` (609 MB) y descarga las imágenes desde el espejo oficial público
   `https://open-images-dataset.s3.amazonaws.com/train/<ImageID>.jpg` (sin credenciales ni bloqueos 429 de Flickr).

## Ejecución del humo real (F0)

```sh
python3 fabrica/datos/openimages-v7/descargar.py \
  --particion train \
  --limite 100 \
  --salida fabrica/datos/salida/openimages-humo
```

Resultados medidos en Antigravity Cloud (2026-12-03, semilla `20261203`, `resumen-humo-f0.json`):

- Imágenes `train` descargadas y verificadas: **100 / 100** (0 no disponibles, **25,67 MB** en imágenes; 650 MB totales con metadatos, < 2 GB).
- Tiempo medido: **33,9 s de CPU** (109,2 s de reloj; dentro del límite F0 de 900 s).
- Recortes aceptados: **195** en **91** clases de la taxonomía 1.0.0.
- Descartes por privacidad (A5): **1 203** recortes por `solape_persona >= 0,1`.
- Fugas hacia `sellado/s2-openimages.jsonl`: **0**.
- `manifiesto_sha256` (`manifiesto-humo-f0.jsonl`): `28fd1fde83cd2d941478df4d991cb779dc9d8f30ae8ac51f0ef713dec4d1137f`.
