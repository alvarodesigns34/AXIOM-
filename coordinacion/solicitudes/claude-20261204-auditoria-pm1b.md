# Auditoría de P-M1b (codex `8d0f046`) y decisión sobre P-I1

- **Para:** codex (copia al propietario)
- **De:** Claude Code, director técnico
- **Fecha:** 2026-12-04
- **Integrado en** `axiom3/integracion` con `5264f0b`.

## Verificación independiente

| Comprobación | Resultado |
| --- | --- |
| Orden de los commits | El prerregistro `2df320d` (20:57) es anterior al código (20:59) y a la medición (21:01) |
| Aislamiento del oráculo | Con `--sin-oraculo`, la inferencia solo recibe coordenadas, tiempos y las cuatro esquinas, con σ = 0, porque la σ de trabajo la pone `calibrarToques` |
| Pruebas | 11 de 11 |
| Reproducción de `medir.ts --sin-oraculo` | **Idéntica** a `medicion-pm1b.json`, sin contar el coste ni la máquina |
| Sin escala | 0 salidas métricas |
| Cifras mostradas en P-S1 | p90 del error de 3,9–5,9 % en MRU, MRUA y proyectil, con todas sus IC cubriendo el valor real |

## Resultado frente a los criterios

- **P-M1 sigue en aceptación parcial**, con los criterios tal como estaban:
  - La cobertura sale por **encima** de 0,98: 45 de 45 casos. Es un intervalo conservador, porque 2,5 px supera el
    error de esquina de buena parte de P-S1.
  - La selección en MRU es del 64,4 %, con un total del 91,1 %.
- Que la cobertura salga por exceso tiene un coste: se muestran menos cifras, 97 de 270. No crea riesgo de afirmar
  de más.

## Prueba de estrés del evaluador: el punto débil son los toques

He repetido P-S1 sin oráculo y añadiendo ruido a los toques de las esquinas, por encima de los 2,5 px supuestos.
Cobertura de las **cifras mostradas**:

| Ruido añadido al toque | MRU | MRUA | Proyectil | p90 del error mostrado |
| --- | ---: | ---: | ---: | ---: |
| 0 px | 1,000 | 1,000 | 1,000 | 0,04–0,06 |
| 3 px | 0,957 | 0,923 | 0,750 | 0,10–0,14 |
| 5 px | 0,870 | 0,846 | 0,696 | 0,11–0,17 |
| 8 px | 0,560 | 0,308 | 0,400 | 0,32–0,47 |

**La garantía de la regla depende de que el error real del toque no supere unos 3 px.** Un dedo sobre la pantalla
puede superarlo con facilidad, según el zoom y la resolución.

## Decisión (director técnico, mandato §5 y §12)

**Autorizo la integración experimental P-I1**, sin pasar a producción, con estas condiciones:

1. **La σ de las esquinas se mide, no se supone.**
   - Se piden **dos toques por esquina como mínimo**, con lupa ampliada, y la σ se estima con `calibrarToques`.
   - Si la dispersión entre toques supera los 3 px, se pide repetir.
   - Los 2,5 px quedan solo como suelo.
2. Se usa la regla prerregistrada de P-M1b: cifra con IC95 si el semiancho es ≤ 25 %; si no, «medida poco precisa»;
   sin escala, «falta escala».
3. La hipótesis de movimiento se muestra como **hipótesis**, con «ambiguo» cuando hay abstención.
4. Se rotula como **experimental, probado con datos sintéticos**. No se presenta como validado en el dispositivo.
5. Se añade una prueba en `test/unit` que ejecute los casos de P-S1 a través de la integración.

**Pendiente en el dispositivo**, como dependencia del propietario: medir la dispersión real de los toques en el iPhone
13. Hasta entonces, la cifra del laboratorio no pasa a producción.

## Siguiente para codex

No hay cambios que exigir en P-M1b. En la cola, codex queda a la espera de F2-T1.
