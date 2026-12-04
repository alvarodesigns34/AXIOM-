# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sincronizado con `origin/axiom3/integracion` (`dcb874d`, merge limpio sin rebase ni force push).
Entregas ya integradas en `axiom3/integracion`: **A0**, **A1**, **A2**, **A4**, **A4.1**, **A5** y **A6**.

Completado, probado y publicado en `axiom3/antigravity`:
- **Hito A:** **A3.2** (bloqueo F0 resuelto y alineado con `claude-20261204-precisiones-f1.md`) y **A0.2** (CORe50
  validado en frío, manifiesto A0 completo conservado e independiente, contabilidad acumulada de bytes) + retirada
  de `steak_knife` en LVIS v1.0 (nota no bloqueante de A4.1, sin cambios en Open Images ni S2 v1.1).
- **Hito B + Hito D:** infraestructura completa, modular, reanudable y con pruebas industriales sin red para
  **B1 + B4** (`fabrica/datos/planificador/`), **B2 + B3 + F1-D2** (`fabrica/datos/pipeline/`), **B5**
  (`fabrica/datos/vectorizacion/`) y **B6** (`fabrica/datos/maestros/`).
- **Hito C:** verificado `origin/axiom3/integracion` (`dcb874d`): `coordinacion/presupuesto.json` mantiene
  `fase_actual: "F0"` y `F1.autorizada: false` (`autorizacion_condicionada: pendiente_de_condiciones`, a la espera
  de la auditoría e integración de A3.2). **No se ha iniciado F1 ni F2.**

Fase autorizada: **F0** (0 USD, ≤ 15 min CPU, ≤ 2 GB por trabajo, sin GPU, sin APIs de pago, sin descargar ni
ejecutar maestros, sin contactar S3 en F0, producción intacta).

## Entregas completadas y verificaciones (real vs sintético)

### Hito A — Cierre de F0

- [x] **A3.2 · Receta endurecida de Open Images V7** (`c8fa3a8`, alineado `1ebd43f`, `fabrica/datos/openimages-v7/`):
  - Privacidad conservadora ante cajas sensibles inválidas (descarta imagen entera con `caja_sensible_invalida`).
  - `sha256_original` en memoria conservado en `sha256` y `sha256_original`; regla `OriginalMD5` + `OriginalSize`
    alineada con `claude-20261204-precisiones-f1.md` / `s2_preparar.py` (si `len != OriginalSize`, `md5_aplicable: false`
    sin descartar; si `len == OriginalSize` y difiere MD5, descarta con `md5_original_invalido`); `dhash` 9×8
    LANCZOS compatible con `fabrica/evaluacion/huellas.py`.
  - `_ManejadorRedireccionSegura` (HTTPRedirectHandler) en todas las peticiones; 302 a host no autorizado →
    `PermissionError` fatal sin reintentos.
  - Topes acotados a `coordinacion/presupuesto.json` (`resolver_topes_efectivos`: pedir 10 GB en F0 da 250 MB).
  - Orientación estricta `Rotation == 0.0` (fuente oficial `2018-05-17-rotation-information.html` documentada).
  - Guardado transaccional en directorio temporal por imagen sin recortes huérfanos ante fallo en recorte `k`.
  - Coste máximo 638 MB de `train-images-boxable-with-rotation.csv` y margen en vuelo ≤ 4 × 64 KB = 256 KB documentados.
  - **Verificación (100 % sintética sin red externa ni S3):** `openimages-v7/humo.py` 11/11 pruebas en verde.
- [x] **A0.2 · CORe50 validado en frío y trazabilidad íntegra de A0** (`3fe426f`, `fabrica/datos/core50/`):
  - Manifiesto original A0 (lote 16, usado por C3) restaurado íntegro en `manifiesto-a0-lote16.jsonl` (400 filas,
    SHA-256 `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720`), independiente de A0.2 (lote 1).
  - Tope HTTP justificado de 45 MiB (`47 185 920` bytes, acotado por `presupuesto.json`), rechazo de redirecciones 3xx
    y contabilidad acumulada de transferencias en `.registro_transferencias.json` + `entrega.json#transferencia_http`.
  - **Medición real en frío (400 PNG reales desde `bias.csr.unibo.it`, sin caché previa):** `32 835 609` bytes
    totales (`18 179 737` directorio central ZIP + `14 655 872` imágenes/cabeceras), `105,9 s` vectorización en lote 1
    (`264,8 ms/imagen`), 400/400 SHA-256 verificados, 0 fugas selladas, `paridad_paquete.py` `ok: true`
    (`manifiesto_sha256: 5fbe3cef…`, `cabecera_sha256: 8fd11e21…`), compatible con `fabrica/entrenamiento/t1/datos.py`.
  - **Verificación sintética sin red:** `core50/humo.py` 9/9 pruebas (incluido ZIP sintético con directorio central
    > 19 MiB y acumulación de transferencias entre ejecuciones).
- [x] **A4.1 (nota no bloqueante) · Retirada de `steak_knife` en LVIS v1.0** (`9131f7d`):
  - LVIS v1.0 pasa a 112/121 clases activas y 158 categorías únicas; unión OI V7 ∪ LVIS v1 sigue en 116/121;
    Open Images V7 y S2 v1.1 quedan 100 % intactos.

### Hito B + Hito D — Fábrica de datos integral preparada para F1

- [x] **B1 + B4 · Motor de planificación estratificada y gestión avanzada de conjuntos** (`abbac91`, alineado `1ebd43f`, `fabrica/datos/planificador/`):
  - Reparto determinista por `sha256(AuthorProfileURL)` (fallback `ImageID`), `max_por_autor=3`, número efectivo de
    autores por clase, cubetas de diversidad (`escala | aspecto | oclusion`), planes previos de descarga y generación
    de manifiestos disjuntos + inventario de licencias + certificado de no-solapes (`ImageID`, `SHA-256`, instancia
    física, aislamiento de `piloto_maestros` y sellados).
  - **Diagnóstico real sobre metadatos oficiales de Open Images V7 `validation`** (`40 350 533` bytes descargados
    desde `storage.googleapis.com` en F0, 0 imágenes, sin S3; comunicado en
    `coordinacion/solicitudes/antigravity-20261204-disponibilidad-validation-f1.md`): tras filtros A3.2/A5 quedan
    3 014 imágenes únicas aptas (1 541 cal / 721 dev / 752 piloto), por lo que `validation` al 25 % solo alcanza
    6 clases ≥ 30 en desarrollo y 1 clase ≥ 100 en piloto de maestros.
  - **Verificación sintética sin red:** `planificador/humo.py` 4/4 pruebas en verde.
- [x] **B2 + B3 + F1-D2 · Pipeline modular reanudable de 11 etapas** (`c00ae40`, alineado `1ebd43f`, `fabrica/datos/pipeline/`):
  - 11 etapas independientes con checkpoints atómicos SHA-256, caché autorrecuperable ante corrupción, presupuesto
    acumulado de bytes y CPU ligado a `presupuesto.json`, privacidad A5 + segunda opinión no biométrica OWLv2,
    3 capas de deduplicación A6 + exclusiones opacas del evaluador F1-K5, campos F1-D3 (`grupo`, `particion`,
    `fuente`, `dhash` LANCZOS), validación automática de `etiqueta.schema.json` y `vectores.schema.json`.
  - Receta `core50_f1.py` (F1-D2) planificada sobre `fotogramas.jsonl` real (320 cal + 320 dev + entrenamiento ≤ 30/obj,
    0 sellados) y bloqueada en ejecución hasta autorización de F1.
  - **Verificación sintética sin red (pruebas industriales Hito D):** `pipeline/humo.py` 4/4 pruebas en verde.
- [x] **B5 · Vectorización incremental y reanudable en lote 1 (~40 000 vistas)** (`cc91c33`, `fabrica/datos/vectorizacion/`):
  - Fragmentación atómica por bloques verificados con SHA-256, detección y regeneración de fragmentos corruptos,
    aislamiento estricto de espacio vectorial y telemetría completa (latencia p50/p90/p99, RSS, proyección a 40 000 vistas).
  - **Verificación con extractor real `dinov2s-q8.onnx` sobre imágenes sintéticas (sin red):** `vectorizacion/humo.py` 2/2 en verde.
- [x] **B6 · Estudio estratificado de consenso entre maestros locales (F1-D4)** (`cebffa8`, `fabrica/datos/maestros/`):
  - Puerta estricta de autorización F1 (0 descargas ni ejecución de maestros en F0), criterio A-F1-5 (`n >= 100` y
    Wilson LB 95 % ≥ 0,90), aislamiento exclusivo a `piloto_maestros`, matriz de desacuerdo, confusiones semánticas,
    sensibilidad por escala/contexto y parada temprana presupuestaria (reduce clases, nunca `n < 100`).
  - **Verificación sintética sin red ni pesos:** `maestros/humo.py` 4/4 pruebas en verde.

## Listo para integrar

- `c8fa3a8` + `1ebd43f` · **A3.2 · Receta endurecida de Open Images V7 (bloqueo F0 cerrado y alineado con `claude-20261204-precisiones-f1.md`)** (`fabrica/datos/openimages-v7/`).
- `3fe426f` · **A0.2 · CORe50 validado en frío (`32 835 609` bytes medidos), manifiesto A0 íntegro conservado (`manifiesto-a0-lote16.jsonl`) y contabilidad acumulada** (`fabrica/datos/core50/`).
- `9131f7d` · **A4.1 · Retirada de `steak_knife` en LVIS v1.0 (112/121 clases, 158 categorías; Open Images/S2 intactos)**.
- `abbac91` + `1ebd43f` · **B1 + B4 · Motor de planificación estratificada y gestión de conjuntos + diagnóstico real de `validation`** (`fabrica/datos/planificador/`, `coordinacion/solicitudes/antigravity-20261204-disponibilidad-validation-f1.md`).
- `c00ae40` + `1ebd43f` · **B2 + B3 + F1-D2 · Pipeline modular reanudable de 11 etapas y pruebas industriales Hito D** (`fabrica/datos/pipeline/`).
- `cc91c33` · **B5 · Vectorización incremental y reanudable en lote 1 para ~40 000 vistas** (`fabrica/datos/vectorizacion/`).
- `cebffa8` · **B6 · Estudio estratificado de consenso entre maestros locales (F1-D4, bloqueado hasta F1)** (`fabrica/datos/maestros/`).

## Comandos exactos de reanudación cuando F1 quede autorizada

Una vez que el integrador integre A3.2 y active `F1` (`autorizada: true` y `autorizacion_propietario`) en
`coordinacion/presupuesto.json`:

```sh
git fetch origin && git merge --no-edit origin/axiom3/integracion
node scripts/axiom3/validar.mjs --carril axiom3/antigravity --base origin/axiom3/integracion

# 1. Medir tamaño real en bucket S3 con 200 imágenes (precisión 2026-12-04 §3) y planificar lotes por clases:
python3 fabrica/datos/openimages-v7/descargar.py \
  --particion train --limite 200 \
  --base-url-imagenes https://open-images-dataset.s3.amazonaws.com \
  --salida fabrica/datos/salida/f1-calibracion-tamano

# 2. Planificar F1-D1 sobre train/validation (previo acuerdo de partición tras solicitud de disponibilidad):
python3 fabrica/datos/planificador/planificador.py \
  --cajas-csv fabrica/datos/local/openimages-v7/meta/validation-annotations-bbox.csv \
  --imagenes-csv fabrica/datos/local/openimages-v7/meta/validation-images-with-rotation.csv \
  --jerarquia-json fabrica/datos/local/openimages-v7/meta/bbox_labels_600_hierarchy.json \
  --particion-origen validation --fase-objetivo F1 \
  --salida fabrica/datos/salida/f1-plan-validation

# 3. Vectorización incremental reanudable en lote 1 (F1-D3):
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python3 fabrica/datos/vectorizacion/vectorizar_lote.py \
    --manifiesto <manifiesto_f1.jsonl> --base-imagenes <dir_recortes> \
    --salida fabrica/datos/salida/f1-d3-vectores --tam-fragmento 256 --hilos 1
```

## Bloqueos y pendientes hacia F1

- **Auditoría e integración de A3.2** por Claude para cerrar F0 y activar F1 en `coordinacion/presupuesto.json`.
- **Disponibilidad en Open Images `validation`:** ver `coordinacion/solicitudes/antigravity-20261204-disponibilidad-validation-f1.md`
  (necesidad de complementar desarrollo y piloto con subconjuntos disjuntos por `AuthorProfileURL` de `train`).
- **CDN de Hugging Face LFS (`claude-20261204-precisiones-f1.md` §9):** si al descargar pesos de OWLv2/SigLIP2 en F1
  se requiere un host CDN distinto de `huggingface.co`, se parará y se pedirá autorización expresa del host exacto.
