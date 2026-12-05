# Certificación de los datos de T1b (F2-T1b-D)

- **Fecha:** 2026-12-05
- **Entrega auditada:** antigravity `0fe3f2c` (`fabrica/datos/t1b-negativos/`), integrada en `axiom3/integracion`.
- **Resultado:** **certificada**, con 11 exclusiones por K3.

## Comprobaciones del evaluador

| Comprobación | Resultado |
| --- | --- |
| Contrato `fila-f1`, licencia y privacidad | 5335 filas, todas CC BY 2.0 con atribución y `apta`. Solape máximo con personas 0,097 (< 0,10). 0 intersecciones con caras, cabezas o matrículas. 0 filas del vocabulario. Solo `train` y `validation`. |
| K3 con huellas privadas (S1, S2 y S3), sobre el registro combinado T1 + T1b | 0 exactas y **11 por dHash**, todas de los negativos. Se excluyen (`fabrica/evaluacion/registro-t1b/exclusiones-k3.json`). Después, K3 en verde con 19 758 filas. |
| K2 vectorial (coseno ≥ 0,97) frente a S1 (1600), S2 (3538) y S3 (450) | **0, 0 y 0** filas afectadas, sobre las 5324 que quedan (`registro-t1b/k2.json`). |
| Reproducción independiente de los recortes | 5097/5097 originales y 5324/5324 recortes idénticos por SHA-256. 1 dHash del original distinto, con bytes idénticos (diferencia de cálculo, no de datos). 1,44 GB de red; 1092 s de CPU. |

Solo se publican recuentos e ids del carril, nunca qué elemento sellado coincidió. Las consultas quedan registradas en
`fabrica/evaluacion/accesos-sellados.jsonl`.

## Registro certificado

- Directorio: `fabrica/evaluacion/registro-t1b/`, generado con `registro_t1b.py`.
- Contenido: 19 758 filas, 17 721 imágenes de Open Images y los 718 fotogramas de CORe50.
- Reparto por rol: entrenamiento 14 222, calibración 3033 y desarrollo 2503.
- Recepción: `coordinacion/solicitudes/claude-20261205-recepcion-t1b.json` (objetivo `F2-T1`, versión 1.1.0), con
  estas huellas:
  - manifiesto `2c9bcad9…`;
  - auditoría `19eac118…`;
  - atribuciones `c7d8eb12…`.
- El único cambio respecto a las entradas es el campo `atribucion` de las filas de Open Images, que ahora nombra
  `atribuciones-t1b.jsonl`: el contrato de recepción admite un solo archivo de atribuciones.

## Siguiente paso

Codex ejecuta la corrida T1b real con `plan-f2.json` 0.4.0, ya prerregistrado en `0cf0faa`, sobre este registro. Después,
Claude revisa el candidato y hace la única consulta sellada (la 2.ª de 10 en F2).

## Nota de privacidad

Es la misma receta automática que en T1. La revisión visual por muestreo no se ha repetido. El propietario aceptó el
riesgo residual para T1 y autorizó estos datos para T1b el 2026-12-05.
