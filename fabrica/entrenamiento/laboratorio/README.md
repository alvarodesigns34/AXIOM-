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

## Entrada T1 con particiones v2

La raíz debe estar bajo `fabrica/entrenamiento/local/`. Se consume el transporte ya autorizado. Las comprobaciones de entrada usan el [esquema de fila](../../../coordinacion/contratos/fila-f1.schema.json) y el [auditor K3](../../evaluacion/auditar_f1.py) sin sus huellas privadas. El auditor común recalcula la cubeta de autor, aplica la lista pública de exclusión por autor y comprueba licencias, privacidad, topes y solapes. CORe50 aporta solamente el submanifiesto de 720 filas de ajuste en s1, s2, s4, s5 y s6. El piloto de maestros queda fuera del paquete. Los ejemplos de maestro del ajuste requieren elegibilidad F1-D4 para su clase en el informe K3.

| Archivo | Contenido que verifica la receta |
| --- | --- |
| `manifiesto.jsonl` | `fila-f1/1` y `particiones_version: "2.0"`. En Open Images, `autor:<sha256>` es el grupo y `oi:<ImageID>` la instancia física. En CORe50 se usa `core50:o<N>`. |
| `vectores.json`, `vectores.npy`, `vectores.jsonl` | Cabecera del contrato, SHA-256, 384 componentes float32 LE contiguos, CLS crudo en lote 1 del extractor exacto, sin aumento. Se verifican valores finitos y no nulos en bloques. Los IDs deben coincidir en el mismo orden del manifiesto. |
| `auditoria.json` | Informe oficial K3 con huellas, estado conforme, cero exclusiones exactas y dHash, recuentos y hash del manifiesto exactos. La conformidad global del integrador cubre también la paridad vectorial y los requisitos de fase. |
| `atribuciones.jsonl` | Obligatorio si hay Open Images. Antigravity conserva las atribuciones por ImageID fuera de Git y el integrador verifica que cubren las filas. El selector comprueba el SHA-256 del archivo y las referencias de las filas. |
| `entrega.json` | `formato: "axiom-codex-paquete-f2-v2"`, `version` semver, `carril: "antigravity"`, `conjuntos`, `taxonomia`, `particiones_version`, `lote: 1`, `extractor_sha256`, `manifiesto_sha256`, `cabecera_sha256`, `auditoria_sha256`, `atribuciones_sha256` si procede y `recepcion`. |

`recepcion` apunta al JSON de conformidad en `coordinacion/solicitudes/claude-*.json` ya integrado y fusionado. El JSON contiene `objetivo: "F2-T1"` y `digests: {"entrega_sha256": "<SHA-256 de entrega.json>"}`. Puede enlazar en otro campo el veredicto K3 ya publicado. Así se vincula el veredicto independiente a los bytes del transporte sin publicar atribuciones, manifiestos privados ni vectores en el carril Codex.

La ficha actual de Open Images marca entrenamiento como condicionado. Claude debe registrar cómo habilitar el uso concreto bajo la comprobación común `axiom3.exigir_uso`. El auditor actual solo acepta clases de la taxonomía. Para T1 hacen falta también desconocidos no personales explícitos, anotados independientemente en calibración y desarrollo con autores disjuntos y controles completos. La propuesta requiere actualización integrada de K3 y acuerdo sobre el procedimiento antes de leer vectores. La receta exige al menos cinco grupos con desconocidos en calibración y dos en desarrollo para poder operar. Estos mínimos solo permiten ejecutar el cálculo y no acreditan calidad ni sustituyen los criterios del integrador.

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

Para reanudar E1 y E5 en F1, Claude debe aprobar el componente CORe50 de F1-D2 y su referencia en lote 1 de F1-D3, incluidas las exclusiones aplicables y el transporte local. En `local/panel-f1-d2/` se esperan `entrega.json` (D2), `entrega-f1-d3.json`, el `manifiesto.jsonl` diagnóstico histórico que conserva el ordinal de instancia, y los tríos de vectores bajo `lote1/` y `lote8/`. La recepción tiene `objetivo: "F1-E1-E5"` y en `digests` contiene `entrega_sha256` y `entrega_d3_sha256`. El ejecutor verifica que D3 identifica el mismo manifiesto y lote 1 que D2. E1 marca explícitamente las vistas que ya entraron en C3; la instancia 5 completa es referencia histórica. E5 mide el cambio de decisiones contra lote 1, con desglose de las vistas nuevas, sin reajustar la cabeza.

```bash
base=fabrica/entrenamiento
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  "$base/local/venv/bin/python" "$base/laboratorio/diagnosticos_f1.py" \
  --carpeta "$base/local/panel-f1-d2" \
  --recepcion coordinacion/solicitudes/claude-20261204-e1-e5.json \
  --cabeza-c3 "$base/salida/t1-core50-f0/cabeza.json" \
  --manifiesto-c3 "$base/local/core50-f0/manifiesto.jsonl" \
  --salida "$base/salida/diagnosticos-e1-e5-f1.json"
```

[Informe de coste y estado de los diagnósticos](resultados-f1.md)

## Arranque de T1 en F2

Tras autorización registrada de F2, sincronización con integración, aceptación del paquete y aprobación del prerregistro, la ejecución completa arranca con una instrucción:

```bash
bash fabrica/entrenamiento/laboratorio/ejecutar-f2.sh fabrica/entrenamiento/local/paquete-f2 fabrica/entrenamiento/salida/t1-f2-01
```

La puerta de fase se ejecuta antes de cargar el paquete. Compara los bytes del plan local con la copia de `origin/axiom3/integracion`. El lanzador limita hilos y horas de CPU y registra configuración, entorno, hashes, particiones y métricas por semilla, además de RSS máxima acumulada y tiempo. Escribe el resultado y, si hay una combinación elegible y representable, la cabeza congelada y el filtro T1 v2 en desarrollo fresco. El contraste Python, ONNX y TypeScript usa filas de calibración prefijadas e incluye las próximas al umbral. El ONNX y la política acompañante quedan identificados por sus hashes junto al JSON. Si el filtro de desarrollo falla, se conserva el resultado. Para una eventual revisión independiente, Claude recibe informe, hashes, ficha de procedencia, exportaciones y medición G7 de los archivos exactos en Chromium WASM de un hilo. El carril de evaluación ejecuta los protocolos reservados y decide la promoción. La ruta ejecuta T1. T2 conserva recetas de adaptación de CPU probadas en fixtures, sujetas al visto bueno de su propio objetivo antes de ejecutar datos reales. [T2, R8, T3 y evolución](arquitectura.md)

Para documentar G7 sobre el mismo candidato, mide con el banco del carril antes del relevo a Claude. La ficha y el informe registran cuál de las dos variantes se propone para despliegue. Los límites publicados son 40 MB de descarga adicional y p90 relativo ≤ 1,25 en la misma sesión de Chromium Linux.

```bash
base=fabrica/entrenamiento
candidato="$base/salida/t1-f2-01"
node "$base/latencia/medir.mjs" --chromium /usr/bin/chromium \
  --cabeza "$candidato/cabeza.onnx" --politica "$candidato/politica.json" \
  --cabeza-json "$candidato/cabeza.json" > "$candidato/latencia.json"
```
