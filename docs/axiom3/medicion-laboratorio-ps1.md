# Laboratorio de movimiento actual frente a las simulaciones P-S1 (2026-12-04)

- **Nivel de evidencia:** probado con datos sintéticos (`gobernanza.md`). No hay ninguna medida en el dispositivo.
- **Qué se mide:** `src/lab/motion.ts` sin cambios (calibración plana y velocidad media con σ) sobre los 300 casos de
  `fabrica/simulaciones/`.
- **Reproducción:** `node --experimental-strip-types --no-warnings scripts/axiom3/medir-laboratorio.ts`.
- **Verdad de referencia:** la velocidad media por mínimos cuadrados de la trayectoria verdadera. Es la misma
  magnitud que estima la app.
- **Cobertura:** la fracción de medidas válidas en las que el valor real cae en ±2σ. Si σ fuera honesta, rondaría el
  95 %.

| Modelo | Casos | Sin escala | Calibración rechazada | Válidas | Cobertura ±2σ | Error relativo: mediana | Error relativo: p90 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| reposo | 50 | 5 | 1 | 44 | 0,818 | 0,018 | 0,064 |
| mru | 50 | 5 | 5 | 40 | **0,500** | 0,016 | 0,278 |
| mrua | 50 | 5 | 6 | 38 | 0,500 | 0,054 | 0,304 |
| proyectil | 50 | 5 | 5 | 8 | 0,500 | 0,101 | 0,244 |
| péndulo | 50 | 5 | 2 | 42 | 1,000 | 0,002 | 0,013 |
| caída con arrastre | 50 | 5 | 22 | 21 | 0,381 | 0,097 | 0,321 |

Además, el laboratorio se abstuvo en estos casos:

- 32 proyectiles, por durar menos de 0,7 s;
- 3 casos por detecciones que saltan, 2 de caída con arrastre y 1 de MRUA;
- 1 péndulo, por una incertidumbre mayor que la mitad de la velocidad.

## Conclusiones

1. **La incertidumbre declarada es demasiado optimista con una calibración realista.** En MRU, la cobertura es del
   50 % frente al 95 % esperado.
   - La prueba unitaria actual pasa porque supone una calibración perfecta (residuo 0).
   - El término sistemático solo usa la marca central y no propaga el error de las esquinas a la homografía.
   - **Hasta que se corrija, el ±σ del laboratorio no debe presentarse como un intervalo fiable.**
2. **La mediana del error es baja en MRU, un 1,6 %, pero la cola es larga:** el p90 llega al 28 %. Coincide con
   geometrías oblicuas y errores de esquina grandes.
3. En MRUA, proyectil y caída, la app estima una «velocidad media» de un modelo de velocidad constante. Es correcto
   como magnitud media, pero no ofrece ni la aceleración ni la selección de modelo.
4. **La abstención funciona.**
   - Sin escala no hay calibración, así que no se da ninguna cifra métrica.
   - Las calibraciones inestables y los movimientos cortos se rechazan.

Estos números son la **línea base** que debe superar P-M1, el motor de codex. Su criterio de aceptación exige una
cobertura entre 0,92 y 0,98, y estos mismos casos sirven para medirlo.
