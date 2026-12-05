# Certificación de los datos de T1d (F2-T1d-D)

- **Fecha:** 2026-12-05
- **Entrega auditada:** antigravity `0b38a16` (`fabrica/datos/t1d-desconocidos/`).
- **Resultado:** **certificada para regenerar**, con 10 exclusiones por topes y 10 por K3. El entrenamiento espera a
  K2, la comprobación vectorial; ver abajo.

## Comprobaciones del evaluador

| Comprobación | Resultado |
| --- | --- |
| Contrato `fila-f1`, licencia y privacidad | 4800 filas `desconocido` con `clase_origen` y CC BY 2.0 con atribución. `auditar_f1` en verde por separado. |
| Familias de clases (plan §2.1) | 100 / 44 / 42 clases de origen, disjuntas entre sí. 0 coincidencias de entrenamiento con los desconocidos ya certificados. 0 coincidencias de calibración con el desarrollo previo, ni al revés. 0 imágenes y 0 autores compartidos con `registro-t1b`. |
| Topes por clase de origen al juntar con T1b | 3 clases superaban 25 en calibración. Se quitan los 10 sobrantes de T1d, los últimos por id (`registro-t1d/exclusiones-topes.json`). |
| K3 con huellas privadas (S1, S2 y S3), sobre el registro combinado | 0 exactas y **10 por dHash**, todas de T1d. Se excluyen (`registro-t1d/exclusiones-k3.json`). Después, K3 en verde con 24 538 filas. |
| K2 vectorial (coseno ≥ 0,97) | **Pendiente.** Se hará con los recortes regenerados, antes de entrenar. Si excluye filas, el registro y la recepción pasan a 1.2.1. |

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
- **Recepción:** `claude-20261205-recepcion-t1d.json`, versión 1.2.0.
  - manifiesto `65e99697…`;
  - auditoría `87cb6485…`;
  - atribuciones `55c55a7b…`.

## Nota de privacidad

Es la misma receta automática que en T1 y T1b, con más subárboles vetados: vehículo, arma y cuchillo. La revisión
visual por muestreo no se ha repetido (plan-t1d §4).
