# A0.1 · Paquete reproducible de CORe50 para T1

Receta del carril `antigravity` que genera el paquete de **400 vectores CLS crudos** de CORe50 (vista original,
`normalizada_l2: false`, **lote 1**, espacio `dinov2s-q8-cls-v1`, extractor `dinov2s-q8@1.0.0`) para el
entrenamiento de T1 (`codex`).

## Cambios de A0.1 (tras auditoría `claude-20261203-a0-1-correcciones.md`)

1. **Lote 1 (`--lote 1` por defecto):** una inferencia por imagen, igual que el reconocimiento en vivo de la app
   (`src/perception/live.ts`) y `vectorizar.py --individual`, evitando la dependencia del lote en la cuantización
   dinámica q8 (riesgo R8).
2. **Paridad en dos niveles (`fabrica/evaluacion/paridad_paquete.py`):**
   - **Datos (exacta y fatal):** `id`, `ruta`, `sha256`, `sesion`, `instancia`, `objeto`, `clase`, `clase_core50`,
     `particion`, `licencia` y `privacidad` deben coincidir byte a byte con `manifiesto.jsonl`.
   - **Vectores (envolvente numérica):** acepta la variación propia de `dinov2s-q8` entre CPUs (`|Δ norma| <= 1,5`,
     `|Δ componente| <= 1,5`, mediana `<= 0,6`) y publica las desviaciones medidas.
3. **Prueba de humo portable (`humo.py`):** sustituye `norma_l2_sintetica_0` (dependiente de la CPU) por
   dimensión 384, finitud/no nulidad, repetibilidad coseno ≥ 0,999 entre dos ejecuciones en lote 1 y la suite de
   regresión `test_core50.py` (7 pruebas sin red).
4. **Certificaciones derivadas de evidencias verificables:**
   - `privacidad_revisada` se calcula a partir de `revision-privacidad.json` (archivo presente, muestra ≥ 50,
     todos los IDs dentro de la selección, 0 hallazgos, SHA-256 copiado a `entrega.json`).
   - `deduplicado_frente_a_sellados` se calcula a partir de `sellado.fugas`, contraste contra las 1 600 huellas
     SHA-256 selladas de `fotogramas.jsonl` y ausencia de duplicados internos (`metodo: "sha256_e_id_exactos"`).
     El carril `antigravity` no descarga sesiones selladas; la comprobación de casi duplicados frente a sellados
     la realiza el evaluador (auditoría A0: CLS coseno máx. 0,914; dHash distancia mín. 9).
5. **Endurecimiento HTTP (`_ClienteHttpPersistente`):**
   - Aborta de inmediato sin reintentos ante HTTP `200` a una petición `Range` (evita descargar el zip entero de
     5,89 GB), `Content-Length` ausente o inválido, o cuerpo mayor que el rango pedido.
   - Tope total duro de descarga: **`MAX_BYTES_DESCARGA_F0 = 25 MB`** (≈ 15 MB para los 400 PNG + directorio
     central ZIP; muy por debajo de los 2 GB de F0).

## Trazabilidad de la versión anterior (A0, lote 16)

Mientras `codex` ejecuta C3 con A0, se conserva intacta la trazabilidad de A0 en `referencia-a0-lote16.json` y en
el campo `version_anterior_a0` de `entrega.json`:

- Commit antigravity: `00f816f` · Integración: `340900b` · Lote: `16`
- `manifiesto_sha256` (A0): `454cf7bb1700418ba0a0e633cbddac768807be97ea4c80b63fb7a647ae5e2720`
- `cabecera_sha256` (A0): `317a4603bf349bbe5a55086ea6a32210aed73ca182b0d7916d34d4a229cb1a92`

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

## Entorno y cifras medidas en la regeneración de A0.1 (datos reales)

- **Entorno:** `Intel(R) Xeon(R) CPU @ 2.30GHz` (2 vCPU, SIMD `avx`, `avx2`; sin `avx512_vnni`), Python `3.12.16`,
  ONNX Runtime `1.24.4`, NumPy `2.2.6`, Pillow `11.2.1`.
- **Vectorización real (400 PNG, lote 1, 1 hilo ORT CPU):** **106,34 s** (265,9 ms/imagen; dentro de los 900 s F0).
- `manifiesto_sha256` (A0.1): `5fbe3cef227058775de88888d098dd40998bfc824b76a7653ea0a8f0b5e5cc42`
- `cabecera_sha256` (A0.1): `8fd11e21207c8f264d28844a39dd16e0f49eadc8a6c356fdc8add3f7c08e015e`
- **Revisión de privacidad:** 60 fotogramas revisados manualmente (`revision-privacidad.json`, 0 rostros) + 400
  fotogramas revisados por el integrador en la auditoría de A0 (0 rostros ni texto personal).
