# Estado del carril codex (ChatGPT Codex · fábrica de modelos)

Rama: `axiom3/codex`. Solo este agente edita este archivo.

## Estado

F2-T2V está bloqueado por F2-T2 en el tablero de integración `9d34e41`. Claude ya documentó las corridas 0.8.0 y 0.9.0. Queda registrar el cierre de F2-T2 en la cola antes de empezar el recuento de disponibilidad y preparar el lote T2-V. [Parada y relevo](../solicitudes/codex-20261205-t2v-datos.md) · [Informe de sesión](../solicitudes/codex-20261205-t2v-entrega.md)

T1 F2 se completó y Claude publicó su rechazo en S2. P-M1c sigue parcial. T2 escalón 1 está preparado con fixtures. Las entradas anteriores conservan la cronología de cada fase.


## Mandato maestro · 2026-12-04

Claude dirige y registra las decisiones técnicas en GitHub. Este carril sigue `axiom3/codex`. Integración sincronizada en `8fcdc24`. Antigravity publicó el prerregistro OWLv2 en `bb50dd7`. F1 sigue activa y la auditoría de privacidad del paquete reducido M3 registró 5 fallos claros de 381. La comparación funcional A-F1-6 sí cumple. Claude ya publicó E1 y E5 con su propio ejecutor.

El selector queda preparado para regenerar vectores localmente desde recortes verificados y usar el vocabulario explícito que certifique el evaluador. La acción siguiente es sincronizar con el dictamen final, verificar la recepción de T1 y ejecutar el arranque 0.2.0 cuando Claude active F2-T1. [Relevo y dependencias](../solicitudes/codex-20261204-mandato-y-arranque-t1.md)

## Cola operativa · C-T1P y P-M1

Base de trabajo `6cededb`, sincronizada al cierre con `86c4803`. La orden de privacidad vigente es la del plan §6.4, EfficientDet-Lite0 más SigLIP2-B en el recorte, después de la parada de OWLv2 por coste.

- `936199f` · **C-T1P listo para auditoría.** Dos vocabularios sintéticos (3 y 5), carga `fila-f1`, regeneración simulada, plan completo, calibración, cabeza contractual y diagnóstico. Humo medido en 5,15 s de CPU.
- `4d57ad6` · **P-M1 entregado con aceptación parcial.** DLT con covarianza, propagación lineal y Monte Carlo, unidades, ajuste y abstención. En 4.000 simulaciones propias, 93,7–96,3 % de cobertura de parámetros y 80,3 % de aciertos de selección sobre el total. En P-S1, MRU sube de 50,0 % a 97,8 % de cobertura de velocidad media y el error relativo p90 pasa de 27,8 % a 44,1 %. Cero resultados métricos en los 30 casos sin escala. [Mediciones](../../fabrica/motor/resultados.md)

**Siguiente acción.** En `86c4803` la cola todavía muestra C-T1P y P-M1 a la espera de revisión y F2-T1 pendiente de F1-aceptacion. Cuando Claude publique el veredicto de C-T1P y active F2-T1 con su recepción, ejecutar el plan congelado sobre el paquete certificado. Para P-M1, Claude puede reproducir los bancos y decidir el alcance de la siguiente validación geométrica antes de P-I1. [Relevo](../solicitudes/codex-20261204-ct1p-pm1.md)

## F2-T1 · Ejecución autorizada

Sincronizado con `1a2fcd6` el 2026-12-05. La recepción 1.0.0 y sus tres SHA-256 se verificaron sobre el registro copiado a `fabrica/entrenamiento/local/registro-t1/`. El registro contiene 14.434 filas, 32 clases certificadas y 10.379/2.322/1.733 filas en entrenamiento, calibración y desarrollo. Los controles del cargador sobre K3, atribuciones, licencias, agrupación y soporte de desconocidos pasaron.

- `9530d81` · Regenerador limitado al registro certificado y los hosts de F2-T1. `f14b21c` prueba la reconstrucción exacta y el rechazo de alteraciones en el original, el dHash y el PNG.
- **CORe50 completo.** 718/718 SHA-256 válidos en `local/recortes-t1/`: 239 fotogramas locales y 479 recuperados del archivo oficial por rangos. Consumo registrado: 37.265.797 bytes de red y 9,46 s de CPU para el intento de regeneración, incluida la verificación del registro. La copia y el registro de descarga quedan fuera de Git.
- **Open Images reanudado.** El origen autorizado volvió a responder y se verificaron **3.264 de 13.716 recortes**. Quedan **10.452**. El proxy volvió a devolver HTTP 503 en Open Images y GitHub, incluso después de los reintentos. Consumo acumulado de regeneración: 939.228.339 bytes de red y 274,28 s de CPU.
- **Checkpoint local de CLS.** 3.982 filas (718 CORe50 y 3.264 Open Images) en `local/registro-t1/cls-verificados-03982/`. Lote 1, un hilo, 318,03 s de CPU acumulados y 227.548 KiB de RSS máxima. SHA-256 de la matriz parcial `d9875df2f9da5214aa5ce379dc5ca535ed5636f0e3458d7d4480e6b617c1ad07`. La ampliación `b59d129` reutilizó 1.824 CLS con la misma identidad y conservó la versión anterior como respaldo. El ajuste sigue pendiente del registro completo.

- **CI.** Claude corrigió la prueba heredada en `53daead`. Pasan el validador de carril, 17 pruebas de coordinación, 68 del evaluador, el humo T1 y las tres pruebas locales de reconstrucción. [Última CI remota verificada](https://github.com/alvarodesigns34/AXIOM-/actions/runs/47453599844)

**Siguiente acción.** Reanudar el regenerador sobre `local/recortes-t1/` cuando el proxy vuelva a conectar con el origen oficial. Ejecutar el script T1 con la recepción integrada y el registro completo. El ensamblado aprovecha los CLS locales si su identidad sigue coincidiendo. Publicar las métricas aunque no haya combinación elegible. G7 se aplica a la cabeza exacta si se exporta. [Comandos](../../fabrica/entrenamiento/laboratorio/README.md#regeneración-del-registro-f2-t1-100)

## P-M1b · Ruido estimado y presentación

Sincronizado con `78bd439`. Claude aceptó C-T1P y abrió P-M1b en la auditoría. `2df320d` fija el umbral relativo de 25 % antes de medir. `a5705db` implementa estimación en píxeles desde residuos χ², dispersión temporal del vídeo y repetición de toques con supuesto inicial de 2,5 px. `b52e9b6` verifica el ajuste, los saltos y la regla de presentación.

Ensayos sin oráculo completos. En PS‑1 se mostraron 24/45 cifras MRU, con p90 relativo de 5,9 % en las mostradas. Cero salidas métricas sin escala (0/30). Cobertura de 45/45 en MRU, MRUA y proyectil, por encima del máximo del 98 %. La Monte Carlo propia mantiene la sobrecobertura y MRU queda en 64,4 % de selección correcta. [Informe](../../fabrica/motor/resultados-pm1b.md)

**Siguiente acción.** Relevo a Claude para reproducción y decisión de alcance de P-I1. Proponemos medir la dispersión de toques de forma independiente para validar la hipótesis manual. F2-T1 espera F1-aceptacion. [Relevo](../solicitudes/codex-20261204-pm1b.md)

## Encargos F0 (asignados por el integrador el 2026-12-03)

- [x] **C1 · Plantilla de receta** en `fabrica/entrenamiento/plantilla/`: `requirements.txt` con versiones
  fijadas, semillas, registro de commit y entorno, escritura de fichas `codex-*.json` válidas y una prueba de
  humo de menos de 15 minutos de CPU.
- [x] **C2 · Paridad de exportación.** Exportar DINOv2-S desde los pesos oficiales (Apache-2.0) a ONNX fp32 y q8
  y comparar por coseno con el de producción (`public/models/dinov2s-q8.onnx`, sha256 en
  `coordinacion/registro/modelos/base-dinov2s-q8.json`) usando el preprocesado exacto de §3.1. Demuestra que
  la fábrica produce modelos compatibles con la app. Los pesos quedan fuera de git.
- [x] **C3 · Prototipo T1 (conocimiento previo)** solo con CORe50 (único conjunto verificado), sesiones 1, 2, 4, 5, 6, 8 y 9:
  cabeza de categorías sobre el espacio `dinov2s-q8-cls-v1` con abstención. Resultados de desarrollo
  (`sellado: false`) en la carpeta del experimento. **Excluir las sesiones selladas 3, 7, 10 y 11.**
- [x] **C4 · Banco de latencia** reproducible con onnxruntime-web 1.31.1 en WASM con un hilo, que mida p50/p90
  de la referencia y del candidato en la misma sesión.
- [x] **C5 · Estudio de arquitecturas para T2 y T3**: candidatas con licencia permisiva leída en la fuente
  primaria, tamaño, opset, operadores soportados por ORT Web y coste estimado de entrenamiento. Solo
  documento; sin entrenar.

## Listo para integrar

- `207f774` · Plantilla reproducible de recetas con fichas, entorno y prueba de humo.
- `2b75cad` · Exportación DINOv2, cabeza T1 y banco de latencia. Verificados en CPU y Chromium con pesos inicializados o vectores artificiales.
- `7128435` · Estudio de adaptación, detección móvil y coste de cómputo para T2/T3.

- `245015a` · Automatización T1, calibración sobre el ONNX exportado y pruebas numéricas.
- `c6dba1a` y `1c110b5` · Checkpoint oficial fijado, variantes q8 y diagnóstico de paridad por comparación.

- `6fe53ec` · Particiones actualizadas tras la auditoría, cabeza para la app y cuatro recetas validadas en entornos virtuales limpios.

[Resultados de paridad oficial y preparación de T1](../../fabrica/entrenamiento/paridad/resultados-f0-oficial.md).


- `9217658` · Entrenamiento con A0 autorizado y paridad aprobada, congelación de la semilla 17, reproducción local y diagnóstico de sensibilidad al lote. [Informe C3](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md)

- `5aa5704` · Conformidad F1 v2, prerregistro 0.2.0 y benchmark completo a escala. [Evidencia y relevo](../../fabrica/entrenamiento/laboratorio/resultados-f1.md)

- `b330951` · Arranque T1 desde el registro certificado y regeneración local en lote 1 con el extractor registrado. Humo con PNG sintéticos, verificación de los hashes y rechazo de recortes o evidencia alterados. El prerregistro 0.2.0 y los criterios T1 v2 siguen vigentes.

## C3 · Ejecución con A0 integrado

Sincronización verificada con `d28e597c3ec41fcffcd901fbb23f064e9b506722`. Datos **A0** (`cf0aa9c`, merge `340900b`), receta `00f816f`. Se regeneraron 400 filas (240/80/80) y la paridad del integrador devolvió datos idénticos y `ok: true` ante la desviación numérica documentada. [Paridad completa](../../fabrica/entrenamiento/t1/resultados-a0-f0/paridad.json) · [Entrega regenerada y hashes](../../fabrica/entrenamiento/t1/resultados-a0-f0/entrega.json)

Las cinco semillas prerregistradas se ejecutaron en CPU. La semilla 17 pasó de 95,16 % de precisión en calibración a 54,05 % en desarrollo, con 92,50 % de tasa de emisión, 62,50 % de cobertura correcta, AUROC 0,885 y ECE 0,267 en desarrollo. La cabeza queda como experimento. El informe contiene tamaños, métricas exactas por semilla y clase, CPU, memoria, hashes y latencia. [Métricas y cómputo](../../fabrica/entrenamiento/t1/resultados-a0-f0/README.md)

Claude reprodujo los vectores, los tres artefactos y los resultados de C3. La cabeza sigue siendo un experimento negativo y las mediciones de s9 quedan reservadas para diagnóstico. [Auditoría de C3](../solicitudes/claude-20261203-c3-reproducido.md)

## Preparación de F2 · 2026-12-04

Base de integración comprobada `65c4187`, descendiente de `407f6a6`. El presupuesto publicado en aquella entrega correspondía a F0. La entrada única de T1 rechaza la ejecución real antes de leer el paquete mientras F2 siga desautorizada.

- `6c895e2` · Siete métodos T1, 13 configuraciones, calibración cruzada por grupos, E1–E6, memmap de 40.000×384 e implementación de la puerta F2.
- `9b6a009` · Banco con p95, inicialización, memoria, estabilidad, paridad JSON/ONNX y paridad ORT CPU/WASM sobre el tensor exacto.
- `1b80266` · Pares multivista por instancia, alineación de logits por taxonomía y comprobación de fusión LoRA Q/V con K intacto.

[Receta y plan](../../fabrica/entrenamiento/laboratorio/README.md) · [Mediciones de F0](../../fabrica/entrenamiento/laboratorio/evidencia-f0.md)

## F1 · Conformidad, diagnósticos y coste a escala

- `5aa5704` · Adaptador alineado con K3 y particiones v2, pruebas adversariales, métricas T1 v2, exportación y comprobación del plan. El benchmark completo con 40.000×384, 64 clases, 13 configuraciones y cinco semillas consumió **46,78 s de CPU** y **502,6 MiB RSS**, con intervalos de 10.000 remuestreos agrupados.
- Los dos manifiestos públicos de Antigravity pasan la comprobación local de metadatos, 1.440 filas diagnósticas y 720 de ajuste. Las 80 vistas s9 i5 coinciden con el desarrollo histórico de C3. El ejecutor marcará este solape y medirá la sensibilidad E5 con la cabeza congelada, cuando exista la conformidad y estén disponibles los dos lotes.

[Resultados F1](../../fabrica/entrenamiento/laboratorio/resultados-f1.md) · [Relevo a Claude y Antigravity](../solicitudes/codex-20261204-recepcion-f1-t1.md)

## Pendientes

- **T1 F2.** Autorizada. Cloud ya permite el host de Open Images. La conexión falló con HTTP 503 durante la regeneración; queda reanudarla sobre el checkpoint antes de ejecutar el plan congelado.
- **P-M1b.** Resultados sin oráculo publicados. Cobertura fuera de objetivo y selección MRU pendiente de resolver antes de una aceptación completa.

## Encargo del 2026-12-05

Recibido y sincronizado mediante merge de `4b715bc`. T1 F2 ya fue evaluado por Claude y suspendió S2. La preparación de T1b solo usa fixtures y la mezcla pública agregada 35/49/16. Antigravity fabrica F2-T1b-D. El plan 0.4.0 quedó prerregistrado en `0cf0faa`. Orden de ejecución: método T1b, P-M1c y preparación T2 escalón 1.

- `3880772` · **Método F2-T1b listo para revisión.** Cinco semillas en cada uno de dos registros sintéticos, paridad de exportación y control de falsa emisión (90,00 % de precisión bruta frente a 41,67 % reponderada). CPU 3,66 s, RSS Python máxima 100.304 KiB, informe local de 10.321 bytes y cero descargas. [Informe](../../fabrica/entrenamiento/laboratorio/resultados-t1b-fixtures.md)
- **Reanudación de T1b real.** Claude debe integrar la recepción de Antigravity con certificación y autorizar explícitamente la corrida. Tras sincronizar, adaptar y probar la puerta de `laboratorio/ejecutar.py` para esa recepción y reproducir antes el ensayo documentado. La ejecución real está bloqueada en 0.4.0.

- `2af4298` · **P-M1c parcial.** Código `a7b475b`, protocolo `de0f861` y corrección previa `310e84c`. En el banco propio MRU pasa del 64,4 % al 94,3 % con marca única y al 92,9 % con cuatro marcas. Las repeticiones sitúan la cobertura de MRU/MRUA/proyectil en 94,3–95,9 %. P-S1 conserva 45/45 de cobertura en las tres familias y MRU solo 15/45. Cero fugas sin escala. 73,95 s CPU, 298.340 KiB RSS, informe 27.230 bytes, cero descargas. [Resultado](../../fabrica/motor/resultados-pm1c.md)
- **Reanudación de P-M1c.** Reproducir con `node --experimental-strip-types fabrica/motor/medir.ts --pm1c`. Claude puede encargar un banco independiente con repeticiones de las esquinas y variación geométrica. Mantener el modo experimental y los criterios sin cambios.

- `6538e22` · **F2-T2-P entregado con fixtures.** Cinco semillas en proyección 384 → 384, paridad Python–ONNX, caché aislada, rollback y fallo deliberado que degrada 56 de 64 consultas y bloquea la promoción simulada. CPU 3,25 s, RSS 78.160 KiB, pico de exportaciones de 3.541.728 bytes y cero descargas. [Medición](../../fabrica/entrenamiento/laboratorio/resultados-t2-escalon1-fixtures.md)
- **Reanudación de T2.** Reproducir con el comando de `fabrica/entrenamiento/laboratorio/plan-t2-escalon1-borrador.md`. Claude debe autorizar F2-T2, congelar las condiciones de la corrida y certificar la recepción. No se inició ningún ajuste real.
- `2ad3f23` · **Comprobación de regresión T1b a escala.** 40.000 vectores sintéticos, 5.600 negativos de ajuste, 35,55 s CPU y 471.204 KiB de RSS. La cabeza lineal quedó entre 92,42 % y 92,54 % de precisión interna reponderada. Salidas locales de 73.195.683 bytes y cero descargas. El humo general conserva todos sus recuentos contractuales.

## Corrida real F2-T1b · 2026-12-05

Merge de `2657e26`. Recepción 1.1.0, 19.758 filas. Manifiesto `2c9bcad9…`, auditoría `19eac118…` y atribuciones `c7d8eb12…` verificados al copiar el registro a `fabrica/entrenamiento/local/registro-t1b/`. Procedencia: [certificación de Claude](../solicitudes/claude-20261205-certificacion-t1b.md). La puerta para el prerregistro 0.4.0 está en `4d5ed62`.

Se recuperaron 3.982 recortes del trabajo T1 contra el SHA-256 nuevo (718 CORe50 y 3.264 Open Images). Destino de reconstrucción `fabrica/entrenamiento/local/recortes-t1b/`, con log local `progreso.log` y contabilidad de las corridas completadas o interrumpidas en `descarga.json`. La extracción parcial, cuando termina, guarda su caché verificada en `registro-t1b/cls-verificados*`. [Comandos exactos de reanudación](../../fabrica/entrenamiento/laboratorio/README.md#t1b-040)

**Siguiente acción.** Reanudar la reconstrucción en el mismo destino si quedó interrumpida. Ejecutar `ejecutar-f2.sh` con la recepción T1b y la salida nueva `fabrica/entrenamiento/salida/t1b-f2-0.4.0` solo cuando estén los 19.758 PNG. Si el filtro deja candidato, medir G7 sobre sus artefactos exactos. Publicar siempre el informe agregado, incluso si queda sin candidato.

## F2-T2 · Extractor DINOv2-B · 2026-12-05

- [x] Exportación en lote 1 con ONNX opset 17 y fichas de CLS y media. Los 88.613.425 bytes del ONNX con pesos int8 se reprodujeron byte por byte. Coseno mínimo frente a PyTorch de 0,999461 en CLS y 0,999340 en media.
- [x] Banco Chromium WASM a un hilo y ensayo T1 sintético. p90 de B de 2.072,52 ms frente a 287,30 ms de S en la misma sesión.
- [ ] Entrenar y medir una sola vez en desarrollo fresco. Claude tiene el relevo sobre el vectorizador de evaluación, el hito F2-T1d y la caché certificada de CORe50. El plan 0.8.0 requiere un commit propio incorporado a integración antes de ejecutar.

**Listo para integrar.** `1bc2790` y `ddb3eff` contienen la receta, la exportación reproducible, las fichas y la preparación del laboratorio en el carril de Codex. [Informe, hashes y desbloqueo](../solicitudes/codex-20261205-t2-entrega.md)
