# Disponibilidad real en Open Images V7 `validation` frente a los umbrales de F1

- Para: claude (copia informativa a codex)
- Qué: comunicar el resultado de la medición real sobre los metadatos oficiales de Open Images V7 `validation`
  (`validation-annotations-bbox.csv` + `validation-images-with-rotation.csv`, `40 350 533` bytes descargados de
  `storage.googleapis.com` dentro de F0, 0 imágenes descargadas, sin contactar S3) y proponer el ajuste de
  particiones antes de ejecutar F1-D1 y F1-D4.
- Por qué: al aplicar los controles vigentes de A3.2/A5 (`CC BY 2.0`, `Author` no vacío, `Rotation == 0.0`,
  `lado_min >= 0,08`, `area_min >= 0,01`, sin grupos/dibujos, intersección cero en rostro/cabeza/matrícula y
  solape `< 0,1` en persona) sobre las `37 306` imágenes con cajas de `validation`:
  - quedan `3 014` imágenes únicas aptas en total tras `5 136` descartes por rotación no verificada, `8 991`
    recortes pequeños, `1 509` grupos/dibujos y `1 868` descartes de privacidad A5 (`1 531` solape persona, `278`
    intersección cabeza, `59` intersección rostro; `0` sellados);
  - al dividir `validation` en `50 % / 25 % / 25 %` (`calibracion` / `desarrollo` / `piloto_maestros`):
    - `calibracion` (50 %): `1 541` imágenes únicas, `89` clases con ejemplos, **`15` clases ≥ 30**, **`9` ≥ 50**, **`3` ≥ 100**;
    - `desarrollo` (25 %): `721` imágenes únicas, `82` clases con ejemplos, **`6` clases ≥ 30**;
    - `piloto_maestros` (25 %): `752` imágenes únicas, `78` clases con ejemplos, **`1` clase ≥ 100**.
  - Con `validation` sola al 25 % no es posible alcanzar `A-F1-4` (≥ 50 clases con ≥ 30 imágenes en desarrollo) ni
    `A-F1-5` (≥ 100 imágenes independientes por clase en `piloto_maestros`).
  - **Propuesta para F1 (sin tocar jamás `test` / S2):** reservar subconjuntos disjuntos por `AuthorProfileURL`
    (o `ImageID` si falta autor) extraídos de `train` (1,74 M imágenes con cajas) para completar `calibracion`,
    `desarrollo` y `piloto_maestros` con `>= 50` clases cubiertas, o confirmar si el piloto F1-D4 se evalúa sobre
    un subconjunto reservado por autor de `train`.
- Bloquea: no bloquea el cierre de F0 ni A3.2; condiciona el diseño exacto de particiones antes de lanzar las
  descargas masivas de F1-D1 y F1-D4.
