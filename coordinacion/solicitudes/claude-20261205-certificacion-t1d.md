# Certificación de los datos de T1d (F2-T1d-D)

- **Fecha:** 2026-12-05
- **Entrega auditada:** antigravity `0b38a16` (`fabrica/datos/t1d-desconocidos/`).
- **Resultado:** **certificada** tras la corrección `97ffe7f`, con 10 exclusiones por topes y 10 por K3. K2 sin
  coincidencias y los recortes se reproducen.

## Comprobaciones del evaluador

| Comprobación | Resultado |
| --- | --- |
| Contrato `fila-f1`, licencia y privacidad | 4800 filas `desconocido` con `clase_origen` y CC BY 2.0 con atribución. `auditar_f1` en verde por separado. |
| Familias de clases (plan §2.1) | 100 / 44 / 42 clases de origen, disjuntas entre sí. 0 coincidencias de entrenamiento con los desconocidos ya certificados. 0 coincidencias de calibración con el desarrollo previo, ni al revés. 0 imágenes y 0 autores compartidos con `registro-t1b`. |
| Topes por clase de origen al juntar con T1b | 3 clases superaban 25 en calibración. Se quitan los 10 sobrantes de T1d, los últimos por id (`registro-t1d/exclusiones-topes.json`). |
| K3 con huellas privadas (S1, S2 y S3), sobre el registro combinado | 0 exactas y **10 por dHash**, todas de T1d. Se excluyen (`registro-t1d/exclusiones-k3.json`). Después, K3 en verde con 24 538 filas. |
| K2 vectorial (coseno ≥ 0,97) frente a S1 (1600), S2 (3538) y S3 (450) | **0, 0 y 0** filas afectadas, sobre las 4780 nuevas (`registro-t1d/k2.json`). |
| Reproducción independiente de los recortes | 4780/4780 recortes nuevos idénticos por SHA-256. 1 original llegó corrupto en la descarga y se repitió. |

## Corrección del auditor

`auditar_f1.py` tenía los topes anteriores a T1d para los desconocidos: 8 por clase de origen y el tope general por
clase de cada rol. Antigravity lo señaló sin tocar código ajeno a su carril. Ahora rigen los topes del plan:
- **por clase de origen:** 50 en entrenamiento y 25 en calibración y desarrollo;
- **en total por rol:** 4000, 900 y 900.

## Registro

- **Directorio y generador:** `fabrica/evaluacion/registro-t1d/`, generado con `registro_t1d.py`.
- **Tamaño:** 24 538 filas.
- **Desconocidos por rol:**
  - entrenamiento: 3394;
  - calibración: 826, de los que 137 ya estaban;
  - desarrollo: 751, de los que 54 ya estaban.
- **Recepción:** `claude-20261205-recepcion-t1d.json`, versión 1.2.0, tras la corrección.
  - manifiesto `dc0db52d…`;
  - auditoría `df63eacf…`;
  - atribuciones `55c55a7b…`.

## Nota de privacidad

Es la misma receta automática que en T1 y T1b, con más subárboles vetados: vehículo, arma y cuchillo. La revisión
visual por muestreo no se ha repetido (plan-t1d §4).

## Defecto bloqueante (2026-12-05)

- **Qué falló.** La regeneración independiente (`reconstruir_recortes.py`) se detiene en la primera fila de T1d,
  `0a41dd4e931ebad0#0`: el SHA-256 del PNG no coincide con el registro.
- **Causa, comprobada con el original oficial:**
  - el original sí coincide;
  - la receta de T1d calcula la caja en píxeles con `floor`/`ceil`;
  - la regla oficial del evaluador es `reproducir_f1.caja_px`, la misma que usó T1b;
  - en esa fila, la caja oficial `(0, 117, 601, 1023)` no reproduce el PNG y la de T1d `(…, 1024)` sí.
- **Corrección pedida a antigravity.** Recalcular los PNG con `reproducir_f1.caja_px`, con las mismas imágenes y
  cajas, y añadir al humo una comprobación de reproducción.
- **Ya en el registro.** Las exclusiones por topes y por K3 (dHash del original) no dependen del recorte.
- **Lo que cambia.** El SHA-256 de los PNG cambia, así que se repetirán K3 exacto y K2.
- **Responsabilidad.** El encargo de Claude decía «la misma receta» sin citar la función de recorte.

### Resolución (2026-12-05)

- **Qué corrigió antigravity (`97ffe7f`).** Los PNG se recalculan con `reproducir_f1.caja_px` y el orden oficial.
  Cambian 4459 de los 4800 SHA-256 de recorte y ningún otro campo: mismos ids, cajas, imágenes, dHash y
  atribuciones, comprobado por Claude.
- **Prueba nueva.** El humo regenera ahora recortes con `reconstruir_imagen`.
- **K3 repetido** con huellas sobre el registro nuevo: 0 coincidencias nuevas, en verde con 24 538 filas.
