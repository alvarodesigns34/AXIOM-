# B1 + B4 · Motor de planificación estratificada y gestión avanzada de conjuntos

Módulo del carril `antigravity` que prepara la selección por diversidad real (**B1**) y la generación auditable
de conjuntos disjuntos (**B4**) para F1-D1 y F1-D4 sin contactar S3 ni ejecutar F1 en F0.

## Componentes

- **`planificador.py` (B1):**
  - Particionamiento determinista de Open Images `validation` mediante `int(sha256(ImageID), 16) % 100`:
    - `0–49`: `calibracion`
    - `50–74`: `desarrollo`
    - `75–99`: `piloto_maestros`
    (`train` → `entrenamiento`; `test` bloqueada con `PermissionError` por estar reservada a S2 sellado).
  - Análisis de disponibilidad real por categoría con filtros A3.2/A5 (`CC BY 2.0`, autor no vacío, `Rotation == 0.0`,
    descarte total ante caja sensible inválida, intersección cero en rostro/cabeza/matrícula, `< 0,1` en persona).
  - Selección estratificada por cubetas de diversidad (`escala | aspecto | oclusion`) con topes por autor, por
    imagen y por instancia física, midiendo entropía de Shannon normalizada y detectando clases subrepresentadas
    frente a `A-F1-4` (≥ 200 entrenamiento, ≥ 30 desarrollo) y `A-F1-5` (≥ 100 piloto).
  - Generación de `plan_descarga.json` **antes** de transferir imágenes, con validación presupuestaria contra
    `coordinacion/presupuesto.json`.
- **`conjuntos.py` (B4):**
  - Genera atómicamente `manifiesto-entrenamiento.jsonl`, `manifiesto-calibracion.jsonl`,
    `manifiesto-desarrollo.jsonl` y `manifiesto-piloto-maestros.jsonl`.
  - Produce `inventario-licencias.json`, `informe-cobertura-diversidad.json`, `estadisticas-descartes.json` y
    `evidencia-no-solapes.json`, bloqueando cualquier solape de `ImageID`, `SHA-256`, instancia física (`objeto`),
    contaminación de `piloto_maestros` en `calibracion`/`desarrollo` o fuga sellada (`sellado.fugas`).

## Prueba de humo (sin red)

```sh
python3 fabrica/datos/planificador/humo.py fabrica/datos/salida/receta-planificador-humo
```

## Diagnóstico empírico real en Open Images V7 `validation` (solo metadatos oficiales, F0)

Medición real ejecutada sobre los CSV oficiales de `storage.googleapis.com` (`40 350 533` bytes transferidos,
0 imágenes descargadas, sin S3): `validation-annotations-bbox.csv` + `validation-images-with-rotation.csv`
(`37 306` imágenes con cajas).

- **Descartes reales:** `5 136` por `Rotation != 0.0` (incluye vacías/`nan`), `8 991` recortes pequeños,
  `1 509` grupos/dibujos, `1 868` descartes de privacidad A5 (`1 531` solape persona, `278` intersección cabeza,
  `59` intersección rostro), `0` sellados.
- **Disponibilidad resultante tras partición determinista `sha256(ImageID) % 100`:**
  - `calibracion` (50 %): `1 541` imágenes únicas, `89` clases con ejemplos, **`15` clases con ≥ 30**, **`9` con ≥ 50**, **`3` con ≥ 100**.
  - `desarrollo` (25 %): `721` imágenes únicas, `82` clases con ejemplos, **`6` clases con ≥ 30**.
  - `piloto_maestros` (25 %): `752` imágenes únicas, `78` clases con ejemplos, **`1` clase con ≥ 100**.
- **Hallazgo crítico para F1:** `validation` de Open Images V7 por sí sola **no basta** para cumplir `A-F1-4`
  (≥ 50 clases con ≥ 30 en desarrollo) ni `A-F1-5` (≥ 100 por clase en el piloto de maestros) con un 25 % de
  `validation`. En F1 será necesario reservar particiones disjuntas por `ImageID`/`Author` desde `train` (1,74 M
  de imágenes) o complementar con LVIS v1/COCO 2017 con licencias CC-BY permitidas, sin tocar jamás `test` (S2).

