# A0.2 · Paquete reproducible de CORe50 para T1 (validado en frío)

Receta del carril `antigravity` que genera el paquete de **400 vectores CLS crudos** de CORe50 (vista original,
`normalizada_l2: false`, **lote 1**, espacio `dinov2s-q8-cls-v1`, extractor `dinov2s-q8@1.0.0`) para el
entrenamiento de T1 (`codex`).

## Cambios de A0.2 (tras auditoría `claude-20261203-a3-2-a0-2.md`)

1. **Tope HTTP justificado por medida real en frío (`MAX_BYTES_DESCARGA_F0 = 45 MiB` / `47 185 920` bytes):**
   - El directorio central de `core50_128x128.zip` consume **18 179 737 bytes** (~18,18 MB) antes de descargar la
     primera imagen; el tope antiguo de 25 MB de A0.1 abortaba en frío tras 205 de 400 fotogramas.
   - Desglose del tope de 45 MiB (`DESGLOSE_TOPE_F0`): 18 MiB (directorio central) + 15 MiB (400 PNG + cabeceras
     locales/MIME) + 12 MiB (margen operativo), acotado además a `coordinacion/presupuesto.json`.
   - Verificado con una prueba sintética sin red de directorio central ZIP ≥ 18 MiB (`test_core50.py`) y con una
     ejecución **real en frío** de los 400 fotogramas desde `bias.csr.unibo.it`.
2. **Contabilidad acumulada de transferencias entre ejecuciones (`transferencia_http` en `entrega.json`):**
   - Mantiene un registro atómico local en `<dir_imagenes>/.registro_transferencias.json` (ignorado por git) y
     copia en `entrega.json` tanto los bytes de la ejecución actual como `bytes_acumulados`,
     `bytes_directorio_central_acumulados`, `bytes_imagenes_zip_acumulados` y `ejecuciones_con_descarga`.
3. **Conservación íntegra del manifiesto A0 (lote 16) de forma independiente:**
   - Se conserva completo `manifiesto-a0-lote16.jsonl` (400 filas con `resumen_vector`, SHA-256
     `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720`, restaurado de `340900b`) junto con
     `referencia-a0-lote16.json`, de modo que la paridad de C3 (entrenado con A0) sigue siendo totalmente
     verificable de forma independiente a la referencia A0.2 (`manifiesto.jsonl` + `entrega.json`, lote 1).
4. **Endurecimiento HTTP adicional:** `_ClienteHttpPersistente` rechaza inmediatamente sin reintentos HTTP `3xx`
   (redirecciones no autorizadas), HTTP `200` a `Range`, falta de `Content-Length`, exceso de rango o tope total.
5. **Paridad en dos niveles (`fabrica/evaluacion/paridad_paquete.py`) y humo portable:**
   - Datos exactos + envolvente numérica q8 entre CPUs.
   - 9 pruebas de regresión sin red externa en `test_core50.py` + humo portable (`humo.py`).

## Referencias independientes conservadas

| Versión | Archivos de referencia | Lote | `manifiesto_sha256` | `cabecera_sha256` | Uso |
| --- | --- | --- | --- | --- | --- |
| **A0** (integrado `340900b`) | `manifiesto-a0-lote16.jsonl`, `referencia-a0-lote16.json` | 16 | `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720` | `317a4603bf349bbe5a55086ea6a32210aed73ca182b0d7916d34d4a229cb1a92` | Trazabilidad y paridad de C3 |
| **A0.2** | `manifiesto.jsonl`, `entrega.json` | 1 | `5fbe3cef227058775de88888d098dd40998bfc824b76a7653ea0a8f0b5e5cc42` | `8fd11e21207c8f264d28844a39dd16e0f49eadc8a6c356fdc8add3f7c08e015e` | Referencia en lote 1 (como la app) |

## Particiones y aislamiento

| Partición | Sesiones | Instancias | Clases | Fotogramas por captura | Filas |
| --- | --- | --- | --- | --- | --- |
| Ajuste (`entrenamiento`) | 1, 2, 4, 5, 6 | 1–3 | 8 conocidas (sin `pelota` ni `rotulador`) | 2 equiespaciados (índices 2 y 5 de `fotogramas.jsonl`) | 240 |
| Calibración (`calibracion`) | 8 | 4 | 10 (8 conocidas + `pelota`, `rotulador`) | 8 | 80 |
| Desarrollo (`desarrollo`) | 9 | 5 | 10 (8 conocidas + `pelota`, `rotulador`) | 8 | 80 |
| **Total** | — | — | — | — | **400** (≤ 512) |

## Regeneración para `codex`

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python3 fabrica/datos/core50/preparar.py \
    --salida fabrica/entrenamiento/local/core50-f0
```

## Medición real en frío de A0.2 (datos reales, sin caché previa)

- **Entorno:** `Intel(R) Xeon(R) CPU @ 2.30GHz` (2 vCPU, SIMD `avx`, `avx2`; sin `avx512_vnni`), Python `3.12.16`,
  ONNX Runtime `1.24.4`, NumPy `2.2.6`, Pillow `11.2.1`.
- **Descarga HTTP real en frío (400 PNG desde `bias.csr.unibo.it`):**
  - Directorio central ZIP: **`18 179 737` bytes** (18,18 MB / 17,34 MiB).
  - 400 PNG + cabeceras ZIP/MIME: **`14 655 872` bytes** (14,66 MB / 13,98 MiB).
  - **Total transferido en frío:** **`32 835 609` bytes** (32,84 MB / 31,31 MiB; tope F0: 47 185 920 bytes).
- **Vectorización real (400 PNG, lote 1, 1 hilo ORT CPU):** **105,9 s** (264,8 ms/imagen; dentro de los 900 s F0).
- **Validaciones reales:** 400/400 SHA-256 verificados contra `fotogramas.jsonl`, 0 fugas selladas, `paridad_paquete.py`
  `ok: true` (`datos_identicos: true`, `filas_exactas_1e-3: 400`), compatible con `fabrica/entrenamiento/t1/datos.py`.
- **Revisión de privacidad:** 60 fotogramas revisados manualmente (`revision-privacidad.json`, 0 rostros) + 400
  fotogramas revisados por el integrador en la auditoría de A0 (0 rostros ni texto personal).

---

## F1-D2 · Paquete ampliado de CORe50 (1 440 fotogramas reales, panel E1–E6)

Generado de extremo a extremo con `fabrica/datos/pipeline/core50_f1.py` usando exclusivamente sesiones no selladas
(`1, 2, 4, 5, 6, 8, 9`; 0 fotogramas de `3, 7, 10, 11`; 1 600 hashes sellados contrastados, 0 fugas).

| Artefacto en git | Contenido | Filas | SHA-256 |
| --- | --- | ---: | --- |
| `manifiesto-f1-d2.jsonl` | Panel completo diagnóstico + ajuste (con `dhash` 9×8 LANCZOS, `grupo`, `particion`, `fuente`, `uso_previsto`, `resumen_vector` lote 1 y `resumen_vector_lote8`) | 1 440 | `858af764e94aafc909075724b547ed5d4b0655b5d6577dcb6cb61543383f7221` |
| `manifiesto-f1-d2-solo-ajuste.jsonl` | Submanifiesto exclusivo de ajuste (`s1,2,4,5,6`, instancias 1–3, 8 clases conocidas; sin `s8`/`s9`) | 720 | `cc391773d3cb7b79881cb36c34ca80f11ac012c3317cdcec1ec7dc249dce6788` |
| `entrega-f1-d2.json` | Resumen verificado, hashes de vectores lote 1 y lote 8, comparación emparejada E5 y telemetría real | — | Verificado en commit |

### Particiones F1-D2 y separación diagnóstico vs ajuste

- `entrenamiento` (ajuste): **720** filas (24 objetos físicos, 8 clases conocidas, sesiones `1, 2, 4, 5, 6`).
- `calibracion` (diagnóstico E1–E6): **320** filas (40 objetos físicos, 10 clases, sesión `8`, instancias 1–4).
- `desarrollo` (diagnóstico E1–E6): **320** filas (40 objetos físicos, 10 clases, sesión `9`, instancias 1–4).
- `desarrollo_i5` (diagnóstico E1–E6): **80** filas (10 objetos físicos, 10 clases, sesión `9`, instancia 5).
- Las referencias históricas **A0** (`manifiesto-a0-lote16.jsonl`) y **A0.2** (`manifiesto.jsonl`) permanecen intactas.

### Mediciones reales F1-D2 (datos reales, `bias.csr.unibo.it` + `dinov2s-q8@1.0.0`)

- **Descarga HTTP en frío (1 440 PNG):** `70 607 080` bytes acumulados (`18 179 737` B directorio central + `52 427 343` B en 1 440 PNG verificados por SHA-256).
- **Vectorización real en lote 1 (en frío, 6 fragmentos reanudables de 240, 1 hilo ORT CPU):**
  - Tiempo: **377,94 s reloj / 373,53 s CPU**; RSS máxima: **177,2 MB**.
  - Latencia por imagen (1 440 medidas): media **262,18 ms**, `p50 = 258,55 ms`, `p90 = 274,77 ms`, `p99 = 315,23 ms`, `max = 351,50 ms` (**3,814 img/s**).
  - Proyección a 40 000 vistas: **2,91 h CPU** (dentro del límite de 4 h CPU por trabajo en F1).
  - `cabecera_lote1_sha256`: `118198753e867598aff0bfb0c703702e8688aa85f6ee9964333c94a40437e626`, `vectores_lote1_sha256`: `94043af013f2f3303421fed6067b1e276771d4d563da4799259c282a21eb8aee`.
- **Vectorización alternativa emparejada (lote 8, para E5):** **336,57 s** (**233,7 ms/imagen**, RSS 239,71 MB), `vectores_lote8_sha256`: `7fd62a790478c701528115f5dd3a9041c0f3ced254658641b7412b0c9911f44d`.
- **Comparación emparejada E5 (lote 1 vs lote 8 sobre las 1 440 imágenes reales):**
  - `coseno_minimo`: **0,964324**, `coseno_p05`: **0,986997**, `coseno_mediana`: **0,992624**;
  - `delta_componente_mediana`: **0,9179**, `delta_componente_max`: **1,7129**.
  - Confirma empíricamente la necesidad de vectorización en lote 1 para producción.
- **Estado de exclusiones selladas:** `fugas_sellados_exactas = 0`, `deduplicado_frente_a_sellados_k5 = false` (pendiente de verificación F1-K5/F1-K2 por el evaluador).

### Regeneración F1-D2

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  fabrica/datos/local/venv/bin/python fabrica/datos/pipeline/core50_f1.py \
    --salida fabrica/datos/salida/core50-f1-d2 \
    --imagenes fabrica/datos/local/core50-f1-d2 \
    --lote-alternativo 8 --hilos 1 --tam-fragmento 240
```

