# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sincronizado con `origin/axiom3/integracion` (`65c4187`, merge limpio sin rebase ni force push).
Entregas ya integradas por Claude en `axiom3/integracion`: **A0**, **A1**, **A2**, **A4**, **A4.1**, **A5** y **A6**.
**A3.2 (bloqueo F0)** completada, validada sin red externa (11/11 pruebas en verde) y publicada de inmediato.
En curso a continuación: **A0.2** (CORe50 en frío) y construcción integral de la fábrica de datos (**Hito B / D**).

Fase autorizada: **F0** (0 USD, ≤ 15 min CPU, ≤ 2 GB por trabajo, sin GPU, sin APIs de pago, sin descargar ni
ejecutar maestros, sin contactar S3 en F0, producción intacta). **No se ha iniciado F1 ni F2.**

## Encargos F0 y cierres post-auditoría

- [x] **A3.2 · Receta endurecida de Open Images V7 — bloqueo F0 cerrado** (`c8fa3a8`, `fabrica/datos/openimages-v7/`):
  - **Privacidad conservadora:** cualquier anotación del subárbol sensible con coordenadas inválidas descarta la
    imagen entera (`imagenes_caja_sensible_invalida`, motivo `caja_sensible_invalida`) en lugar de omitir la caja.
  - **Trazabilidad del original y `OriginalMD5`:** calcula en memoria `sha256_original` sobre los bytes descargados
    (conservado en `sha256` y `sha256_original` para `sellado.fugas`), verifica `OriginalMD5` (base64 del MD5)
    descartando con `md5_original_invalido` si no coincide, y registra el `sha256` propio de cada recorte dentro de
    `recortes[]`.
  - **Protección frente a redirecciones HTTP 3xx:** `_ManejadorRedireccionSegura` aplicado a todas las peticiones
    (`leer_rango_http`, `descargar_archivo_acotado`, `descargar_una_imagen`); rechaza cualquier redirección a un
    host fuera de `hosts_autorizados` con `PermissionError` fatal (sin reintentos ni captura como `OSError`).
  - **Presupuesto vinculado a `coordinacion/presupuesto.json`:** `resolver_topes_efectivos` lee la fase actual
    autorizada y aplica `min(parametro, tope_fase)` sobre `--max-bytes-total`, `--bytes-prefijo-cajas`,
    `--max-bytes-imagenes-csv` y `--max-bytes-imagen` (pedir 10 GB en F0 queda acotado a `MAX_BYTES_TOTAL_F0 = 250 MB`).
  - **Orientación verificada (`Rotation == 0.0`):** solo acepta `Rotation == 0.0`, descarta el resto
    (`imagenes_rotacion_no_verificada`) y documenta la fuente oficial de Open Images (`2018-05-17-rotation-information.html`).
  - **Escritura transaccional de recortes:** escribe todos los recortes en `.tmp_<ImageID>_<pid>_<tid>` y solo mueve
    con `os.replace` si todos tienen éxito; ante fallo en el recorte `k`, borra cualquier resto previo y temporales.
  - **Documentación de márgenes y costes:** margen en vuelo ≤ 4 × 64 KB = 256 KB (sin cabeceras/TLS) y coste máximo
    de 638 MB de `train-images-boxable-with-rotation.csv` (no ordenado por `ImageID`).
  - **Verificación (100 % sintética sin red externa ni S3):** `humo.py` 11/11 pruebas en verde (8 adversariales de
    `test_openimages.py` + 3 de `test_taxonomia.py`).
- [ ] **A0.2 · CORe50 en frío, manifiesto A0 íntegro y contabilidad acumulada** (en curso inmediatamente después de A3.2).
- [x] **A0 (integrado `340900b`)** · Referencia vigente de CORe50 usada por C3 (`codex` `629111c`, reproducida por Claude).
- [x] **A1 · Licencias de conjuntos en fuente primaria** (integrado `eb8c166`): Objectron `condicionado`, CO3D v2 `pendiente`/excluido.
- [x] **A2 · Fichas de los cuatro maestros locales** (integrado `bd5d073`): OWLv2, SigLIP2-B, Florence-2-base, SAM 2.1 Hiera-Small (sin descargas ni ejecución en F0).
- [x] **A4 + A4.1 · Correspondencias semánticas** (integrado `c08d071`, `505b2a5`): OI V7 97/121 clases (125 OI, coherente con S2 v1.1); LVIS v1.0 113/121 clases (159 categorías). Nota no bloqueante `steak_knife` pendiente de revisión en siguiente iteración.
- [x] **A5 · Privacidad endurecida + interfaz OWLv2 F1** (integrado `20a779c`, `149f712`): 12/12 pruebas en verde.
- [x] **A6 · Deduplicación en tres capas** (integrado `efce7be`): capas exacta, perceptual y vectorial probadas sin red.

## Listo para integrar

- `c8fa3a8` · **A3.2 · Receta endurecida de Open Images V7 (bloqueo F0 resuelto: privacidad conservadora, `sha256_original` + `OriginalMD5`, protección 3xx, topes vinculados a `presupuesto.json`, `Rotation == 0.0`, guardado transaccional y 8 pruebas adversariales sin red)** (`fabrica/datos/openimages-v7/`).

## Bloqueos y pendientes hacia F1

- **Auditoría e integración de A3.2 (`c8fa3a8`)** por el integrador para cerrar F0.
- **Decisiones del propietario (D2 y D4 en `plan-f1-f2.md` §6):**
  - D2: autorización del host oficial de imágenes de Open Images para descargas reales en F1 (bloqueado en F0).
  - D4: autorización expresa de F1 en `coordinacion/presupuesto.json` antes de descargas a escala o ejecución de OWLv2/SigLIP2-B.
