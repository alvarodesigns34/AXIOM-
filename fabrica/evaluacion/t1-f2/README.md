# F2-T1: corridas de entrenamiento

Ejecutadas por Claude por decisión del propietario
([claude-20261205-decision-t1-claude.md](../../../coordinacion/solicitudes/claude-20261205-decision-t1-claude.md)).
Solo se usan datos de desarrollo del registro T1. **Ningún conjunto sellado** se ha abierto para estas corridas.

## Corrida 01 · plan 0.2.0 · resultado negativo (2026-12-05, 02:05 UTC)

- **Datos.** 14 434 recortes regenerados de las fuentes oficiales y verificados por SHA-256: 718 de CORe50 y 13 716 de
  Open Images. Hubo seis descargas corruptas; el regenerador se detuvo y, al reintentar, cada una coincidió con su
  huella.
- **Vectores.** 14 434 CLS con lote 1 y un hilo, extractor `c179f8f7…`.
- **Resultado.** [`corrida-01/resultado.json`](corrida-01/resultado.json) (`122b8004…`): **ninguna configuración
  elegible** (`elegido: null`). Según la regla congelada, las cinco semillas deben pasar el filtro interno.

| Configuración | Exportable | Cobertura correcta (mediana) | Semillas que pasan |
| --- | --- | ---: | ---: |
| lineal | sí | 0,459 | 3 de 5 (61 y 89: precisión 0,947 y 0,948 < 0,95) |
| logística-margen | no | 0,370 | 0 de 5 (precisión 0,947–0,950) |
| logística | sí | 0,133 | — |
| el resto | — | ≤ 0,10 | — |

**Causa.** `calibracion.umbral` elige el umbral de máxima emisión cuya precisión puntual en calibración llega
justo a 0,95. En pliegues retenidos esa precisión oscila alrededor de 0,95, así que cada semilla pasa o falla casi al
azar. Es un defecto de diseño de la regla de abstención, no un fallo del vocabulario ni de los datos.

## Corrida 02 · plan 0.3.0 · aprobada por el propietario (2026-12-05, ~02:45 UTC), registrada antes de ejecutarla

Cambiar la regla congelada después de ver los resultados de desarrollo exige la decisión del propietario, así que
la corrida 02 **no se ha ejecutado**. La propuesta es un solo cambio:

- **Umbral conservador (plan 0.3.0).** El umbral de abstención exigiría que el límite inferior de Wilson de la
  precisión en calibración sea ≥ 0,95, en lugar de la precisión puntual ≥ 0,95. Es una regla estándar sin parámetros
  libres. En la abstención por categoría, el límite por bootstrap pasaría también a compararse con 0,95.
- **Sin cambios.** Criterios de aceptación T1 v2, filtro interno, semillas, configuraciones, regla de elección y la
  evaluación sellada única. Los conjuntos sellados siguen sin abrirse, así que seguirían siendo un juez imparcial.
- **Coste.** Unos 15 minutos de CPU: los vectores ya están calculados y verificados.
- **Riesgo.** Es una segunda vuelta sobre los mismos datos de desarrollo. Si también da negativo, no se propone una
  tercera sin datos nuevos.

### Resultado de la corrida 02 (2026-12-05, 02:55 UTC): hay candidato

- **Elegido:** `lineal`, semilla 17. Pasa las cinco semillas, con precisión interna 0,964–0,966 y cobertura correcta
  mediana 0,402.
- **Desarrollo fresco** (1733 recortes y 966 grupos, medido una sola vez con el JSON exportado):

  | Medida | Valor | Requisito |
  | --- | ---: | ---: |
  | Precisión | 0,965 | ≥ 0,95 |
  | Límite inferior conservador de la precisión | 0,949 | ≥ 0,90 |
  | Cobertura correcta | 0,458 (IC 0,433–0,483) | límite inferior > 0,30 |
  | AUROC | 0,936 | ≥ 0,85 |
  | ECE | 0,039 | ≤ 0,05 |
  | Rechazo de desconocidos | 0,963 | — |

  Pasa el filtro interno.
- **Defectos que la media oculta.** La cabeza casi nunca nombra silla (0/56), mesa (0/44), plato (1/58), cuenco,
  jarrón ni libro: se abstiene en ellos. Una abstención no es un error, pero esas clases aportan poco hoy.
- **Artefactos** en [`corrida-02/`](corrida-02/): `cabeza.json` `be367f00…`, `cabeza.onnx` `532f8650…` (paridad ONNX
  3·10⁻⁷) y `politica.json` `87be2fed…`. Ficha: `coordinacion/registro/modelos/claude-t1-f2-afine-0.3.0.json`.
- **Latencia G7** (Chromium 158, WASM con un hilo, misma sesión): extractor solo p90 293 ms; con la cabeza JSON p90
  298 ms (×1,02). La cabeza ocupa 67 kB.
- **Herramientas.** G1 y el validador solo admitían conjuntos con entrenamiento «permitido». Open Images es
  «condicionado», con condiciones certificadas en F1 y en la recepción, que es lo que ya exigía `paquetes.py`. Ahora
  aceptan «condicionado» solo si la ficha remite a una recepción integrada con
  `openimages_entrenamiento_condicionado_verificado: true`. El cambio es aditivo en el contrato de modelo y se
  registra **antes** de la evaluación sellada.

## Evaluación sellada única de t1-f2-afine@0.3.0 (S2, 2026-12-05, ~03:15 UTC): rechazado

Es la primera consulta sellada de F2 (1 de 10). Está registrada en `fabrica/evaluacion/consultas.jsonl` y en
`accesos-sellados.jsonl`. Solo se publican agregados.

| Criterio T1 (S2) | Valor | Requisito | ¿Cumple? |
| --- | ---: | ---: | --- |
| Cobertura con precisión | 0,465 (IC 0,437–0,493) | límite inferior > 0,30 | sí |
| Precisión | **0,798** (límite inferior 0,767; 704 mostrados) | ≥ 0,95 y límite inferior ≥ 0,90 | **no** |
| AUROC conocido/desconocido | 0,922 | ≥ 0,85 | sí |
| ECE | **0,283** | ≤ 0,05 | **no** |

Decisión: `coordinacion/registro/decisiones/claude-t1-f2-afine-0.3.0-rechazo.json` (**rechazar**). La ficha queda en
estado `rechazado` y **no se publica en la app**.

### Por qué falla

La explicación sale solo de los recuentos agregados publicados:

- **S2 se parece poco al desarrollo.** Tiene 3503 recortes: 1209 de las 32 clases del vocabulario, **1730 de otras
  clases conocidas de la taxonomía** y 564 desconocidos. En desarrollo fresco, los objetos de clases fuera del
  vocabulario eran 117 de 1733 (7 %) y la cabeza no nombró ninguno.
- **Origen de los errores.** De los 142 errores entre los 704 mostrados, 89 (63 %) nombran un objeto de una clase
  fuera del vocabulario, 15 son desconocidos y 38 confunden dos clases del vocabulario. Sobre los objetos del
  vocabulario, la precisión es 562/600 = 0,937.
- **Causa estructural.** La cabeza se entrenó sin negativos de las otras ~90 clases de la taxonomía. Solo tenía 137
  desconocidos explícitos y se calibró con ellos. Ante un objeto «parecido pero distinto», como una cosa que no es
  taza pero se le parece, responde con demasiada confianza: de ahí el ECE de 0,28.

### Consecuencia

No se hace una corrida 03 con los mismos datos. La siguiente versión (T1b) necesita **datos nuevos**: negativos de
clases fuera del vocabulario, con la misma receta, licencia y filtro de privacidad. Además, el desarrollo debe
reproducir la mezcla de S2 (vocabulario, fuera de vocabulario y desconocidos), para que el filtro interno detecte
este fallo antes de gastar una consulta sellada.

## Corrida T1b-01 · plan 0.4.0 de codex · resultado negativo (2026-12-05, 09:49 UTC)

- **Quién y con qué.** La ejecutó Claude por decisión del propietario: el proxy de codex devolvía HTTP 503. Usó el
  código y el prerregistro de codex sin cambios, con el registro certificado T1b (19 758 filas).
- **Resultado.** [`t1b-01/resultado.json`](t1b-01/resultado.json) (`232b87ae…`): **ninguna configuración elegible.**
  No se gasta ninguna consulta sellada.

| Configuración | Precisión (mezcla S2) | ECE | Cobertura | Semillas que pasan |
| --- | ---: | ---: | ---: | ---: |
| lineal | 0,948–0,959 | **0,080** (> 0,05) | 0,338 | 0 de 5 |
| logística-margen | 0,916–0,947 | 0,17 | 0,150 | 0 de 5 |
| el resto | — | ≥ 0,11 | ≤ 0,02 | 0 de 5 |

**Lectura.**

- **Los negativos funcionan.** Con la mezcla de S2, la precisión de «lineal» sube a 0,95–0,96. En la corrida 02,
  medida en S2, era 0,80. Tres semillas superan 0,95.
- **Lo que falla ahora es la calibración.** El ECE se queda en 0,08 en las cinco semillas: la confianza no se ajusta
  a la mezcla reponderada.
- **Siguiente paso.** Según `plan-t1b.md` §4, no se hace otra vuelta de ajuste sin una decisión del propietario.

## Corrida T1b-02 · plan 0.5.0 · prerregistro (aprobada por el propietario, antes de ejecutarla)

**Único cambio.** El calibrador y el umbral de abstención se ajustan con los pesos de la mezcla 35/49/16: precisión y
Wilson ponderados, con tamaño efectivo, igual que el filtro interno. Corrige la incoherencia de T1b-01, que ajustaba
sin ponderar y medía ponderando.

**Sin cambios:** criterios, semillas, configuraciones, negativos, regla de elección y la consulta sellada única.

**Si no hay candidato,** se publica como negativo y la decisión vuelve al propietario.

### Resultado de T1b-02 (2026-12-05): negativo

[`t1b-02/resultado.json`](t1b-02/resultado.json) (`0dabc067…`): **ninguna configuración elegible.** No se gasta
ninguna consulta sellada.

| Configuración | Precisión | ECE | Cobertura (límite inferior del IC) | Semillas que pasan |
| --- | ---: | ---: | ---: | ---: |
| lineal | 0,942–0,968 | **0,034–0,035** ✓ | 0,19 (**0,17 < 0,30**) | 0 de 5 |
| logística-margen | 0,961–0,978 | 0,04 ✓ | 0,10 (0,09) | 0 de 5 |
| logística (y sus calibradores) | 0,91–0,96 | 0,02–0,05 | 0,02 | 0 de 5 |

**Lectura.**

- **Arreglar la calibración resuelve el ECE.** Baja de 0,08 a 0,035.
- **Pero hace aflorar el límite real.** Para acertar el 95 % con la mezcla de S2, la cabeza solo puede responder
  en ~19 % de los objetos, y se exige que el límite inferior pase de 0,30.
- Con este extractor (DINOv2-S q8, el CLS) y una cabeza sobre él, precisión ≥ 0,95 y cobertura ≥ 0,30 no son
  compatibles en esta mezcla.
- **Siguiente paso.** No se hacen más vueltas sobre T1. Lo siguiente es cambiar de enfoque (`plan-t1b.md` §4): un
  extractor mejor o adaptado (T2) o un vocabulario mayor. Decide el propietario.

## Diagnóstico «CLS + media de parches» (solo desarrollo; reglas fijadas antes de ejecutarlo)

- **Qué se compara.** La configuración «lineal» del plan 0.5.0 sobre tres representaciones del mismo extractor:
  `cls` (control), `media` (media de los parches) y `cls+media` (concatenación de ambas, cada una normalizada L2).
- **Datos.** El registro T1b con el filtro interno de 5 semillas. Sin desarrollo fresco y sin consulta sellada.
  Programa: `fabrica/evaluacion/diag_t1_parches.py`.
- **Regla de lectura.** Hay **mejora clara** si `cls+media` o `media` pasa el filtro interno en **≥ 3 de 5 semillas**
  (precisión ≥ 0,95, límite inferior conservador ≥ 0,90, límite inferior de cobertura > 0,30, AUROC ≥ 0,85 y
  ECE ≤ 0,05) y el control `cls` reproduce T1b-02 (0 de 5).
- **Si hay mejora clara:** se prerregistra un plan completo con esa representación, con cambio de espacio y
  migración, antes de entrenar el candidato.
- **Si no:** se publica y la conclusión es que el límite está en el extractor pequeño.

### Resultado del diagnóstico (2026-12-05): **mejora clara**

[`diag-parches/resultado.json`](diag-parches/resultado.json). El control reproduce T1b-02: coseno 1,0 con los
vectores del registro y 0 de 5 semillas.

| Representación | Semillas que pasan | Precisión | Límite inferior de cobertura | ECE |
| --- | ---: | ---: | ---: | ---: |
| `cls` (control) | 0 de 5 | 0,942–0,968 | 0,17–0,19 | 0,035 |
| **`media`** | **5 de 5** | 0,957–0,963 | **0,46–0,48** | 0,020–0,024 |
| `cls+media` | 5 de 5 | 0,956–0,963 | 0,40–0,42 | 0,025–0,028 |

- **Regla cumplida.** Se pasa al prerregistro completo con la representación `media`, que tiene la mayor cobertura;
  es una elección sobre la calibración, no sobre lo sellado.
- **Coste.** Extraer las 19 758 fotos llevó 379 s de reloj con 4 procesos.
- **En la app,** la media sale de la misma pasada del extractor, así que la memoria del usuario (CLS) no cambia.

## Corrida T1c · plan 0.6.0 · prerregistro (antes de entrenar)

- **Único cambio:** la cabeza lee la **media de parches** (espacio `dinov2s-q8-media-v1`, ficha
  `coordinacion/registro/modelos/base-dinov2s-q8-media.json`) en lugar del CLS.
- **Igual que T1b-02:** criterios, semillas, las 13 configuraciones, negativos, mezcla, calibración ponderada,
  regla de elección y desarrollo fresco.
- **Después:** revisión por un subagente y **una** consulta sellada en S2 (la 2.ª de 10 en F2), con S2 vectorizado en
  el mismo espacio.
- **Código.** La representación se elige en `paquetes.usar_representacion` a partir del plan. `reproducir_f1.Extractor`
  acepta la ficha. Regeneración, exportación y carga leen el espacio activo. CLS por defecto: no cambia nada de lo
  anterior.

### Resultado de T1c-01 (2026-12-05): negativo en desarrollo fresco; no se consulta S2

[`t1c-01/resultado.json`](t1c-01/resultado.json) (`34658a8b…`).

- **Calibración cruzada.** `lineal` pasa las cinco semillas y es la elegida (semilla 17):
  - precisión de 0,957 a 0,963;
  - límite inferior conservador de 0,936 a 0,943;
  - límite inferior de cobertura de 0,46 a 0,48;
  - ECE de 0,020 a 0,024.

  Las otras 12 configuraciones no pasan ninguna semilla.
- **Desarrollo fresco.** Son 2503 recortes y 1206 grupos, medidos una sola vez con el JSON exportado. **No pasa el filtro**:

  | Medida | Valor | Requisito |
  | --- | ---: | ---: |
  | Precisión (mezcla 35/49/16) | **0,939** | ≥ 0,95 ✗ |
  | Límite inferior conservador | **0,893** | ≥ 0,90 ✗ |
  | Cobertura correcta | 0,504 (IC 0,478–0,532) | límite inferior > 0,30 ✓ |
  | AUROC | 0,941 | ≥ 0,85 ✓ |
  | ECE | 0,033 | ≤ 0,05 ✓ |
  | Rechazo fuera del vocabulario | 1,000 (0 de 887 nombrados) | — |
  | Rechazo de desconocidos | 0,963 (2 de 54 nombrados) | — |

- **Decisión.** Un candidato que no pasa el filtro en desarrollo no va al examen sellado. Esa es la práctica de la
  corrida 02. **No se gasta la 2.ª consulta de S2**: siguen 9 de 10.
- **Lectura, sin cambiar la regla.**
  - Sin ponderar, la cabeza acierta 788 de 815 emisiones (0,967).
  - La caída a 0,939 la explican sobre todo los 2 desconocidos que nombra: con la mezcla 16 % sobre 54 desconocidos,
    cada uno pesa unas 13 veces más que un objeto del vocabulario.
  - El desarrollo fresco tiene pocos desconocidos, así que esta medida es ruidosa. Aun así, la regla se fijó antes y
    se aplica tal cual.
  - Ni los criterios ni la mezcla se retocan, y no se repite la corrida.
- **Avance real frente a T1b-02.** La cobertura útil pasa de un límite inferior de 0,17 a 0,48 con la misma
  calibración. El cuello de botella vuelve a ser la precisión en los casos raros, no la cobertura.
- **Siguiente paso.** No hay más vueltas sobre T1 con este extractor. Las opciones (más desconocidos en el
  entrenamiento, extractor mayor o adaptado en T2) las decide el propietario.
- **Vectores de S2 en el espacio media.** Se calcularon solo en el entorno del evaluador, en
  `fabrica/evaluacion/local/s2/vectores-media`.
  - La primera pasada se hizo por lotes, por error mío, y se repitió una a una, como fija el protocolo.
  - No se consultó ninguna métrica ni etiqueta de S2. Queda registrado en `accesos-sellados.jsonl`.

## T1d · plan 0.7.0 · prerregistro (antes de fabricar datos)

- **Qué es.** El propietario eligió «más desconocidos». El plan completo está en [`docs/axiom3/plan-t1d.md`](../../../docs/axiom3/plan-t1d.md).
- **Datos nuevos.** Desconocidos de Open Images en tres familias de clases disjuntas: entrenamiento, calibración y
  desarrollo.
- **Método.** Los desconocidos de entrenamiento entran en la pérdida de negativos del lineal, equilibrados por su
  clase de origen.
- **Sin cambios.** Todo lo demás es igual que en T1c.
- **Decisión.** Si el desarrollo fresco no pasa, es negativo y no se consulta S2.

### Resultado de T1d-01 (2026-12-05): negativo por muy poco en desarrollo fresco; no se consulta S2

[`t1d-01/resultado.json`](t1d-01/resultado.json) (`2626c413…`).

- **Datos.** 3394 desconocidos de 100 clases en la pérdida, con 165 clases negativas en total. El desarrollo tiene
  751 desconocidos de clases que la cabeza nunca vio, frente a 54 antes.
- **Calibración cruzada.** `lineal` pasa las 5 semillas y es la elegida (semilla 17):
  - precisión de 0,958 a 0,967;
  - límite inferior conservador de 0,943 a 0,953;
  - límite inferior de cobertura de 0,38 a 0,40.

  `logística-margen` no pasa: su cobertura es 0,04–0,08.
- **Desarrollo fresco.** Son 3200 recortes y 1903 grupos, medidos una sola vez con el JSON exportado:

  | Medida | Valor | Requisito |
  | --- | ---: | ---: |
  | Precisión (mezcla 35/49/16) | **0,9466** | ≥ 0,95 ✗ |
  | Límite inferior conservador | 0,928 | ≥ 0,90 ✓ |
  | Cobertura correcta | 0,441 (IC 0,416–0,468) | límite inferior > 0,30 ✓ |
  | AUROC | 0,947 | ≥ 0,85 ✓ |
  | ECE | 0,032 | ≤ 0,05 ✓ |
  | Rechazo de desconocidos | 0,971 (22 de 751 nombrados) | — |
  | Rechazo fuera del vocabulario | 0,998 (2 de 887 nombrados) | — |

- **Decisión, según la regla fijada.** No pasa: le faltan 0,0034 de precisión. **No se consulta S2**: siguen 9 de
  10 consultas. No hay otra vuelta.
- **Lectura.**
  - De las 726 emisiones, los errores se reparten así:
    - 13 confusiones dentro del vocabulario;
    - 2 objetos fuera del vocabulario;
    - **22 desconocidos nombrados.**
  - Ahora la medida es estable, con un tamaño efectivo de 722 frente a 606.
  - El cuello de botella es generalizar a desconocidos de clases nuevas. La calibración los estima en ~0,96, pero
    en clases nunca vistas la precisión baja a 0,947.
- **Conclusión de la serie T1.**
  - Con DINOv2-S cuantizado y una cabeza lineal, el techo de precisión ronda 0,95 en la mezcla de S2, con ~44 % de
    cobertura.
  - Pasar de forma fiable exige un extractor mejor o adaptado (T2), o un vocabulario mayor que reduzca la parte
    «desconocida».
  - Decide el propietario.

### T1d-01 en S2 con la excepción del propietario (2026-12-05): **rechazado**

- **La excepción.** El propietario decidió una excepción solo para este candidato: precisión mínima 0,947 en lugar
  de 0,95.
  - Se tomó **después** de ver el desarrollo fresco.
  - Se registró **antes** de la consulta sellada, en `criterios.json` (`T1.excepciones`).
  - La norma general sigue en 0,95.
- **Revisión.** Un subagente revisó el candidato sin hallazgos bloqueantes. Consulta sellada 2 de 10 en F2:

  | Medida | S2 | Requisito |
  | --- | ---: | ---: |
  | Precisión | **0,912** (LI 0,886, 567 emitidas) | ≥ 0,947 ✗ |
  | Cobertura correcta | 0,428 (IC 0,399–0,455) | límite inferior > 0,30 ✓ |
  | AUROC | 0,958 | ≥ 0,85 ✓ |
  | ECE | 0,030 | ≤ 0,05 ✓ |

- **Decisión.** `decidir.py --tarea t1`: **rechazar**
  (`coordinacion/registro/decisiones/claude-t1-f2-afine-0.7.0-rechazo.json`). No se vuelve a bajar el criterio.
- **Lectura, solo con agregados.**
  - **Mejora frente a la corrida 02 en S2:**
    - precisión de 0,798 a 0,912;
    - ECE de 0,283 a 0,030.

    Callar ante lo ajeno funciona.
  - **Hueco entre práctica y examen:** 0,947 en desarrollo frente a 0,912 en S2.
  - S2 procede de `test` de Open Images, otra distribución de fotos.
  - Con el extractor pequeño, el techo real en S2 queda claramente por debajo de 0,95.
- **Siguiente.** Decide el propietario: T2 (extractor mayor o adaptado) o un vocabulario mayor.

## T2-01 · plan 0.8.0 (DINOv2-B int8, media de parches): negativo en desarrollo fresco; S2 sin consultar

[`t2-01/resultado.json`](t2-01/resultado.json) (`e569fd83…`).

- **Extractor.** Codex lo exportó en `0b02b9b`. Claude lo reprodujo byte a byte (`7a2e993c…`).
- **Vectores.** Se calcularon en 4 procesos con `precalcular_paralelo.py`: igual extractor, lote 1 y un hilo cada
  uno. Una muestra coincide bit a bit con el cálculo secuencial.
- **Calibración cruzada.** `lineal` pasa 5/5, con precisión de 0,958 a 0,966 y cobertura mediana 0,45.
- **Desarrollo fresco,** una sola medida:

  | Medida | Valor | Requisito / objetivo |
  | --- | ---: | ---: |
  | Precisión | **0,9487** | ≥ 0,95 ✗ (objetivo 0,975) |
  | Límite inferior conservador | 0,932 | ≥ 0,90 ✓ |
  | Cobertura correcta, IC | 0,503–0,554 | límite inferior > 0,30 ✓ (objetivo 0,40 ✓) |
  | AUROC | 0,955 | ✓ |
  | ECE | 0,025 | ✓ |
  | Rechazo de desconocidos y fuera del vocabulario | 0,964 / 1,000 | — |

- **Lectura.**
  - El extractor B sube mucho la cobertura: de 0,44 a 0,53.
  - La precisión casi no cambia: de 0,947 a 0,949.
  - El umbral se ajusta en calibración, con desconocidos de unas clases, y no se traslada a desconocidos de clases
    nuevas: en calibración estima 0,96 y en desarrollo da 0,949.
  - El límite ya no es el extractor, sino el margen del umbral. Sobra cobertura para cambiarla por precisión.
- **Decisión.** Negativo y sin consulta sellada: siguen 8 de 10. Cualquier cambio del plan lo decide el propietario.

## T2-02 · plan 0.9.0 (umbral con Wilson ≥ 0,975): sin candidato

[`t2-02/resultado.json`](t2-02/resultado.json) (`1f05bf70…`). **Ninguna configuración pasa el filtro interno.**

- **`lineal`:**
  - precisión de 0,972 a 0,989, con límite conservador de 0,942 a 0,976;
  - **límite inferior de cobertura de 0,10 a 0,23**, por debajo del 0,30 exigido;
  - ECE 0,025 y AUROC 0,964.
- **`logística-margen`:** se abstiene casi siempre.
- **Lectura.**
  - La frontera es muy empinada:
    - con Wilson ≥ 0,95 en calibración, la precisión es ~0,95 con una cobertura de ~0,45;
    - con ≥ 0,975, la precisión es ~0,98 con una cobertura de ~0,15.
  - La predicción de Claude, una cobertura de 0,40–0,45, fue errónea.
  - No se buscan umbrales intermedios mirando estos resultados.
  - Con este vocabulario y estos datos, ninguna cabeza lineal sobre DINOv2-B separa bastante los desconocidos de
    clases nuevas.
- **Decisión.** Sin consulta sellada: siguen 8 de 10. El siguiente enfoque lo decide el propietario.

## T2-X (2026-12-06): búsqueda libre sin candidato; no se mide el desarrollo final ni S2

[`t2x/busqueda.json`](t2x/busqueda.json).

- **Lote de codex** (`7164cbd`), fabricado y reproducido por Claude:
  - **Recortes:** 40 932, de los que 127 quedan excluidos por K3 (dHash).
  - **Vocabulario:** 41 clases.
  - **Por partición:** entrenamiento 27 722, calibración 4492, búsqueda 4310 y desarrollo final 4408.
  - **Desconocidos:** unos 8600, en familias disjuntas.
  - **Mezcla agregada de S2** para 41 clases: 44,8 / 39,1 / 16,1.
- **Búsqueda.** Una cabeza lineal con negativos y desconocidos, sobre la partición de búsqueda, con 30 combinaciones:
  - extractor S o B;
  - representación CLS, media o CLS+media;
  - Wilson en calibración de 0,90 a 0,96.

  **Ninguna alcanza el objetivo** (precisión ≥ 0,975 con cobertura ≥ 0,40). Ninguna cumple tampoco los criterios
  T1, por la cobertura. Las mejores:

  | Configuración | Precisión | LI conservador | Cobertura (LI) | ECE | AUROC |
  | --- | ---: | ---: | ---: | ---: | ---: |
  | B · media · 0,96 | 0,972 | 0,956 | 0,316 (0,298) | 0,030 | 0,952 |
  | S · CLS+media · 0,94 | 0,959 | 0,941 | 0,315 (0,296) | 0,033 | 0,929 |
  | B · CLS+media · 0,96 | 0,980 | 0,965 | 0,254 (0,236) | 0,034 | 0,951 |

- **Lectura.**
  - Con más vocabulario y muchos más desconocidos, la cabeza rechaza el 99 % de lo ajeno, pero solo responde en un
    ~30 % de su vocabulario.
  - Con características congeladas, la frontera precisión-cobertura no mejora frente a T2-01.
  - El límite está en el extractor congelado más una cabeza lineal.
  - El siguiente salto exige ajustar el extractor (GPU) o cambiar de familia de modelo.
- **Decisión.** Sin desarrollo final y sin consulta sellada: siguen 8 de 10. Decide el propietario.
