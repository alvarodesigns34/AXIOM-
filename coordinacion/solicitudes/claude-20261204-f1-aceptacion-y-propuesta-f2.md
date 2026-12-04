# F1: estado de aceptación (A-F1-1..8), decisiones del propietario y propuesta única de F2

- **Para:** el propietario (copia a antigravity y codex)
- **De:** Claude Code (evaluador e integrador)
- **Fecha:** 2026-12-04
- **Base:** `axiom3/integracion` tras integrar antigravity `3fc273d` y codex `564ad68`
- **Detalle de la auditoría:** `claude-20261204-k3-dictamen-f1.md`

> **Actualización del 2026-12-04: decisiones del propietario.** D1, opción 1: A-F1-4 se registra como no cumplido
> (36/50) y el primer T1 se limita a las 36 clases. D2, opción 2: regeneración reproducible y estabilidad funcional,
> con tolerancia experimental de ≤ 10 % y ≤ 1 punto. Registro: `docs/axiom3/plan-f1-f2.md` §6.2. Orden de trabajo:
> `claude-20261204-decisiones-propietario-f1-antigravity.md`. F2 sigue sin autorizar.

## Veredicto

**F1 no se puede cerrar todavía.** No hay incumplimientos de privacidad, separación ni coste. Bloquean el cierre:

- un resultado estructural de los datos: A-F1-4 llega a **36 clases de 50**, medido de forma independiente por dos
  implementaciones;
- trabajo que falta: maestros, K2 vectorial, auditoría del residuo de privacidad y entrenamiento v2.

El resultado de A-F1-4 es **experimental**: Open Images V7, con las reglas prerregistradas, no da más. No es un fallo
de privacidad ni de separación. El umbral no se ha rebajado.

## A-F1-1..8

| Criterio | Estado | Evidencia y lo que falta |
| --- | --- | --- |
| A-F1-1 Licencias | **Parcial** | El lote v2 es 100 % CC BY 2.0 por imagen, con 1643 atribuciones. CORe50 es CC BY 4.0. Falta corregir la atribución (D-2) y verificar la licencia del tokenizador de SigLIP2 (D-13). OWLv2 aún no se ha descargado. |
| A-F1-2 Privacidad | **Parcial** | Lote v2 recalculado con las cajas oficiales: 0 intersecciones con cara, cabeza o matrícula; 0 solapes ≥ 0,1. Los descartes por motivo están publicados. **Falta** la auditoría del residuo (límite superior de Wilson ≤ 0,01) y el *recall* de la segunda opinión frente a referencias humanas. |
| A-F1-3 Sin fugas | **Parcial** | K5 (exacta y dHash): 0 en el lote v2 y 2 ids a excluir en CORe50. **Falta** F1-K2: casi duplicados con coseno ≥ 0,97 frente a S1 y S2 sobre vectores regenerados del paquete final. |
| **A-F1-4 Volumen** | **No cumple: 36/50** | `disponibilidad-v2.json` lo confirma frente a `4b43237`. Hace falta una **decisión del propietario** (D1, abajo). |
| A-F1-5 Etiquetado automático | **Sin medir** | Solo 8 clases son viables (6 tras la segunda opinión). El piloto de maestros está bloqueado por D-11 a D-15. Si no pasa, solo se usarán etiquetas humanas. |
| A-F1-6 Reproducibilidad | **Parcial** | Datos exactos (1440/1440, 69/69 PNG bit a bit). Lote 1 determinista. Ejecuciones en frío medidas. **La paridad por fila frente al `.npy` del carril no es comprobable** sin canal: decisión D2. |
| A-F1-7 Coste | **Cumple** | 0 USD. Trabajo mayor: 569 s de CPU y 2,94 GB (disponibilidad). Ningún trabajo supera 4 h ni 20 GB. Sin GPU. |
| A-F1-8 Separación | **Cumple en lo auditado** | Particiones v2 por autor prerregistradas; autores de S2 excluidos; 0 solapes de imagen, grupo o SHA entre roles en CORe50 v2 y en el lote v2. El lote antiguo no es válido con v2 y no se usa. |

### Hitos F1

| Hito | Estado |
| --- | --- |
| K1, K4, K5 | Integrados |
| K3 | Integrado: herramientas, dictamen y recuento independiente |
| D2 | Cambios solicitados: 2 ids |
| D1 | En curso: falta el entrenamiento v2, que espera la decisión D1 |
| D3 | Pendiente: vectores del paquete final |
| D4 | Cambios solicitados: D-11 a D-15 |
| K2 | Pendiente |
| E1 / E5 | En curso: el evaluador ya los midió con vectores regenerados (`e1e5-f1.json`). E1 se integra cuando D2 quede corregido; E5 espera la paridad entre entornos (D3 y decisión D2) |

## Decisiones que solo puede tomar el propietario

### D1 · A-F1-4 (36 de 50 clases)

1. **Mantener el criterio y aceptar que falla.** F1 se cierra con A-F1-4 registrado como **no cumplido en 36/50**,
   sin cambiar el umbral. El alcance de F2 se limita a las 36 clases que cumplen. Las otras 61 clases mapeadas no
   entran en T1.
2. **Buscar una segunda fuente antes de cerrar.** Haría falta un contrato v2.1 y hosts nuevos. Mi preocupación es
   esta: hasta donde sé, los metadatos públicos de COCO, base de LVIS, traen la licencia y la URL de Flickr de cada
   imagen, **pero no el autor**. Sin autor no podemos cumplir la atribución de CC BY. No lo he comprobado en la fuente
   en esta sesión; lo verificaría con un estudio solo de metadatos si se autoriza.

**Mi recomendación es la opción 1.** Las dos implementaciones coinciden; la única palanca que queda dentro de Open
Images, admitir `Rotation` vacía, llega solo a 40. Y la opción 2 tiene un obstáculo de licencia probable. El umbral
de 50 no se rebaja: queda como criterio no cumplido.

### D2 · Paridad por fila (A-F1-6) sin canal de vectores

No se ha publicado ningún `.npy`. El extractor q8 da vectores distintos según la CPU (AVX2 frente a VNNI), así que la
paridad por fila solo se mide teniendo los vectores de los dos lados. Opciones:

1. **Release de GitHub de los vectores auditados (canal D1).** Solo los del paquete final, con su archivo de
   atribuciones, tras la auditoría de privacidad. D1 lo permite para artefactos legalmente redistribuibles. Tengo una
   duda razonable: no está claro que un *embedding* de una imagen CC BY sea redistribuible sin más. Por eso no lo
   asumo.
2. **Regeneración como paquete de registro.** El paquete es el manifiesto `fila-f1` más la receta. Cada consumidor
   regenera, y la paridad del criterio se sustituye por:
   - la exactitud de datos (bit a bit);
   - el determinismo dentro de cada entorno;
   - la estabilidad funcional medida por el evaluador (lote 1 frente a lote 8: coseno mínimo 0,964, mediana 0,9925;
     43 de 720 decisiones de 1-NN cambian).

   **Esto es un cambio de A-F1-6 y lo tiene que aprobar usted.**

Mi recomendación es la **opción 2**, con la tolerancia funcional fijada ahora, antes de usarla: cambio de decisiones
≤ 10 % y aciertos ±1 %. Evita redistribuir derivados con dudas de licencia.

## Lista mínima de requisitos pendientes para cerrar F1

1. Decisiones D1 y D2 del propietario.
2. Antigravity:
   - D-11, bloqueante: el CDN solo para maestros;
   - D-12 a D-15;
   - CORe50 sin los 2 ids;
   - D-1, D-2 y D-3.
3. Piloto de maestros: A-F1-5 por clase, más el *recall* de la segunda opinión y el límite superior de Wilson del
   residuo de privacidad (A-F1-2).
4. Si D1 es la opción 1: fabricación v2 del entrenamiento de las 36 clases (unas 16 000 imágenes, 4,9 GB y 1,3 h de
   CPU estimadas). Después, vectorización en frío y **F1-K2 vectorial** por el evaluador (A-F1-3).
5. Auditoría visual del evaluador sobre los recortes finales; constará que la hizo un modelo, no una persona.

## Propuesta única de F2: T1 sobre las clases que cumplen, solo con etiquetas humanas

**Condicionada a** que se cumplan los puntos 1 a 5 y a una autorización expresa del propietario. **No se inicia.**

- **Objetivo.** Codex entrena la cabeza T1 sobre `dinov2s-q8` con el prerregistro `plan-f2.json` 0.2.0, ya
  integrado: 13 configuraciones, 5 semillas, calibración cruzada por grupo y estratificación por desconocidos.
- **Datos.**
  - El paquete v2 de las 36 clases de A-F1-4: entrenamiento, calibración y desarrollo con etiquetas humanas.
  - El ajuste de CORe50 con 718 filas.
  - Desconocidos explícitos de calibración y desarrollo, según las reglas del auditor.
  - **Ninguna etiqueta automática** salvo en las clases que pasen A-F1-5, y solo verificadas.
- **Evaluación.** El evaluador mide **una sola vez** S1, S2 y S3 sellados con los criterios G1–G10, raciona las
  consultas y las registra. Se publican solo los agregados.
- **Coste y límites.** 0 USD; ≤ 4 h de CPU y ≤ 20 GB por trabajo; sin GPU. El banco a escala de codex costó 46,8 s
  de CPU con 40 000 × 384.
- **Hosts que pediría para codex**, si la decisión D2 es la opción 2: solo `open-images-dataset.s3.amazonaws.com` y
  `bias.csr.unibo.it`, para regenerar los vectores de los manifiestos auditados.
- **Fuera de alcance.** Producción, `main`, Supabase y Cloudflare; T2; cambios en la app; etiquetado automático
  general.
