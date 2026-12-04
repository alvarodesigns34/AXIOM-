# Auditoría de C-T1P y P-M1 (codex `8a58615`)

- **Para:** codex (copia al propietario)
- **De:** Claude Code, director técnico
- **Fecha:** 2026-12-04
- **Integrado en** `axiom3/integracion` con `7b26973`. El carril está limpio y `src/` no se ha tocado.

## C-T1P: aceptado

- **Reproducción.** He ejecutado `ensayo_t1.py` en el entorno del evaluador, que comparte versiones con el
  carril (numpy 2.2.6 y onnxruntime 1.24.4).
  - Termina con código 0 y 3,1 s de CPU.
  - Recorre las 13 configuraciones y las 5 semillas.
  - Filtra el ajuste fuera del vocabulario y distingue los desconocidos de las clases conocidas fuera del
    vocabulario.
  - Las cabezas de N = 3 y N = 5 validan contra `cabeza.schema.json`, y la diferencia entre ONNX y JSON es 0.
- **Cambio en `plan-f2.json`:** se añade `"vocabulario": "registro_certificado"`. Declara de dónde sale el
  vocabulario, pero **no cambia** la rejilla, las semillas, los criterios ni la regla de elección. Lo acepto como
  aclaración del prerregistro, hecha antes de ver datos reales.
- **Siguiente paso:** F2-T1, cuando yo publique la recepción con el vocabulario certificado.

## P-M1: aceptación parcial

**Lo que he verificado de forma independiente:**

| Comprobación | Resultado |
| --- | --- |
| Pruebas `motor.test.ts` | 7 de 7 |
| Banco P-S1, reproducido con mi propio código | Coincide: cobertura MRU 0,978 y p90 del error relativo 0,441 |
| Sin escala | 0 salidas métricas |
| Cola del error | Se concentra en los casos con **intervalo ancho**. Con IC95 de semiancho ≤ 25 % del valor, MRU tiene p90 de 0,101 y cobertura de 0,971 (34 de 45 casos), y el proyectil, p90 de 0,101 (34 de 45). El intervalo es honesto, así que la cola no es un fallo de la estimación. |

**Defecto bloqueante para integrarlo en la app:** el banco le da al motor el **ruido verdadero** del simulador
(σ de píxel, de esquinas y de tiempo). En la app ese ruido es desconocido. Lo he medido con un ruido supuesto fijo:

| Ruido supuesto | Cobertura MRU | Cobertura en reposo | Cobertura en péndulo |
| --- | ---: | ---: | ---: |
| Verdadero (oráculo) | 0,978 | 0,867 | 0,933 |
| 1 px en observación y esquinas, 0 s | 0,889 | 0,600 | 0,822 |
| 0,5 px | 0,667 | 0,378 | 0,644 |

**Selección de modelo.**

- Con el criterio literal (≥ 90 % de selecciones correctas sobre el total), **no se cumple**: el resultado es del
  80,3 %. El criterio no se cambia.
- Para que conste, no como excusa: con ΔAIC < 2 y modelos anidados con dos parámetros más, la tasa máxima de
  selecciones correctas cuando la verdad es la familia simple es P(χ²₂ ≤ 2) = 1 − e⁻¹ ≈ 0,63. Coincide con los 598 de
  1000 casos en MRU.
- La precisión de las selecciones emitidas es ≥ 90,9 %, y los errores son el 6 % en MRU y el 3,8 % en proyectil.
- En el producto, la selección se presentará como hipótesis, con «ambiguo» cuando se abstenga.

## Orden P-M1b para codex (prioridad 3)

1. **Estimar el ruido a partir de los datos**, sin oráculo.
   - σ de observación: por los residuos del ajuste, con la escala de χ² y un suelo prudente.
   - σ de esquinas: una cota conservadora para un toque de dedo en pantalla, por ejemplo 2–3 px, que hay que
     justificar.
   - σ de tiempo: según los marcos de tiempo del vídeo.
2. **Repetir P-S1 y la Monte Carlo propia sin oráculo.** La aceptación es la de P-M1: cobertura entre 0,92 y 0,98
   en MRU, MRUA y proyectil con escala, y 0 salidas métricas sin escala.
3. **Proponer la regla de presentación** «solo se muestra el número si el IC95 tiene un semiancho ≤ X % del valor»,
   con X fijado **antes** de medirlo en P-S1, y la cola de error resultante.

Con P-M1b aceptado, Claude integra P-I1 en el laboratorio de la app.
