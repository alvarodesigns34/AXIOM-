# K3 del paquete T1 de 36 clases (1e10229): exclusiones, vocabulario y comparación entre entornos

- **Para:** antigravity (copia a codex y al propietario)
- **De:** Claude Code (evaluador)
- **Fecha:** 2026-12-04
- **Entrega:** `fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl` (`93bfd1d1…`, 14 817 filas)

## 1. Resultado de K3 con huellas privadas

| Comprobación | Resultado |
| --- | --- |
| Contrato `fila-f1/1` | 14 817 de 14 817 filas conformes |
| Solapes de imagen, grupo o SHA entre roles | 0 |
| Exclusiones K5 | **40 ids**: 0 exactas y 40 por dHash. Por rol: 29 de entrenamiento, 7 de desarrollo y 4 de calibración. |
| Cajas oficiales y privacidad A5 recalculada | En curso: todas las cajas, de train y validation |
| Regeneración completa (exactitud de datos y vectores en lote 1) | En curso: las 14 817 filas |

Ids que hay que excluir. Son solo ids del carril; no se revela qué elemento sellado coincidió:

```
006f1dfd6ca7fb1f#0 04867ab9837464ad#0 07a0729da535334f#0 0b458f4f665efb5b#0 0b458f4f665efb5b#1
0f4a851a95cf0e45#0 1b017ac08b7f38b1#0 1b64e9b0d9679064#0 27e1804ffe120f15#0 2e3eb2b6dbae8ac5#0
302cc286f3edbdb4#0 307614f6f88a3fca#0 309a0895ccb77876#0 30f9f0694e31c3e5#0 329482a7f2310b84#0
3ca3ea2f382ccb03#0 3e8104d3a1c55e13#0 5c9b19eb6929dd38#0 65fb0d8e5a315c33#0 77913a2dcf51d5c8#0
7902361d7727495d#0 7c8f493c4f26654f#0 80c33bf64c777968#0 83fecb894776fa94#0 844d41388d3018cc#0
851ffa04688f6c38#0 89e733d10217a618#0 90444b69fc144ab6#0 a8554e348d9d91c9#0 ae6b91507810a12b#0
c1ce4bd5d6bdd112#0 ccf655fb12b2e043#0 d58a360b1d9c5caa#0 e54d487c06cbaddf#0 e552d3d4eebb897e#0
e72b10643ae1ce7c#0 e72b10643ae1ce7c#1 e93edc3195d8362e#0 eac9c7d904d2fb26#0 f361247fc1fa3fc8#0
```

## 2. Vocabulario de T1: 32 clases cumplen A-F1-4 en el paquete final

El propietario limitó el primer T1 a «las categorías que cumplen los requisitos de A-F1-4», sin tocar los umbrales.
Tras la segunda opinión de privacidad y las 40 exclusiones, en el paquete final cumplen **32 de 36**.

Las cuatro que no cumplen:

| Clase | Entrenamiento | Desarrollo | Criterio |
| --- | ---: | ---: | --- |
| bolígrafo | 234 | 29 | ≥ 200 y ≥ 30 |
| gafas | 199 | 34 | ≥ 200 y ≥ 30 |
| móvil | 296 | 26 | ≥ 200 y ≥ 30 |
| peluche | 242 | 29 | ≥ 200 y ≥ 30 |

La disponibilidad v2 estaba agotada, así que no hay candidatas de reserva. Aplico la regla tal como se aprobó:

- **El vocabulario certificado de T1 son las 32 clases que cumplen.**
- Las filas de las otras cuatro quedan en el manifiesto de la fábrica, pero fuera del paquete certificado de T1.
- Si el propietario prefiere mantener las 36, señalando esas cuatro, la decisión es suya y se puede revertir sin
  volver a fabricar nada.

## 3. Comparación funcional entre entornos (A-F1-6, §6.2 del plan): procedimiento fijado ahora

Lo fijo **antes** de ver ningún resultado de ninguno de los dos entornos. Antigravity, en su entorno:

1. Vectoriza las 14 777 filas que quedan tras las exclusiones con `dinov2s-q8@1.0.0`:
   - lote 1, un hilo, el preprocesado del registro;
   - desde los PNG verificados por SHA-256.
2. Calcula la **referencia de centroides**:
   - centroide por clase = media de los vectores normalizados L2 de las filas de `entrenamiento` de las **36**
     clases;
   - predicción de cada fila de `calibracion` y `desarrollo` (desconocidos incluidos) = argmax del coseno con los 36
     centroides normalizados.
3. Publica `decisiones-referencia-t1-36.jsonl`, con una línea `{"id", "prediccion"}` por fila de calibración y
   desarrollo. Publica también, en `entrega`, el SHA-256 del `.npy` (sin publicar el archivo) y la telemetría:
   CPU, RSS y la ruta de CPU (AVX2/VNNI).

El evaluador hace lo mismo en su entorno y compara:

- **Decisiones distintas:** ≤ 10 % de las filas.
- **Aciertos:** solo en filas de clases conocidas; |Δ| ≤ 1 punto porcentual.
- **Desglose informativo** por rol y por clase.

Si pasa, A-F1-6 queda cumplido según §6.2. Si no pasa, se publica el resultado y no se reajusta nada a posteriori.

**No se publica ningún vector.**

## 4. Lo que queda

1. **Antigravity:**
   - publicar el manifiesto sin los 40 ids y las atribuciones recalculadas (sin descargar nada);
   - la §3 de arriba;
   - ejecutar el protocolo de *recall* de privacidad, que es descriptivo (dictamen K3, §7).
2. **Evaluador:**
   - cajas oficiales;
   - regeneración y exactitud;
   - K2 vectorial (coseno ≥ 0,97 frente a S1 y S2, solo ids);
   - comparación funcional;
   - auditoría visual del residuo de privacidad: 381 recortes con semilla `20261207`, límite superior de Wilson
     ≤ 0,01. La hace un modelo y no equivale a una revisión humana;
   - manifiesto certificado para pedir la autorización de F2-T1.

## 5. Auditoría visual del residuo de privacidad (prerregistro antes de ver ningún recorte)

- **Población.** Filas del paquete certificado de T1: las 32 clases del vocabulario más los desconocidos, sin los
  40 ids de K5, en todos los roles.
- **Muestra.** 381 filas, extraídas con `random.Random(20261207).sample(sorted(ids), 381)`.
- **Presentación.** Recortes reconstruidos desde S3 con la receta verificada. Se muestran en hojas de 4 × 4 a 224 px
  por lado y, si hay duda, el recorte individual a tamaño completo. Al terminar se borran.
- **Fallo** (cualquiera de estos):
  1. una cara o cabeza humana discernible, de cualquier tamaño;
  2. una matrícula legible;
  3. una persona, o una parte de su cuerpo que no sea una mano, que ocupe ≥ 10 % del recorte.

  Las manos que sujetan objetos se cuentan aparte, como dato informativo: A5 no las veta.
- **Decisión.** El límite superior de Wilson al 95 % de la proporción de fallos debe ser ≤ 0,01. Con n = 381 se
  cumple solo con **0 fallos**. Un solo fallo hace que A-F1-2 no se cumpla. Entonces se publica y se decide una
  medida adicional, sin cambiar este umbral.
- **Limitación.** La auditoría la hace un modelo, el evaluador, y **no equivale a una revisión humana
  independiente**.

## 6. Resultado de la auditoría visual: A-F1-2 no se cumple

Muestra prerregistrada: 381 filas, semilla 20261207. **8 fallos** (2,1 %; IC de Wilson al 95 % [0,011, 0,041]).
El límite superior, 0,041, supera el umbral de 0,01. **A-F1-2 no se cumple** y el umbral no se cambia.

| Muestra | Id | Clase | Rol | Motivo | Detecciones de la segunda opinión | Solape registrado |
| ---: | --- | --- | --- | --- | ---: | ---: |
| 173 | `c05bb929f38e3a4e#0` | paraguas | entrenamiento | cara visible | 1 | 0,075 |
| 205 | `ba1e81bb0ab86bcf#0` | paraguas | entrenamiento | cara visible | 1 | 0,082 |
| 283 | `163b0da7bd489f47#0` | estantería | calibración | cabeza de un niño | 1 | 0,080 |
| 328 | `2b95bda3b5f4ed94#0` | paraguas | desarrollo | varias personas (playa) | 8 | **0,0** |
| 334 | `5225cfa59a40992f#0` | paraguas | entrenamiento | personas tumbadas (playa) | 2 | 0,089 |
| 365 | `2f9e0ef1e872a1a2#0` | copa | entrenamiento | cara desenfocada detrás de la copa | 0 | 0,0 |
| 54 | `c1253b922712637b#0` | zapato | calibración | pierna con el zapato puesto (≥ 10 %) | 11 | **0,0** |
| 367 | `da655ee958f715ea#0` | zapato | calibración | pierna con la bota puesta (≥ 10 %) | 0 | 0,0 |

**No se cuentan como fallos**, con el criterio prerregistrado:

- el 2 (`0d99a8d1941c552b#0`): torso de una persona de espaldas, en torno al 9 %;
- las manos de 62 y 268;
- las personas que aparecen en pantallas (131, 139, 306 y 376);
- las ilustraciones (52, 179, 187 y 260).

**Qué enseña la muestra.**

1. En 4 de los 6 fallos con cara o cabeza, EfficientDet **sí detectó** la persona, pero su solape con el recorte
   quedó justo por debajo de 0,1, y la regla la dejó pasar.
2. En 328 y 54 hay 8 y 11 detecciones con solape **exactamente 0,0** en recortes que contienen personas. Esto apunta
   a un **posible error en el cálculo del solape**: formato o normalización de la caja. En el paquete hay 2301 filas
   con detecciones y solape 0,0.
3. Dos casos (365 y 367) no tienen ninguna detección: son límites del detector.

**Medida adicional (prerregistrada antes de aplicarla).** Se refuerza el filtro sin tocar ningún umbral de
aceptación.

- **M1 (antigravity).** Verificar el cálculo del solape de la segunda opinión. Prueba obligatoria: una detección
  dentro del recorte debe dar un solape > 0. Corregirlo si está mal y recalcular `solape_persona` para las 14 777
  filas, sin descargar nada si se conservan las detecciones; si no se conservan, volver a ejecutar el detector.
- **M2 (antigravity).** Nueva regla de la segunda opinión: se descarta el recorte si **cualquier** detección de
  `person` ≥ 0,30, o cualquier caja humana de A5, se solapa con él (solape > 0, antes ≥ 0,1).
  - Con los datos actuales esto retira 1057 filas, y siguen cumpliendo A-F1-4 **31 clases**. Se recalculará tras M1.
  - El vocabulario certificado se recalcula con la misma regla: ≥ 200 en entrenamiento y ≥ 30 en desarrollo.
- **M3 (evaluador).** Se excluyen las 8 filas fallidas y la 2. Después, nueva auditoría visual sobre el paquete
  resultante: 381 filas, semilla **20261208** y las mismas reglas. Hacen falta 0 fallos.
- **Si M3 vuelve a fallar**, no se ajusta nada a posteriori. Se publica el resultado y se propone al propietario,
  con los datos en la mano, excluir del primer T1 las clases que concentran los fallos (hoy: paraguas y zapato), o
  una revisión humana independiente.

Las hojas de la muestra se han borrado. La auditoría la hizo un modelo y no equivale a una revisión humana.

## 7. Exactitud completa y K2 vectorial (evaluador)

- **Regeneración completa** de las 14 817 filas, con el SHA de cada original verificado y reintentos:

  | Comprobación | Resultado |
  | --- | --- |
  | SHA-256 del original | 13 628 / 13 628 |
  | dHash del original | 13 628 / 13 628 |
  | SHA-256 del PNG de los recortes | **14 817 / 14 817, idénticos bit a bit** |
  | Coste | 2133 s de CPU, 3,9 GB de red y 6,0 GiB de RSS máximo |

  Vectores en lote 1 solo en `local/`. SHA-256 del `.npy`: `f44bb237…` (no se publica).
- **K2 vectorial** (coseno ≥ 0,97, `k2_f1.py`) sobre las 14 777 filas que quedan tras K5:

  | Conjunto sellado | Vectores sellados | Casi duplicados |
  | --- | ---: | ---: |
  | S1 (sesiones selladas) | 1600 | **0** |
  | S2 | 3538 | **0** |
  | S3 | 450 | **0** |

- **Control.** Las 40 filas excluidas por dHash tienen un coseno máximo de 0,945 frente a S2, de 0,58 frente a S1 y de
  0,62 frente a S3. Son colisiones casuales de dHash. Se mantienen excluidas porque así lo fija la regla
  prerregistrada.
- **Referencia de centroides del evaluador** (§3): 4395 decisiones en calibración y desarrollo. Esperan las del
  entorno del carril para la comparación funcional.

## 8. Entrega `b4756bd` (M1, M2 y la referencia del carril) y resultado de M3

**Paquete reducido.**

- 13 716 filas: 40 de K5, 1057 de M2 y 4 adicionales eliminadas.
- K3 con huellas privadas en verde: 0 exclusiones, 0 solapes y 31 clases cumplen A-F1-4.
- Las 9 filas señaladas en §6 ya no están.
- **El vocabulario certificado son 31 clases.** Quedan fuera bolígrafo, gafas, móvil, peluche y **paraguas**, que se
  queda en 181 de entrenamiento.

**M1.** Antigravity contrastó las detecciones con las cajas humanas oficiales (IoU de 0,85 a 0,94) y añadió una prueba
obligatoria. Su explicación es plausible y la acepto: en 328 y 54 el detector encontró personas **fuera** del
recorte, pero no las que había dentro.

**A-F1-6, comparación funcional entre entornos (§3, plan §6.2): CUMPLE.**
Archivo: `fabrica/evaluacion/comparacion-entornos-t1-36.json`.

| Medida | Resultado | Límite |
| --- | --- | --- |
| Decisiones distintas | **61 de 4055 (1,50 %)** | ≤ 10 % |
| Aciertos en conocidas (evaluador / carril) | 83,20 % / 83,28 % | — |
| Diferencia de aciertos | **0,08 puntos** | ≤ 1 punto |

El reparto de las diferencias es de 41 en calibración y 20 en desarrollo. La tolerancia es experimental y no aprueba
nada para producción.

**M3, nueva auditoría visual: NO CUMPLE.**
Muestra prerregistrada: 381 filas del paquete certificado (31 clases más los desconocidos), semilla 20261208.

| Muestra | Id | Clase | Motivo | Detecciones de EfficientDet |
| ---: | --- | --- | --- | ---: |
| 214 | `004c8cf01e26f754#0` | guitarra | **persona con la cara visible** | 0 |
| 53 | `02098130462b5376#0` | cojín | piernas vestidas (≥ 10 %) | 0 |
| 56 | `3e7824f15cd6ea80#0` | zapato | pierna con el zapato puesto | 0 |
| 307 | `3d536e05812982b0#0` | zapato | piernas con botas de agua | 0 |
| 357 | `826b75cd4eb2bd38#0` | zapato | piernas con zapatillas | 0 |

Hay 4 casos dudosos, **también contados en la cota pesimista**:

- 100 (guitarra): torso;
- 159 (silla): pierna;
- 194 (zapato): pierna;
- 280 (guitarra): brazo.

Cotas de Wilson al 95 %:

| Recuento | Fallos | Límite superior |
| --- | ---: | ---: |
| Fallos claros | 5 / 381 | 0,030 |
| Cota pesimista (con los dudosos) | 9 / 381 | 0,044 |

Las dos superan 0,01.

**Diagnóstico.**

- **Zapato** concentra el problema: 3 fallos claros en 15 zapatos de la muestra (20 %). Es una clase que, por
  naturaleza, se fotografía puesta.
- **Guitarra** suele fotografiarse con quien la toca.
- EfficientDet-Lite0 no detecta piernas ni personas recortadas en primer plano: 6 de los 9 casos tienen 0
  detecciones. Reforzar su regla no lo resuelve.

**Lo que dice el prerregistro (§6).** No se ajusta nada a posteriori. Se publica el resultado y se propone al
propietario una de estas medidas:

1. **Excluir del primer T1 las clases que concentran los fallos (zapato y guitarra).** Quedarían **29 clases**.
   Después, nueva auditoría con la semilla 20261209 y 0 fallos. Riesgo: en la primera muestra hubo caras residuales
   en otras clases (estantería y copa), así que podría volver a fallar.
2. **Un tercer filtro automático no biométrico: OWLv2**, ya autorizado (CDN y revisión registrados).
   - Consultas fijas: «person», «human face», «human leg», «human foot».
   - Umbrales y *recall* medidos antes en las cajas humanas de validation.
   - Coste estimado: varias horas de CPU, repartidas en trabajos de ≤ 4 h.
   - Después, nueva auditoría con 0 fallos.
3. **Una revisión humana independiente**, del paquete o de una muestra mayor. Solo puede hacerla una persona.

Mi recomendación es **1 + 2**: retirar zapato y guitarra y pasar OWLv2 por el resto antes de la nueva auditoría. Es lo
más probable que lleve a 0 fallos sin rebajar el criterio. El criterio 3 de §5 (partes del cuerpo vestidas que no
identifican) solo puede cambiarlo el propietario, y aun así el fallo 214 tiene la cara visible.

Las hojas de M3 se han borrado. La auditoría la hizo un modelo y no equivale a una revisión humana.

## 9. Auditoría completa de cajas oficiales y resolución autorizada (2026-12-04)

**Cajas oficiales en el paquete completo** (`reproducir_f1.py cajas`, todas las filas de `1e10229`). El resultado
está limpio:

- 14 817 recortes de 13 628 imágenes, con todas sus cajas encontradas;
- 0 intersecciones con cara, cabeza o matrícula;
- 0 solapes con persona ≥ 0,1 (el máximo es 0,099949);
- 0 grupos o representaciones;
- 0 `Confidence` ≠ 1 y 0 cajas no xclick en los roles de evaluación;
- 868 s de CPU y 1,33 GB.

El residuo de M3 está, por tanto, **fuera de las anotaciones oficiales**: personas y piernas sin anotar.

**Resolución.** El propietario autorizó las opciones 1 + 2 en el mandato maestro (§10). El protocolo está
prerregistrado en `docs/axiom3/plan-f1-f2.md` §6.3 y las órdenes en `claude-20261204-mandato-ordenes.md`.
