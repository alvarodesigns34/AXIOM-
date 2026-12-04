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
