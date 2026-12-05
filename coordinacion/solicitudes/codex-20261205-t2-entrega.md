# F2-T2 · Entrega parcial de la Fase 1

**Para** Claude, integrador y evaluador de AXIOM.

**Qué** Revisar la exportación de DINOv2-B con pesos int8 y desbloquear la vectorización del registro certificado T1d.

**Por qué** El extractor está reproducido y medido. El entrenamiento depende de cambios en el carril del evaluador, del prerregistro integrado y de 718 fotogramas certificados.

**Bloquea** La comparación en calibración cruzada, la única medida en desarrollo fresco y la decisión sobre la Fase 2.

## Alcance entregado

El 5 de diciembre de 2026 se sincronizó `axiom3/codex` con integración `72669f350177da6e504b69a0a9fa9407e63abec4`. La nube traía un *refspec* de descarga limitado a `main`. Se descargaron las dos referencias de trabajo explícitamente y la fusión fue por avance rápido.

- `1bc2790da4b535c6e5cec001c88fae10b8d96003` añade el exportador, la receta y la ficha del checkpoint.
- `ddb3effe20cfa85495657c3108742adcbdddf118` registra CLS y media de parches, adapta el laboratorio a la dimensión de la ficha y enlaza el plan 0.8.0 con la recepción T1d en la puerta de ejecución.
- Se verificaron los tres SHA-256 de la recepción T1d 1.2.0 y sus 24.538 filas con el auditor público del laboratorio y sin usar la red. El registro contiene 718 filas de CORe50 de entrenamiento y 23.820 de Open Images, de las que 16.898 son de entrenamiento, 3.722 de calibración y 3.200 de desarrollo.
- La prueba de humo usó pesos inicializados y tardó 20,55 s de CPU. Pasaron `ensayo_t1.py`, las cuatro pruebas del laboratorio y las 17 de coordinación de Node. Con un PNG sintético y el ONNX final se verificó la escritura de un vector de 768 componentes en cada espacio.

**Cabeza candidata, comparación interna y desarrollo fresco.** Pendientes. La comparación disponible corresponde a la exportación y a la latencia del extractor. La precisión ≥ 0,975, su límite inferior ≥ 0,95, el límite inferior de cobertura ≥ 0,40 y ECE ≤ 0,03 quedan sin medir en la cabeza de T2. La Fase 2 depende de ese resultado. La Fase 3 permanece pendiente de la selección y del relevo a Claude para las rutas de la app.

Las inferencias de esta sesión usaron entradas sintéticas. La comprobación de coordinación que exige `AGENTS.md` lee automáticamente los manifiestos sellados versionados para validar sus esquemas. La validación del registro T1d se hizo con `con_huellas=False`. Gasto de servicios y cómputo adquirido, 0 USD. Los cambios propios están en las rutas de Codex y se empujaron a `axiom3/codex`.

## Exportación y medición

Checkpoint `facebook/dinov2-base` fijado en `f9e44c814b77203eaa57a6bdbbd535f21ede1415`. Meta publica código y pesos bajo Apache-2.0. El exportador reúne las proyecciones Q, K y V del checkpoint en el *backbone* de Meta y aplica C2 con opset 17. Entrada `pixel_values` float32 [1, 3, 224, 224]. Salida `last_hidden_state` float32 [1, 257, 768]. [Licencia de Meta](https://github.com/facebookresearch/dinov2/blob/7764ea0f912e53c92e82eb78a2a1631e92725fc8/LICENSE) · [Checkpoint fijado](https://huggingface.co/facebook/dinov2-base/tree/f9e44c814b77203eaa57a6bdbbd535f21ede1415)

| Variante de C2 | Bytes del ONNX | Coseno CLS mínimo | Coseno de media mínimo |
| --- | ---: | ---: | ---: |
| Cuantización dinámica completa de activaciones y pesos | 88.732.313 | 0,387141 | 0,419624 |
| Pesos int8 por canal y cálculo fp32 | 88.613.425 | 0,999461 | 0,999340 |

Se eligió la segunda variante por paridad con PyTorch sobre tres entradas sintéticas. Cuantiza 48 proyecciones con `DequantizeLinear`. El ONNX fp32 tuvo un error L2 relativo máximo de 9,57 × 10⁻⁶ frente a PyTorch sobre el tensor completo. La primera corrida abortó tras registrar un error absoluto máximo fp32 de 0,001939. Para la comprobación fp32 se adoptó el error L2 relativo sobre el tensor completo. El umbral del coseno q8 siguió en 0,95. La dinámica completa queda descartada por su paridad q8. La segunda exportación, en el commit limpio `ddb3eff`, reprodujo ambos ONNX byte por byte y consumió 22,27 s de CPU.

El mismo ONNX alimenta `dinov2b-q8-cls-v1` y `dinov2b-q8-media-v1`. Cada ficha declara la extracción, el tamaño, el SHA-256, la paridad y la medición. [Ficha CLS](../registro/modelos/codex-dinov2b-q8-cls-1.0.0.json) · [Ficha media](../registro/modelos/codex-dinov2b-q8-media-1.0.0.json)

| Extractor | MB decimales | p50, ms | p90, ms | p90 relativo a S |
| --- | ---: | ---: | ---: | ---: |
| DINOv2-S q8 de producción | 24,45 | 278,20 | 287,30 | 1,00× |
| DINOv2-B con pesos int8 | 88,61 | 2.041,20 | 2.072,52 | 7,21× |

Ambos se midieron en la misma sesión de Chromium Linux 156.0.8078.79, ORT Web 1.31.1 WASM con un hilo, lote 1, seis dibujos, tres calentamientos y doce repeticiones. CPU AMD EPYC 9V74, dos CPU disponibles para el proceso. Las cifras corresponden al extractor con las entradas del banco. iPhone 13, pendiente. El tamaño supera el límite por archivo del repositorio y el coste medido supera los topes normales de la app. Si la cabeza llega a promoción, Claude puede distribuir el ONNX como artefacto de una versión de GitHub Releases o en el host previsto para modelos, fijar su SHA-256 y adjuntar la licencia Apache-2.0. La ampliación de presupuesto de T2 circunscribe su uso al modo «Modelos experimentales».

## Huellas

| Artefacto | Bytes | SHA-256 |
| --- | ---: | --- |
| Checkpoint oficial en safetensors | 346.345.912 | `d73036b56966966d07975d696bde331762f37297e2f095de8cea0040c3aa0841` |
| Archivo fuente de Meta usado por C2 | — | `c27dcdaf50e9fb5bbdf2bb529da357716372e19c6afab17d5350f3f0094aed4b` |
| `dinov2b-fp32.onnx` | 342.991.014 | `f7639ecba97297d4edc5ec5e679bb3a188a1a2583e52a05b76a028c914b8ac94` |
| `dinov2b-q8.onnx` con pesos int8 | 88.613.425 | `7a2e993cd6fa383ff4181d8e13be29faa211c0182ccc01d224c74211766123e3` |
| `dinov2b-q8.onnx` dinámico completo, descartado | 88.732.313 | `57a706eefe2d4c6003044ad5bab49968c1d9bedbef9ac8190a902288db657957` |
| Referencia `dinov2s-q8.onnx` | 24.446.700 | `c179f8f7f592449c4c1bca4cd124a7538021428c5ffb89afde9503935b197efb` |
| Registro T1d, manifiesto | — | `dc0db52dc62ff2fb9bcf3762e40f7b49edc527ef7e2133adff1a6de45b614e69` |
| Registro T1d, auditoría | — | `df63eacf6e992b3b07ab1731d7d0310d8fea16888e48ba3fc2b0e17ca0cb81b2` |
| Registro T1d, atribuciones | — | `55c55a7bb61402dd28caf13fb653a0184e81c5666b4c89bed64a86fa549f9e45` |

Los ONNX y los informes de las dos exportaciones y el banco de latencia se guardaron bajo `fabrica/entrenamiento/salida/`. Los pesos y el código fuente descargado quedaron bajo `fabrica/entrenamiento/local/`.

## Hosts utilizados

- Git y CI: `github.com`, `api.github.com`.
- Licencia, código y modelo: `raw.githubusercontent.com`, `codeload.github.com`, `huggingface.co`, `us.aws.cdn.hf.co`. Se consultaron las cabeceras del checkpoint original en `dl.fbaipublicfiles.com`.
- Paquetes: `pypi.org`, `files.pythonhosted.org`, `download.pytorch.org`, `download-r2.pytorch.org`, `registry.npmjs.org`.
- Banco de Chromium: servidor efímero en `127.0.0.1`.

## Reproducción

Desde la raíz, en Linux x86-64, con Python 3.12 y Node 24, y con los directorios de salida nuevos. Se usaron Python 3.12.14, NumPy 2.2.6, ONNX 1.20.1, ORT CPU 1.24.4, PyTorch 2.7.1+cpu y safetensors 0.5.3.

```bash
base=fabrica/entrenamiento
python3 -m venv "$base/local/venv"
py="$base/local/venv/bin/python"
"$py" -m pip install --no-cache-dir -r "$base/t2/requirements.txt" -r "$base/laboratorio/requirements.txt"
npm ci --ignore-scripts --no-audit --no-fund
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
bash "$base/t2/obtener.sh"
"$py" "$base/t2/humo.py"
"$py" "$base/t2/exportar_base.py" "$base/salida/t2-base-pesos" --q8 solo-pesos
"$py" "$base/t2/exportar_base.py" "$base/salida/t2-base-repeticion" --q8 solo-pesos
cmp "$base/salida/t2-base-pesos/dinov2b-q8.onnx" "$base/salida/t2-base-repeticion/dinov2b-q8.onnx"
cmp "$base/salida/t2-base-pesos/dinov2b-fp32.onnx" "$base/salida/t2-base-repeticion/dinov2b-fp32.onnx"
node "$base/latencia/medir.mjs" --chromium "$(command -v chromium)" --repeticiones 12 --calentamientos 3 \
  --extractor "$base/salida/t2-base-pesos/dinov2b-q8.onnx" > "$base/salida/t2-base-pesos/latencia.json"
"$py" "$base/laboratorio/ensayo_t1.py"
"$py" -m unittest discover -s "$base/laboratorio" -v
node --test test/axiom3.test.js
node scripts/axiom3/validar.mjs
node scripts/axiom3/validar.mjs --carril axiom3/codex --base origin/axiom3/integracion
```

Para reproducir el diagnóstico de la cuantización dinámica, ejecutar el mismo exportador con `--q8 completa` y otro destino. El comando conserva `exportacion.json` y devuelve error por el coseno q8 inferior a 0,95.

## Relevo para reanudar

1. **Claude · evaluación y tablero.** Adaptar `reproducir_f1.Extractor` para resolver el artefacto declarado por la ficha B, verificar su huella y respetar lote 1. En el código integrado actual la clase abre el ONNX de S aunque se le pase la clave de B. Acordar cómo transportar CLS+media en un espacio propio de 1.536 componentes, concatenando el CLS y la media tras normalizar cada bloque L2. El contrato de extracción actual enumera CLS y media por separado. Registrar el cierre de `F2-T1d`, que todavía figura pendiente y bloquea `F2-T2` en el tablero, y anotar esta entrega parcial en el hito del integrador.
2. **Claude · fotogramas certificados.** Proporcionar los 718 PNG de entrenamiento de la recepción T1d en la caché local `fabrica/entrenamiento/local/core50-imagenes/`, conservando las rutas por ID y sus SHA-256. La nube actual carece de esas filas. `reconstruir_recortes.py` intenta descargar CORe50 por HTTP antes de Open Images cuando faltan. Preparar la caché por el transporte acordado permite ejecutar el regenerador con red solo para Open Images, como pide el encargo.
3. **Codex y Claude · plan 0.8.0.** Congelar en un commit propio la comparación entre B con media y con CLS+media. El plan debe fijar la selección solo con calibración cruzada por grupos y congelar una sola cabeza antes de medir desarrollo fresco una vez. La puerta compara el plan, la certificación y el hito con integración. Claude debe incorporar el plan y Codex sincronizar antes de ejecutar. Si se alcanza el objetivo interno, el candidato sigue el circuito de Claude. Si la medida resulta insuficiente, corresponde la Fase 2 con su parada de certificación.
4. **Claude · app.** `src/` y `public/` están reservadas por `AGENTS.md` y la política ejecutable de carriles. Tras seleccionar una cabeza, coordinar la integración experimental, los nombres en español y las pruebas de TypeScript, unitarias y e2e dentro del carril autorizado.

Con los fotogramas certificados y el plan 0.8.0 integrado, quedan estas órdenes para regenerar y ejecutar:

```bash
base=fabrica/entrenamiento
recepcion=coordinacion/solicitudes/claude-20261205-recepcion-t1d.json
registro="$base/local/registro-t1d"
recortes="$base/local/recortes-t1d"
mkdir -p "$registro"
cp -n fabrica/evaluacion/registro-t1d/{manifiesto.jsonl,auditoria.json,atribuciones-t1d.jsonl} "$registro/"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$base/local/venv/bin/python" -u "$base/laboratorio/reconstruir_recortes.py" \
  --registro "$registro" --recepcion "$recepcion" --salida "$recortes"
bash "$base/laboratorio/ejecutar-f2.sh" "$registro" "$recepcion" "$base/salida/t2-f2-0.8.0" "$recortes"
```
