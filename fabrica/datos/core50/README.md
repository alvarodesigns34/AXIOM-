# A0 · Paquete reproducible de CORe50 para T1

Receta del carril `antigravity` que genera el paquete de **400 vectores CLS crudos** de CORe50 (vista original,
`normalizada_l2: false`, espacio `dinov2s-q8-cls-v1`, extractor `dinov2s-q8@1.0.0`) para desbloquear el entrenamiento
real de T1 (C3 de `codex`).

## Particiones y aislamiento

Cumple exactamente la tabla de `fabrica/entrenamiento/t1/README.md`:

| Partición | Sesiones | Instancias | Clases | Fotogramas por captura | Filas |
| --- | --- | --- | --- | --- | --- |
| Ajuste (`entrenamiento`) | 1, 2, 4, 5, 6 | 1–3 | 8 conocidas (sin `pelota` ni `rotulador`) | 2 equiespaciados (índices 2 y 5 de los 8 de `fotogramas.jsonl`) | 240 |
| Calibración (`calibracion`) | 8 | 4 | 10 (8 conocidas + `pelota`, `rotulador`) | 8 | 80 |
| Desarrollo (`desarrollo`) | 9 | 5 | 10 (8 conocidas + `pelota`, `rotulador`) | 8 | 80 |
| **Total** | — | — | — | — | **400** (≤ 512) |

- **Sesiones selladas (3, 7, 10 y 11):** nunca se descargan ni se incluyen. Cada fila pasa `axiom3.esta_sellado`,
  `sellado.fugas` y contraste contra las 1600 huellas SHA-256 selladas de `fabrica/comun/core50/fotogramas.jsonl`.
- **Integridad HTTP:** la fuente oficial (`http://bias.csr.unibo.it/maltoni/download/core50/core50_128x128.zip`) solo
  ofrece HTTP. `preparar.py` lee únicamente los 400 PNG elegidos por rangos HTTP/1.1 persistentes (≈ 15 MB) y aborta si
  el SHA-256 de un solo fotograma discrepa de `fabrica/comun/core50/fotogramas.jsonl`. También acepta `--imagenes <dir>`
  si ya existe una copia local descargada con `experiments/core50_fetch.py` o `--usar-core50-fetch`.

## Cómo regenera `codex` el paquete para T1

Desde la raíz del repositorio, con un entorno que tenga `fabrica/datos/core50/requirements.txt` instalado:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python3 fabrica/datos/core50/preparar.py \
    --salida fabrica/entrenamiento/local/core50-f0
```

El comando escribe en `fabrica/entrenamiento/local/core50-f0`:

- `vectores.npy`, `vectores.jsonl`, `vectores.json` (`vectores.schema.json`);
- `manifiesto.jsonl` (con todos los campos exigidos por `t1/datos.py`, más `conjunto` y `resumen_vector`);
- `entrega.json` (con los SHA-256 del extractor, manifiesto y cabecera).

Además comprueba automáticamente que `norma_l2` y los 4 primeros componentes de cada vector coinciden con
`fabrica/datos/core50/manifiesto.jsonl` (tolerancia ≤ `1e-3`).

Después `codex` puede ejecutar directamente:

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
  python3 fabrica/entrenamiento/t1/entrenar.py \
    fabrica/entrenamiento/local/core50-f0 \
    fabrica/entrenamiento/salida/t1-core50
```

## Revisión de privacidad

- Declaración base: `coordinacion/registro/datos/base-core50.json` (solo aparece la mano del operador sujetando el
  objeto).
- Inspección visual manual (2026-12-03): se revisó una muestra estratificada de **60 fotogramas** que cubre las 10
  clases, las 7 sesiones no selladas (1, 2, 4, 5, 6, 8, 9) y las 5 instancias (1–5). Resultado: **0 rostros**,
  **0 matrículas**, **0 documentos/tarjetas** y **0 pantallas con texto personal**. La lista exacta de los 60 IDs
  revisados está en `revision-privacidad.json`.

## Métricas medidas en Antigravity Cloud (F0)

- Vectorización real de los 400 fotogramas (1 hilo ORT CPU, lote 16): **91,65 s** (229,1 ms/imagen; dentro del límite
  F0 de 900 s).
- Prueba de humo (`humo.py`, sin red): **~7 s** de CPU.
- `manifiesto_sha256`: `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720`
- `cabecera_sha256`: `317a4603bf349bbe5a55086ea6a32210aed73ca182b0d7916d34d4a229cb1a92`
