# Laboratorio AXIOM 3.0

El procedimiento conserva C3 como experimento negativo reproducido. Usa fixtures de objetos abstractos mientras solo esté autorizada F0. Los diagnósticos E1–E6 y la selección de T1 tienen entradas y finalidades separadas. [C3 y su reproducción](../../../coordinacion/solicitudes/claude-20261203-c3-reproducido.md) · [Plan del integrador](../../../docs/axiom3/plan-f1-f2.md)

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

Se normaliza L2 en el espacio de producción. Cada categoría tiene el peso fijado en el plan y cada grupo físico aporta el mismo peso inicial dentro de su categoría. Para k-NN el peso influye en el voto; 1-NN conserva la semántica estricta de un vecino. La ejecución ordena por ID, usa una semilla declarada por repetición y puntúa por bloques de 128 consultas. Los vecinos escalan en tiempo como búsqueda exacta sobre el ajuste. Los pesos y memorias experimentales viven en `salida/`. Evita varias ejecuciones simultáneas bajo un mismo presupuesto.

La política distingue tres decisiones:

1. **Predicción top-1.** Sale del clasificador.
2. **Puntuación para emitir o abstenerse.** Máximo, margen top-1/top-2, similitud coseno al centro de clase más cercano o 1 menos entropía softmax normalizada. Un score alto no garantiza pertenencia. Los empates entran juntos al elegir el umbral.
3. **Confianza de corrección.** Sigmoide de la puntuación, temperatura de logits que minimiza la pérdida binaria de corrección del máximo, o regresión isotónica ponderada por grupos. La temperatura conserva el argmax. La calibración de confianza y la aceptación se auditan por separado.

El umbral global se ajusta con la regla de precisión de referencia, soporte mínimo de 100 aceptadas y límite inferior de Wilson. La variante por categoría exige además al menos 10 grupos y un límite de precisión por bootstrap agrupado. Cada categoría sin soporte se abstiene. La validación cruzada separa grupos enteros. Las políticas se ajustan en los grupos de ajuste del pliegue y se puntúan solo en los retenidos. La tasa de emisión se calcula sobre todas las filas; la cobertura correcta equivale a correctas emitidas sobre el vocabulario; la precisión usa todas las emitidas. El informe también distingue abstención, rechazo de desconocidos, conocido fuera del vocabulario, AUROC, ECE top-1, ECE ponderado por grupo, exactitud equilibrada y peor clase. Los intervalos reagrupan por imagen u objeto físico con remuestreo acotado en memoria. [Criterios T1 v2](../../../fabrica/evaluacion/criterios.json)

El borrador de prerregistro selecciona solo con calibración cruzada y deja desarrollo fresco para una medición tras congelar. Aplica internamente las cifras v2 como filtro conservador. La evaluación oficial y la promoción siguen en manos de Claude. La regla puede terminar sin candidato. Si varias configuraciones cumplen, ordena por mediana de cobertura correcta, menor ECE y orden declarado. La semilla exportada sigue fijada de antemano. El contrato de cabeza 1 solo admite función afín, umbral global sobre máximo y sigmoide; el exportador rechaza conversiones aproximadas. El ONNX emite las puntuaciones. La política que acompaña al ONNX y la cabeza JSON conservan la misma abstención y calibración. Se contrastan puntuaciones, decisiones y confianza con la implementación TypeScript real.

## Contrato de entrada propuesto para Antigravity

La raíz debe estar bajo `fabrica/entrenamiento/local/`. No se abre ninguna imagen ni se usa red al entrenar. El paquete derivado hereda la licencia de las fuentes.

- `entrega.json` declara `formato: "axiom-codex-paquete-f2-v1"`, `version` semver, `carril: "antigravity"`, `conjuntos`, `taxonomia`, `lote: 1`, `extractor_sha256`, `manifiesto_sha256`, `cabecera_sha256`, `auditoria_sha256`, `privacidad_revisada: true` y `deduplicado_frente_a_sellados: true`.
- `auditoria.json` identifica el manifiesto y la cabecera por los mismos SHA-256, con `por: "claude"` y `conforme: true`. La inspección independiente de licencias, privacidad y casi duplicados sigue siendo responsabilidad de la entrega.
- `manifiesto.jsonl` tiene una fila por vector con `id`, `sha256` de la imagen, `imagen`, `grupo` físico, `particion`, `clase`, `conjunto`, `origen`, `licencia` y `privacidad: {"apta": true, "solape_persona": 0.0, "interseccion_sensible": false}`. Para Open Images el ImageID canónico es el grupo, se aplica CC BY 2.0 imagen a imagen y se conserva la atribución en el expediente del carril de datos. Para CORe50 se exige además `sesion` y `objeto`, con `o<N>` como grupo. Los desconocidos deben estar identificados como objetos no personales admitidos por la auditoría.
- `vectores.json`, `vectores.npy` y `vectores.jsonl` cumplen el contrato vigente. CLS crudo `dinov2s-q8-cls-v1`, 384 dimensiones, float32 LE contiguo, sin aumento ni normalización L2 de entrada. La lectura normaliza dentro del método. La carga comprueba SHA-256, tamaños y esquema y valida finitud por bloques con memmap de solo lectura. Exige coincidencia biyectiva de los IDs.
- En Open Images, `train` se usa para ajuste. `validation` se separa por `int(sha256(ImageID), 16) % 100` entre 0–49 (calibración), 50–74 (desarrollo) y 75–99 (piloto, rechazado por T1). CORe50 solamente aporta ajuste de s1, s2, s4, s5 y s6 en el selector. S8 y s9 quedan en el panel diagnóstico. Se impiden cruces de imagen, grupo o huella y se llama al filtro común de exclusiones.
- El registro actual de Open Images marca entrenamiento como condicionado. El comando usa la comprobación común de uso y espera que el integrador registre una autorización operable al recibir el paquete aprobado. Esta propuesta de interfaz queda sujeta al acuerdo de los carriles.

## Panel diagnóstico E1–E6

`diagnosticos.ejecutar` recibe dos matrices emparejadas (lote alternativo e individual), clase o desconocido, grupo físico, ordinal de instancia y sesión por fila. En el fixture el grupo físico se repite en varias sesiones. La prueba real seguirá el panel F1-D2 y exige conformidad del integrador antes de su carga. Usa la salida solo como diagnóstico.

| Instrumento | Comparación preparada |
| --- | --- |
| E1 | Sesiones 8/9 con instancias de ajuste 1–3 frente a sesión 9 con instancia 5. Umbral único congelado en s8 e instancia 4 |
| E2 | Umbral con una instancia frente a puntuaciones s8 de instancias 1–4 retenidas por pliegue. Se excluye la instancia retenida del ajuste del clasificador. El mismo clasificador final se prueba en s9, instancia 5 |
| E3 | Prototipos, 1-NN, k-NN y logística sobre iguales filas y regla de aceptación |
| E4 | Sigmoide, temperatura e isotónica sobre puntuaciones de instancias retenidas y calibración cruzada por grupo. Informa ECE por grupos |
| E5 | Lote 1 contra alternativa en filas emparejadas, coseno completo, error L2 y componente y cambios del modelo congelado |
| E6 | Sonda lineal top-1 dejando fuera un ordinal de instancia completo y contando por grupos físicos. Diagnóstico de separabilidad sobre el panel, sin regla de selección |

Los puntajes de modelos de distintos pliegues de E2 pueden cambiar de escala. El diagnóstico estima la transferencia de esa regla en el panel y requiere corroboración con datos frescos para elegir un candidato. La comparación E1 refleja las sesiones e instancias de su muestra, con cambios de entorno inseparables dentro de cada sesión.

## Arranque de T1 en F2

Tras autorización registrada de F2, sincronización con integración, aceptación del paquete y aprobación del prerregistro, la ejecución completa arranca con una instrucción:

```bash
bash fabrica/entrenamiento/laboratorio/ejecutar-f2.sh fabrica/entrenamiento/local/paquete-f2 fabrica/entrenamiento/salida/t1-f2-01
```

La puerta de fase se ejecuta antes de cargar el paquete. Compara los bytes del plan local con la copia de `origin/axiom3/integracion`. El lanzador limita hilos y horas de CPU y registra configuración, entorno, hashes, particiones y métricas por semilla, además de RSS máxima acumulada y tiempo. Escribe el resultado y, si hay una combinación elegible y representable, una cabeza que aún requiere evaluación independiente, medición de coste y ficha del integrador. La ruta ejecuta T1. T2 conserva recetas de adaptación de CPU probadas en fixtures, sujetas al visto bueno de su propio objetivo antes de ejecutar datos reales. [T2, R8, T3 y evolución](arquitectura.md)
