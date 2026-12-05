# Laboratorio AXIOM 3.0

C3 se conserva como experimento negativo reproducido. En F1 la comparación a escala usa vectores sintéticos. E1 y E5 requieren conformidad y transporte local autorizados. La selección real de T1 se abre con F2. [C3 y su reproducción](../../../coordinacion/solicitudes/claude-20261203-c3-reproducido.md) · [Plan del integrador](../../../docs/axiom3/plan-f1-f2.md)

## Humo de F0

Desde la raíz, con Python 3.12, Node 24, Chromium y el entorno fijado de la plantilla:

```bash
base=fabrica/entrenamiento
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$base/local/venv/bin/python" "$base/laboratorio/humo.py"
"$base/local/venv/bin/python" "$base/latencia/humo.py"
```

El primer comando comprueba siete métodos, 13 configuraciones, cinco semillas, tres cabezas exportables, E1–E6, tres objetivos T2, una migración simulada, el contrato de propuestas de T3 y una lectura memmap de 40.000×384. También prueba cuantización dinámica y estática QDQ sobre una cabeza de fixture. El segundo mide Chromium con el extractor registrado y una cabeza sintética en JSON y ONNX, incluyendo sensibilidad a lote y diferencia nativa. Los archivos visibles de humo son `salida/laboratorio-auditoria.json` y `salida/receta-latencia/latencia.json`. La receta del auditor fija métricas estructurales independientes de la máquina. Los timings y la calidad sintética son comprobaciones del código.

## Comparaciones T1 y calibración

| Método | Ajuste y salida | Representación en la app actual |
| --- | --- | --- |
| Prototipos | Centro unitario por categoría, media ponderada | Equivalente a una cabeza lineal sin sesgo |
| Multiprototipos | K-means coseno ponderado por categoría con semilla fijada | Diagnóstico |
| 1-NN | Máxima similitud coseno por categoría, con empate por orden canónico de clases | Diagnóstico |
| k-NN | Voto ponderado por categoría, con empate por orden canónico de filas | Diagnóstico |
| Lineal | Regresión de mínimos cuadrados con regularización L2 y sesgo libre | Cabeza lineal |
| Logística | Softmax multinomial con gradiente por minilotes y regularización | Cabeza lineal |
| MLP ligero | Una capa ReLU de 32 unidades, misma pérdida y minilotes | Diagnóstico |

Se normaliza L2 en el espacio de producción. Cada categoría tiene el peso fijado en el plan y cada instancia física aporta el mismo peso inicial dentro de su categoría. Para k-NN el peso influye en el voto; 1-NN conserva la semántica estricta de un vecino. La ejecución ordena por ID, usa una semilla declarada por repetición y puntúa por bloques de 128 consultas. Los vecinos escalan en tiempo como búsqueda exacta sobre el ajuste. Los pesos y memorias experimentales viven en `salida/`. Evita varias ejecuciones simultáneas bajo un mismo presupuesto.

La política distingue tres decisiones:

1. **Predicción top-1.** Sale del clasificador.
2. **Puntuación para emitir o abstenerse.** Máximo, margen top-1/top-2, similitud coseno al centro de clase más cercano o 1 menos entropía softmax normalizada. Un score alto no garantiza pertenencia. Los empates entran juntos al elegir el umbral.
3. **Confianza de corrección.** Sigmoide de la puntuación, temperatura de logits que minimiza la pérdida binaria de corrección del máximo, o regresión isotónica ponderada por grupos. La temperatura conserva el argmax. La calibración de confianza y la aceptación se auditan por separado.

El umbral global se ajusta con la regla de precisión de referencia, soporte mínimo de 100 aceptadas y límite inferior de Wilson. La variante por categoría exige además al menos 10 grupos y un límite de precisión por bootstrap agrupado. Cada categoría sin soporte se abstiene. La validación cruzada separa grupos enteros. Las políticas se ajustan en los grupos de ajuste del pliegue y se puntúan solo en los retenidos. La tasa de emisión usa todas las filas; la precisión usa todas las emitidas. La cobertura correcta usa las filas cuya etiqueta está en el vocabulario de la cabeza. El rechazo usa solo desconocidos explícitos. Las categorías conocidas fuera del vocabulario se cuentan aparte y una emisión sobre ellas penaliza la precisión. La cobertura del vocabulario informa por separado el porcentaje de la taxonomía activa y el porcentaje de ejemplos conocidos de la vista. La exactitud equilibrada convencional es la media del recall top-1 de las clases conocidas observadas, incluidas las conocidas ausentes del vocabulario con recall cero. También se informa una variante que cuenta la abstención como fallo en conocidos y, por separado, el promedio de cobertura correcta y rechazo. AUROC usa los ejemplos del vocabulario como positivos y los desconocidos explícitos como negativos. ECE contrasta confianza con corrección top-1, incluso en ejemplos sobre los que se abstiene.

El bootstrap usa la unidad de independencia de cada fila: autor en Open Images v2 y objeto físico en CORe50. Publica el número de grupos general y por clase o condición. Los recuentos de instancias físicas se publican aparte. T1 v2 usa el mínimo del límite inferior de Wilson y del bootstrap por grupo para precisión. [Criterios T1 v2](../../../fabrica/evaluacion/criterios.json)

El plan 0.2.0 selecciona con calibración cruzada, repartiendo grupos que contienen desconocidos entre los cinco pliegues, y mide el desarrollo fresco una vez con el JSON exacto tras congelar. Aplica internamente las cifras v2 como filtro conservador. La evaluación oficial y la promoción siguen en manos de Claude. La regla puede terminar sin candidato. Si varias configuraciones cumplen, ordena por mediana de cobertura correcta, menor ECE y orden declarado. La semilla exportada sigue fijada de antemano. El contrato de cabeza 1 solo admite función afín, umbral global sobre máximo y sigmoide; el exportador rechaza conversiones aproximadas. El ONNX emite las puntuaciones. La política que acompaña al ONNX y la cabeza JSON conservan la misma abstención y calibración. Se contrastan puntuaciones, decisiones y confianza con la implementación TypeScript real.

## Entrada T1 con regeneración local

El registro certificado se prepara bajo `fabrica/entrenamiento/local/`. El integrador vincula el manifiesto combinado, el informe K3 y las atribuciones a una recepción en `coordinacion/solicitudes/claude-*.json` que debe estar en integración. La recepción fija el vocabulario de candidatos. Los ejemplos de ajuste fuera de ese vocabulario quedan sin usar, incluidos los de CORe50. Las filas de evaluación conservan sus etiquetas y las clases conocidas fuera del vocabulario siguen distinguiéndose de los desconocidos explícitos. El primer T1 usa etiquetas humanas.

| Campo de la recepción | Valor |
| --- | --- |
| `formato` | `axiom-codex-registro-f2-v1` |
| `objetivo` | `F2-T1` |
| `version` | Semver del registro certificado |
| `taxonomia`, `particiones_version` | Taxonomía activa y particiones v2 |
| `vocabulario` | IDs de categorías certificados por el integrador |
| `archivo_atribuciones` | Nombre real del archivo referenciado por las filas de Open Images |
| `openimages_entrenamiento_condicionado_verificado` | `true` si la ficha mantiene el uso condicionado y Claude certifica el cumplimiento para este paquete |
| `digests` | SHA-256 indexados por nombre de `manifiesto.jsonl`, `auditoria.json` y el archivo de atribuciones |

`manifiesto.jsonl` combina solo las particiones Open Images certificadas y las filas certificadas de ajuste de CORe50. `auditoria.json` es el informe K3 con huellas para ese manifiesto exacto, recuentos y exclusiones vacías. El informe puede acompañarse de enlaces al dictamen de privacidad y K2 en la recepción. La verificación local vuelve a aplicar el [auditor común](../../evaluacion/auditar_f1.py) sin huellas privadas. Verifica una atribución CC BY 2.0 por ImageID, su grupo canónico y que el nombre del archivo coincide con el de la fila. El comprobador exige soporte de desconocidos explícitos y conserva el prerregistro 0.2.0.

El acuerdo A-F1-6 usa registros certificados y regeneración en el entorno de cada consumidor. Codex vuelve a ejecutar el extractor registrado con lote 1 y un hilo, tras verificar el SHA-256 de los bytes de cada recorte que va a consumir. La cabecera, los vectores, los IDs y `regeneracion.json` quedan en `regenerado/` bajo el directorio del registro. El cargador relaciona todos sus hashes con el registro firmado y comprueba dimensiones, finitud y coincidencia exacta del orden. Los hashes de los vectores se calculan localmente y pueden variar entre CPU. [Decisión A-F1-6](../../../coordinacion/solicitudes/claude-20261204-decisiones-propietario-f1-antigravity.md)

## Panel diagnóstico E1–E6

`diagnosticos.ejecutar` comprueba E1–E6 en fixtures. En F1 el ejecutor real se limita a E1 y E5, aplicando la cabeza C3 exacta con el umbral congelado. Separa el panel diagnóstico CORe50 del paquete de ajuste T1. E2, E3, E4 y E6 solo tienen ejecución real cuando el integrador la autorice en F2.

| Instrumento | Comparación preparada |
| --- | --- |
| E1 | Sesiones 8/9 con instancias de ajuste 1–3 frente a sesión 9 con instancia 5. En F1 usa el umbral histórico de C3; el fixture usa s8 e instancia 4 |
| E2 | Umbral con una instancia frente a puntuaciones s8 de instancias 1–4 retenidas por pliegue. Se excluye la instancia retenida del ajuste del clasificador. El mismo clasificador final se prueba en s9, instancia 5 |
| E3 | Prototipos, 1-NN, k-NN y logística sobre iguales filas y regla de aceptación |
| E4 | Sigmoide, temperatura e isotónica sobre puntuaciones de instancias retenidas y calibración cruzada por grupo. Informa ECE por grupos |
| E5 | Lote 1 contra alternativa en filas emparejadas, coseno completo, error L2 y componente y cambios del modelo congelado |
| E6 | Sonda lineal top-1 dejando fuera un ordinal de instancia completo y contando por grupos físicos. Diagnóstico de separabilidad sobre el panel, sin regla de selección |

Los puntajes de modelos de distintos pliegues de E2 pueden cambiar de escala. El diagnóstico estima la transferencia de esa regla en el panel y requiere corroboración con datos frescos para elegir un candidato. La comparación E1 refleja las sesiones e instancias de su muestra, con cambios de entorno inseparables dentro de cada sesión.

El evaluador ejecutó E1 y E5 con vectores propios de CORe50, excluyó las dos filas K5 y publicó el resultado. E1 estimó un cambio de cobertura correcta de s9 menos s8 de −2,08 puntos en los 24 grupos conocidos emparejados (IC 95 % de −8,33 a +4,69). E5 observó 26 cambios en 1.438 decisiones al pasar de lote 1 a 8, incluidos ocho cambios de abstención. La comparación E5 mide sensibilidad al lote en el entorno del evaluador. La comparación A-F1-6 de la referencia entre entornos se informa por separado. [Resultados E1/E5](../../evaluacion/e1e5-f1.json) · [Comparación A-F1-6](../../evaluacion/comparacion-entornos-t1-36.json)

## Arranque de T1 en F2

Tras la certificación de F1 y la activación registrada de F2-T1 por Claude, sincroniza el carril. El comando usa recortes regenerados localmente por la ruta de datos autorizada. En el directorio de recortes, Open Images conserva el árbol `openimages-v7/<partición>/recortes/<ImageID>_<n>.png` y CORe50 `core50/<id de fotograma>`. La vectorización y el entrenamiento se ejecutan juntos:

```bash
base=fabrica/entrenamiento
bash "$base/laboratorio/ejecutar-f2.sh" \
  "$base/local/registro-t1" coordinacion/solicitudes/claude-20261204-recepcion-t1.json \
  "$base/salida/t1-f2-01" "$base/local/recortes-t1"
```

Si el registro ya contiene sus vectores locales comprobados, omite el cuarto argumento. El comando consume archivos locales y registra su propia regeneración. La descarga de las fuentes y la validación de su licencia y privacidad corresponden a la receta y al alcance aprobado por Claude.

La puerta de fase se ejecuta antes de cargar el paquete. Compara los bytes del plan local con la copia de `origin/axiom3/integracion`. El lanzador limita hilos y horas de CPU y registra configuración, entorno, hashes, particiones y métricas por semilla, además de RSS máxima acumulada y tiempo. Escribe el resultado y, si hay una combinación elegible y representable, la cabeza congelada y el filtro T1 v2 en desarrollo fresco. El contraste Python, ONNX y TypeScript usa filas de calibración prefijadas e incluye las próximas al umbral. El ONNX y la política acompañante quedan identificados por sus hashes junto al JSON. Si el filtro de desarrollo falla, se conserva el resultado. Para una eventual revisión independiente, Claude recibe informe, hashes, ficha de procedencia, exportaciones y medición G7 de los archivos exactos en Chromium WASM de un hilo. El carril de evaluación ejecuta los protocolos reservados y decide la promoción. La ruta ejecuta T1. T2 conserva recetas de adaptación de CPU probadas en fixtures, sujetas al visto bueno de su propio objetivo antes de ejecutar datos reales. [T2, R8, T3 y evolución](arquitectura.md)

Para documentar G7 sobre el mismo candidato, mide con el banco del carril antes del relevo a Claude. La ficha y el informe registran cuál de las dos variantes se propone para despliegue. Los límites publicados son 40 MB de descarga adicional y p90 relativo ≤ 1,25 en la misma sesión de Chromium Linux.

```bash
base=fabrica/entrenamiento
candidato="$base/salida/t1-f2-01"
node "$base/latencia/medir.mjs" --chromium /usr/bin/chromium \
  --cabeza "$candidato/cabeza.onnx" --politica "$candidato/politica.json" \
  --cabeza-json "$candidato/cabeza.json" > "$candidato/latencia.json"
```

## Ensayo C-T1P de extremo a extremo

```bash
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
fabrica/entrenamiento/local/venv/bin/python fabrica/entrenamiento/laboratorio/ensayo_t1.py
```

El ensayo genera dos registros `fila-f1` con vocabularios de 3 y 5 clases, PNG sintéticos y un extractor simulado. Recorre 13 configuraciones, cinco semillas, cinco pliegues y 10.000 remuestreos. Comprueba los negativos fuera del vocabulario, la reponderación, la cabeza contractual y la paridad de exportación. Escribe `salida/ensayo-t1-fixture.json`. [Resultados T1b](resultados-t1b-fixtures.md)

### Regeneración del registro F2-T1 1.0.0

Desde la raíz, con la recepción integrada y F2-T1 activa:

```bash
base=fabrica/entrenamiento
recepcion=coordinacion/solicitudes/claude-20261204-recepcion-t1.json
mkdir -p "$base/local/registro-t1"
cp -n fabrica/evaluacion/registro-t1/*.json* "$base/local/registro-t1/"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$base/local/venv/bin/python" -u "$base/laboratorio/reconstruir_recortes.py" \
  --registro "$base/local/registro-t1" --recepcion "$recepcion" --salida "$base/local/recortes-t1"
bash "$base/laboratorio/ejecutar-f2.sh" "$base/local/registro-t1" "$recepcion" \
  "$base/salida/t1-f2-registro-1.0.0" "$base/local/recortes-t1"
```

El regenerador vuelve a ejecutar las comprobaciones del registro certificado antes de abrir la red. CORe50 reutiliza los fotogramas locales que coinciden con el SHA-256 aprobado; recupera el resto por rangos. Open Images obtiene cada original en memoria, verifica SHA-256 y dHash y vuelve a comprobar el SHA-256 del PNG. Usa la receta de recorte del evaluador con Pillow 11.2.1, sin guardar originales ni seguir redirecciones. En una reanudación reutiliza únicamente PNG cuyo hash sigue siendo exacto y registra el consumo acumulado en `recortes-t1/descarga.json`.

Si se interrumpe la descarga, el comando siguiente extrae los CLS de los recortes certificados ya disponibles. Guarda una caché local en el registro y deja pendiente el entrenamiento. Al completar la descarga, el script habitual puede reutilizar esos CLS si coinciden la CPU, las versiones, el extractor, el código de preprocesado y las huellas del registro y de la caché. El ensamblado final exige los 14.434 recortes y vuelve a comprobar cada SHA-256.

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  "$base/local/venv/bin/python" "$base/laboratorio/ejecutar.py" \
  --paquete "$base/local/registro-t1" --recepcion "$recepcion" \
  --recortes "$base/local/recortes-t1" --preparar-cls-disponibles
```

### T1b 0.4.0

El ajuste lineal añade a la pérdida ridge una penalización cuadrática por las puntuaciones positivas de los negativos fuera del vocabulario. La suma de los excesos cuadrados de todas las salidas acota el exceso cuadrático de la máxima. El ajuste sigue siendo afín y conserva las mismas clases. Solo lineal usa negativos para modificar los pesos. Todas las configuraciones los ven como errores de top-1 en calibración y en la elección del umbral. Wilson ≥ 0,95 sigue aplicándose a los recuentos en cada pliegue de ajuste.

Las predicciones cruzadas y el desarrollo fresco usan la mezcla agregada 35/49/16. El bootstrap conserva los grupos y aplica pesos a sus conteos. Para el filtro, Wilson ponderado usa el tamaño efectivo de las emisiones, una aproximación que se complementa con el bootstrap agrupado. Se publican los tamaños observados y los efectivos. El AUROC sigue midiendo vocabulario frente a desconocidos explícitos. El rechazo fuera del vocabulario se informa por separado. Ambos roles requieren soporte en los tres estratos al medir.

La ejecución real de 0.4.0 exige la recepción T1b 1.1.0 y su certificación, la autorización en la cola y el plan íntegro, todos coincidentes con integración. Este registro reúne 19.758 filas; el de T1 1.0.0 queda fuera de esta corrida. Los recortes previos se reutilizan solo tras verificar su SHA-256 contra el manifiesto nuevo. Para Open Images se comprueban original, dHash y PNG. El dHash se puede reproducir desde la decodificación nativa o desde el RGB empleado por la receta T1b.

```bash
base=fabrica/entrenamiento
recepcion=coordinacion/solicitudes/claude-20261205-recepcion-t1b.json
registro="$base/local/registro-t1b"
recortes="$base/local/recortes-t1b"
resultado="$base/salida/t1b-f2-0.4.0"
mkdir -p "$registro"
cp -n fabrica/evaluacion/registro-t1b/{manifiesto.jsonl,auditoria.json,atribuciones-t1b.jsonl} "$registro/"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$base/local/venv/bin/python" -u "$base/laboratorio/reconstruir_recortes.py" \
  --registro "$registro" --recepcion "$recepcion" --salida "$recortes"
bash "$base/laboratorio/ejecutar-f2.sh" "$registro" "$recepcion" "$resultado" "$recortes"
```

Para reanudar, conserva `descarga.json` y los PNG en el mismo directorio. La reconstrucción revalida el SHA-256 de los recortes presentes. Si `registro-t1b/regenerado/` ya se completó, omite el cuarto argumento de `ejecutar-f2.sh` para reutilizar los vectores. La salida de entrenamiento debe ser un directorio nuevo. Si el filtro deja un candidato, mide sus artefactos exactos con Chromium WASM a un hilo:

```bash
node "$base/latencia/medir.mjs" --chromium "$(command -v chromium)" \
  --cabeza "$resultado/cabeza.onnx" --politica "$resultado/politica.json" \
  --cabeza-json "$resultado/cabeza.json" > "$resultado/g7.json"
```

El flujo se detiene si falta algún recorte certificado. Si el filtro no deja candidato, se conserva `resultado.json` con las 13 configuraciones y las cinco semillas.

## T2 · Ensayo residual 384 → 384

`ensayo_t2.py` entrena cinco proyecciones densas con pares multivista generados localmente. Comprueba ONNX con una multiplicación residual, el aislamiento de espacios y el rollback. [Borrador de prerregistro y esquema de migración](plan-t2-escalon1-borrador.md) · [Mediciones](resultados-t2-escalon1-fixtures.md)
