# B5 · Vectorización a gran escala, incremental y reanudable

Receta del carril `antigravity` preparada para generar ~40 000 vectores visuales en F1 con el extractor de
producción `dinov2s-q8@1.0.0` (`espacio: dinov2s-q8-cls-v1`, dimensión `384`, **lote 1**, sin normalización L2,
preprocesado bicúbico 224×224 ImageNet idéntico a `src/perception/live.ts` y A0.2).

## Características clave (`vectorizar_lote.py`)

- **Fragmentación y reanudación atómica:** divide el conjunto en fragmentos (`--tam-fragmento 256`), escribe cada
  fragmento mediante `.part` + `os.replace` y guarda sus SHA-256 en `progreso_vectorizacion.json`.
- **Recuperación ante corrupción:** si un fragmento en disco se corrompe o trunca, su SHA-256 falla y se recalcula
  automáticamente sin repetir los fragmentos intactos.
- **Control de presupuesto de CPU:** lee `max_cpu_horas_por_trabajo` de `coordinacion/presupuesto.json` y se
  detiene de forma limpia conservando los fragmentos ya confirmados.
- **Aislamiento de espacio vectorial:** rechaza mezclar fragmentos o paquetes con distinto `espacio` o distinto
  `extractor_sha256`.
- **Telemetría (`telemetria.json`):** hash del extractor, espacio vectorial, preprocesado exacto, CPU/SIMD/ORT,
  latencia media/p50/p90/p99, memoria RSS máxima, proyección a 40 000 vistas y validación automática contra
  `coordinacion/contratos/vectores.schema.json`.

## Prueba de humo (sin red)

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  python3 fabrica/datos/vectorizacion/humo.py fabrica/datos/salida/receta-vectorizacion-humo
```
