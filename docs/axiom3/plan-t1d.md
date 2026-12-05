# Plan T1d: enseñar a la cabeza a callarse ante objetos que no son de ninguna clase

- **Estado:** prerregistrado el 2026-12-05, antes de fabricar datos o entrenar.
- **Autorización:** el propietario eligió esta opción («1») tras T1c-01.
- **Origen:** T1c-01 (`fabrica/evaluacion/t1-f2/README.md`).

## 1. Por qué

- **Lo que dejó T1c-01.** Con la media de parches, la cabeza cubre la mitad de los objetos de su vocabulario y ya no
  nombra los de otras clases de la taxonomía: 0 de 887.
- **Lo que falla.** En desarrollo fresco, la precisión es 0,939 frente al 0,95 exigido. La causa son sobre todo
  2 de los 54 **desconocidos**, objetos que no son de ninguna clase de la taxonomía.
- **Dos carencias de los datos.**
  - **Entrenamiento:** la cabeza nunca vio un desconocido durante el ajuste. Solo los ve la calibración, 137 recortes.
  - **Desarrollo:** solo hay 54 desconocidos. Con la mezcla 35/49/16, cada uno pesa unas 13 veces más que un objeto
    del vocabulario, así que la medida es muy ruidosa.

## 2. Cambios (todos antes de ver datos nuevos)

### 2.1 Datos nuevos: desconocidos de Open Images (carril de datos, antigravity)

- **Qué entra.** Recortes de Open Images V7, solo de `train` y `validation`, de clases cuyo MID cumpla tres
  condiciones:
  - no se mapea a la taxonomía 1.0.0 (`coordinacion/taxonomia/objetos.json`);
  - no es antecesor ni descendiente, en `bbox_labels_600_hierarchy.json`, de ningún MID mapeado. Así se evita que,
    por ejemplo, «Furniture» contenga sillas;
  - no pertenece a los subárboles sensibles: persona, partes del cuerpo, cara, cabeza, ropa y accesorios de moda, y
    matrícula.
- **Tres familias de clases disjuntas.** Cada clase de origen va a **un solo** rol:

  | Rol | Clases | Máximo por clase | Total |
  | --- | ---: | ---: | ---: |
  | Entrenamiento | ≥ 80 | 50 | 2500–4000 |
  | Calibración | ≥ 30 | 25 | 600–750 |
  | Desarrollo | ≥ 30 | 25 | 600–750 |

  - Las clases de entrenamiento no coinciden con ninguna clase de origen de los desconocidos ya certificados en
    calibración y desarrollo.
  - Las nuevas de calibración no coinciden con las de desarrollo ya certificadas, y al revés.
  - **Motivo:** el umbral y el desarrollo deben medirse con desconocidos que la cabeza **nunca vio**, igual que
    ocurrirá en S2 y en la calle.
- **Mismas garantías que F1 y T1b:**
  - licencia CC BY 2.0 imagen a imagen, con atribución;
  - `Rotation == 0`, `IsGroupOf == 0`, `IsDepiction == 0` y cajas `xclick`;
  - filtro de privacidad por cajas oficiales: solape con persona < 0,10 y 0 intersecciones con cara, cabeza o
    matrícula;
  - particiones `particiones_f1.py` v2.0 por autor, con 0 imágenes, autores ni dHash compartidos con
    `registro-t1b`.
- **Auditoría de Claude.** K2 y K3 frente a S1, S2 y S3 con huellas privadas. Se excluye cualquier coincidencia.

### 2.2 Método (plan `plan-f2.json` 0.7.0; código ya preparado)

- **Desconocidos en la pérdida.** Los desconocidos de entrenamiento entran en la pérdida de negativos del lineal
  (`negativos_desconocidos: true`). Cada clase de origen cuenta como una clase en el equilibrado, junto a las 61 clases
  fuera del vocabulario. El peso total de la pérdida no cambia.
- **Sin clase «otro».** El contrato `cabeza` no cambia.
- **Igual que T1c:**
  - la representación (media de parches);
  - criterios T1 v2, las 5 semillas y las 13 configuraciones;
  - la mezcla 35/49/16, la calibración ponderada, el umbral con Wilson y la regla de elección.
- **Contrato de filas, cambio compatible.** `auditar_f1.py` y `paquetes.py` admiten desconocidos de Open Images en
  entrenamiento. Solo sirven como negativos: ningún método los aprende como clase.

## 3. Cómo se decide (fijado ahora)

1. **Filtro interno.** Las 5 semillas deben pasar en calibración cruzada, como siempre.
2. **Desarrollo fresco.** Se mide **una vez** con el JSON exportado, sobre el desarrollo ampliado. Si no pasa los
   criterios T1 v2, el resultado es **negativo**: no se consulta S2 y no hay otra vuelta.
3. **Revisión.** Si pasa, un subagente revisa el candidato.
4. **Examen.** Después se hace **una** consulta sellada a S2, la 2.ª de 10 en F2, con los vectores media ya calculados
   según el protocolo. Se decide con `decidir.py --tarea t1`.
5. **Publicación.** Si aprueba, se publica como experimental, con la autorización del propietario ya dada. Si
   suspende, se publica el negativo.

## 4. Riesgos y límites (declarados)

- **Desarrollo ya visto.** Las partes de vocabulario y fuera de vocabulario del desarrollo se han medido en corridas
  anteriores. Solo los desconocidos nuevos son frescos. La garantía real es S2.
- **Familias distintas a las de S2.** Los desconocidos de S2 pueden ser de clases distintas. El diseño con familias
  disjuntas lo mide de forma conservadora, pero no lo elimina.
- **Privacidad.** Hay más clases y más escenas. Se aplican la misma receta automática y la misma nota de privacidad
  que en T1b: no hay revisión visual por muestreo salvo que el propietario la pida.
- **Si T1d falla,** con este extractor no quedan más vueltas razonables. Lo siguiente sería un extractor mayor o
  adaptado (T2), que decide el propietario.

## 5. Coste estimado

| Partida | Estimación |
| --- | --- |
| Datos | ~4000–5500 imágenes, ~1,5 GB de descarga y ~1 h de CPU en antigravity |
| Vectores | ~25 min |
| Entrenamiento | < 1 min |
| Gasto y medios | 0 USD, sin GPU y sin hosts nuevos (los de Open Images ya están autorizados en F2 para antigravity) |
