# Aprendizaje con el uso y mejora controlada (AXIOM 2.0)

¿Mejora AXIOM mientras se usa, y qué mecanismo es el que mejora? Este documento responde con el protocolo
CORe50 2.0. El protocolo ejecuta **el mismo código de producción** que la app (`src/learning/engine.ts`,
`feedback.ts`, `improve.ts`) sobre días de uso simulados.

## Qué se simula

- **Datos.** CORe50: 50 objetos, 11 sesiones con fondos y luz distintos, recortes de 128 px. Los vectores son el
  CLS de DINOv2-S, igual que en la app.
- **Particiones, declaradas antes de ejecutar:**
  - enseñar: sesión 1;
  - uso diario: sesiones 2, 4, 5, 6, 8 y 9;
  - desarrollo: sesiones 3 y 7;
  - **final: sesiones 10 y 11**. Nunca se enseñan, nunca aparecen durante el uso y nunca deciden nada.
- **Dos tareas:**
  - **objeto**: 20 objetos concretos, con parecidos de la misma categoría que deben rechazarse;
  - **categoría**: 7 categorías conocidas, más categorías nunca vistas.
- **Un día de uso.** AXIOM ve 4 fotogramas por objeto y sesión. El usuario simulado responde lo que ve, usando
  las mismas respuestas que la app: correcto, incorrecto, corregir, «es de este tipo pero no este objeto» y
  «no es nada que conozca».
- **Medida.** Tras cada día se mide la exactitud **equilibrada** sobre el conjunto final: la media entre
  acertar lo conocido y rechazar lo desconocido.
- **Repeticiones.** 2 semillas en desarrollo y 5 en el final.

## Estrategias comparadas

| Estrategia | Qué aprende de cada respuesta |
| --- | --- |
| congelado | Nada: solo lo enseñado el primer día. |
| todo | Cada vista respondida, siempre. |
| informativo | Solo lo que aporta: errores, vistas cerca del umbral o nuevas, y negativos de lo afirmado por error. Descarta lo redundante y las contradicciones (`planFeedback`). |
| aleatorio-igual | El **mismo número** de ejemplos que «informativo» ese día, elegidos al azar entre las respuestas. Es el control. |
| activo | Como «informativo», pero AXIOM solo pregunta cuando duda. Además, un 15 % de comprobaciones al azar de lo que afirma con seguridad (cambio de desarrollo declarado). |
| informativo+mejora | «informativo» más la búsqueda controlada de política (`improve`): umbrales, método y margen negativo dentro de un espacio acotado, con partición de selección y de auditoría, bootstrap emparejado y vigilancia con vuelta atrás. |
| dañina+vigilancia | Como la anterior, pero el día 2 se fuerza una política dañina para comprobar si la vigilancia la detecta y la revierte. |

## Resultados en el conjunto final

Protocolo 2.0, 5 semillas. Exactitud equilibrada media tras 6 días (el día 0 es 0,597 en objeto y 0,701 en categoría):

| Estrategia | Objeto | Rechazo (objeto) | Muestras | Preguntas | Categoría | Rechazo (categoría) | Muestras | Preguntas |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| congelado | 0,597 | 0,54 | 120 | 0 | 0,701 | 0,91 | 42 | 0 |
| todo | 0,724 | 0,93 | 1143 | 720 | 0,762 | 1,00 | 723 | 408 |
| **informativo** | **0,733** | 0,87 | 899 | 720 | **0,822** | 0,99 | 466 | 408 |
| aleatorio-igual | 0,703 | 0,89 | 740 | 720 | 0,780 | 1,00 | 399 | 408 |
| **activo** | 0,731 | 0,89 | 613 | **404** | 0,818 | 0,84 | 232 | **163** |
| informativo+mejora | 0,729 | 0,84 (mín. 0,69) | 902 | 720 | 0,823 | 0,99 | 469 | 408 |
| dañina+vigilancia | 0,727 | 0,88 | 907 | 720 | 0,824 | 0,85 | 468 | 408 |

Diferencias emparejadas por semilla:

| Comparación | Objeto | Categoría |
| --- | --- | --- |
| informativo − aleatorio-igual | **+0,030** (5 de 5 semillas a favor) | **+0,042** (4 a favor, 1 empate) |
| informativo − todo | +0,009 (4 de 5) con un 21 % menos de muestras | **+0,060** (5 de 5) con un 36 % menos de muestras |
| activo − informativo | −0,002 con un **44 % menos de preguntas** | −0,004 con un **60 % menos de preguntas** |
| informativo+mejora − informativo | −0,004 (en la semilla 1, −0,043) | +0,001 |

Los datos completos están en `experiments/resultados/core50-v2.0-bucle-final.json` y en el registro `.log`.

## Conclusiones

1. **Aprender con el uso funciona.** Respecto a no aprender, AXIOM gana +0,13 en objeto y +0,12 en categoría
   en 6 días, medido en sesiones que nunca vio.
2. **Lo que mejora es *qué* se aprende.** Con el mismo número de ejemplos, elegirlos por su informatividad gana
   al azar en todas las semillas. Guardarlo todo es peor que filtrar y ocupa más memoria. El efecto es claro en
   categorías: con un 36 % menos de ejemplos, +0,06. Por eso la app usa `planFeedback`.
3. **Preguntar solo cuando hay duda ahorra la mitad de las preguntas sin perder exactitud.** El coste aparece en
   categorías: rechaza peor (0,84 frente a 0,99) y acepta más lo conocido. El equilibrio es distinto, no mejor.
4. **La búsqueda automática de política no aporta una mejora demostrable.** De media queda neutra (−0,004 y
   +0,001). En una semilla de objeto adoptó dos veces «aceptar más» y el rechazo de lo nunca visto bajó de 0,87
   a 0,69, aunque la equilibrada solo bajó 0,043. Los criterios de adopción se calculan con la memoria del
   usuario. Esa memoria no contiene el tipo de desconocido que aparece después.
5. **La vigilancia con vuelta atrás funciona a veces.**
   - Revirtió la política dañina forzada en las 5 semillas de objeto, pero solo en 1 de 5 en categoría. En las
     categorías que conserva, esa política acepta más lo conocido y rechaza peor; en el conjunto final la
     equilibrada quedó a la par (+0,001), pero no porque se revirtiera.
   - En desarrollo, en categoría, no detectó la política dañina (−0,091).
   - Es una red de seguridad útil, no una garantía.

### Decisión de producto derivada

Ya no se adopta ninguna política automáticamente. Cuando un candidato supera todos los criterios, la evaluación
lo registra como **propuesta**. Evolución la muestra con sus medidas y el usuario la adopta o la descarta. El
botón «Intentar mejorar ahora» es una petición expresa del usuario, así que sí adopta. En Ajustes puede activarse
la adopción automática («Adoptar mejoras de política sin preguntar»). La vuelta atrás sigue siendo automática,
porque solo restaura un estado anterior ya evaluado.

## Protocolo 2.1: un cambio motivado por el conjunto final (cuidado)

El fallo de la conclusión 4 llevó a un cambio en `compare`/`summarize` (`improve.ts`):

- las sondas de objetos nunca vistos (ítems «u») cuentan aparte;
- una caída de su rechazo bloquea la adopción igual que una caída global.

**Ese cambio se diseñó después de ver el conjunto final.** Medirlo ahora en ese mismo conjunto daría un
resultado optimista, así que solo se ha validado en desarrollo (2 semillas, `core50-v2.1-bucle-dev.json`):

| Desarrollo 2.1 | Objeto | Categoría |
| --- | --- | --- |
| informativo | 0,744 | 0,806 |
| informativo+mejora | 0,739 | 0,802 |
| dañina+vigilancia | 0,743 | 0,715 |

La versión 2.1 tampoco demuestra que la búsqueda de política mejore. Confirmarlo, o descartarlo, requiere un
conjunto final nuevo, por ejemplo otro conjunto de datos o sesiones grabadas por el usuario, porque el actual ya
influyó en el diseño.

## Fusión temporal (voto de mayoría)

En vivo, AXIOM decide con las **últimas 5 observaciones** del mismo objeto: voto de mayoría, y en caso de empate
gana la más reciente. Se eligió en desarrollo frente a promediar vectores. El conjunto final se usó una sola vez,
después de la elección. Tarea objeto, 3 vistas enseñadas por objeto
(`experiments/resultados/core50-v2.0-temporal.txt`):

| Estrategia | Desarrollo | Final | Rechazo (final) |
| --- | --- | --- | --- |
| un fotograma | 0,490 | 0,586 | 0,52 |
| media de 3 vectores | 0,500 | 0,622 | 0,40 |
| voto de 3 | 0,542 | 0,619 | 0,52 |
| media de 5 vectores | 0,497 | 0,625 | 0,37 |
| **voto de 5** | **0,550** | **0,685** | **0,58** |

Promediar los vectores aumenta los aciertos en lo conocido, pero destruye el rechazo. Un objeto ajeno parecido
acaba «convenciendo» al promedio. El voto mejora ambos. Límites:

- los fotogramas de CORe50 son de la misma sesión y no son independientes;
- en el iPhone, la ganancia depende de cuántas observaciones distintas reúna el seguimiento.

## Exploración de escena

«Buscar lo que conoce» (Escena) funciona en dos pasadas y todo en el dispositivo:

1. Recorre el encuadre con 14 ventanas a tres escalas, más las cajas del detector.
2. Afina alrededor de los casi-aciertos con ventanas desplazadas y más cerradas.
3. Agrupa las ventanas que señalan el mismo objeto.

La prueba e2e usa una escena con dos objetos pequeños sobre el fondo de otra sesión. Comprueba que se sitúan a la
izquierda y a la derecha, y que cada uno aparece una vez.

**No es un detector de vocabulario abierto.** Solo encuentra conceptos enseñados, las cajas son aproximadas y
dos objetos iguales pegados pueden fundirse en uno. La prueba mide localización. La generalización a vistas
nuevas la mide el protocolo de arriba. Al depurarla se comprobó que, sin enseñar las vistas de la taza
equivalentes, la taza vuelta del revés no se reconoce. Es el comportamiento correcto: no hay evidencia suficiente.

## Reproducir

```sh
node --experimental-strip-types experiments/core50_loop.ts <emb.npy> <names.json> salida.json dev|final [estrategias]
node --experimental-strip-types experiments/core50_temporal.ts <emb.npy> <names.json> dev|final
```

Los vectores se generan con `experiments/embed.py`, como se explica en [benchmark.md](benchmark.md).
