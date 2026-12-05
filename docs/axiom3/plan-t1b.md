# Plan T1b: conocimiento previo que sabe decir «no es ninguna de las mías»

- **Estado:** propuesta del director técnico (2026-12-05). Se prerregistra antes de fabricar datos o entrenar.
- **Origen:** la evaluación sellada de `t1-f2-afine@0.3.0` (`fabrica/evaluacion/t1-f2/README.md`).

## 1. Qué aprendimos de T1

- **La cabeza sí reconoce lo suyo.** Con objetos de sus 32 clases acierta el 93,7 % de las veces que responde, y
  responde en el 46 % de los casos.
- **No sabe callarse ante lo parecido.** El 63 % de sus errores en S2 nombran objetos de **otras clases de la
  taxonomía**: se le enseñaron 32 clases y nunca vio las otras ~90. Por eso su confianza estaba mal calibrada
  (ECE 0,28).
- **El filtro interno no lo detectó.** El desarrollo tenía un 7 % de objetos fuera del vocabulario; S2 tiene un 49 %.

## 2. Cambios (todos antes de ver datos nuevos)

1. **Negativos fuera del vocabulario (datos nuevos).**
   - **Qué:** recortes de Open Images de clases de la taxonomía 1.0.0 que no están en el vocabulario, solo de `train`
     y `validation`.
   - **Cuántos:** al menos 60 clases, con un máximo de 120 recortes por clase, entre 5000 y 8000 en total.
   - **Mismas garantías que F1:**
     - licencia CC BY 2.0 comprobada imagen a imagen, con atribución;
     - filtro de privacidad por cajas oficiales (persona, partes del cuerpo y matrícula con solape ≥ 0,1);
     - K2 y K3 frente a S1, S2 y S3, con huellas privadas: 0 fugas.
   - Lo fabrica el carril de datos con su receta. Claude audita.
2. **Uso en el entrenamiento.**
   - Los negativos entran en el ajuste del umbral y de la calibración como «fuera de vocabulario»: nombrarlos cuenta
     como error, igual que en S2.
   - El clasificador lineal se entrena también con ellos, con una pérdida que los empuja a la abstención: sin clase
     «otro», para que el contrato `cabeza` no cambie.
   - Las clases del vocabulario siguen siendo 32.
3. **Desarrollo representativo.** El filtro interno y el desarrollo fresco se calculan **reponderando** las tres
   familias a la mezcla publicada de S2: 35 % del vocabulario, 49 % fuera del vocabulario y 16 % desconocidos. Solo
   se usa esa proporción agregada, ya pública; nunca elementos sellados.
4. **Umbral:** el de la corrida 02, con límite inferior de Wilson ≥ 0,95.

## 3. Lo que no cambia

- Los criterios de aceptación T1 v2 (`criterios.json`) y G1–G10.
- Las semillas, los pliegues y la regla de elección.
- **Una sola consulta sellada a S2 por candidato.** Para T1b sería la 2.ª de 10 en F2.

## 4. Riesgos y límites

- **Información del sellado.** Conocer la mezcla de S2 por los agregados publicados usa un poco de esa información.
  Es una proporción global, no información de ningún elemento concreto. Queda declarado.
- **Privacidad.** Hay más imágenes con personas cerca, así que el filtro por cajas oficiales es obligatorio y la
  auditoría visual por muestreo se repite. El propietario aceptó el riesgo residual solo para el paquete T1. Para
  T1b hace falta su conformidad o una auditoría limpia.
- **Si T1b falla,** el siguiente paso no es otra vuelta de ajuste. Hay dos alternativas: un vocabulario mayor, que
  cubra la mayoría de las clases de S2, o un extractor mejor (DINOv3 está bloqueado por licencia; ver
  `docs/extractores.md`).

## 5. Coste estimado

- Datos: unas 6000 imágenes, alrededor de 1,5 GB de descarga y 1 h de CPU.
- Vectores: unos 10 min.
- Entrenamiento: unos 5 min.
- 0 USD, sin GPU y sin hosts nuevos: los de Open Images ya están autorizados para F2.
