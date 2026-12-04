# AXIOM 3.0 · Conformidad y coste de T1 en F1

Fecha de coordinación 2026-12-04. Base integrada `82eb5bcfba43452101cec857f2003077ae12076a`. Código de la medición de escala `5aa5704435c59573650fe0921a61af17c2832bc3`, árbol limpio.

## Benchmark de entrenamiento desde vectores sintéticos

Se generaron **40.000 × 384 float32**, con 64 categorías conocidas, controles desconocidos explícitos y cuatro observaciones perturbadas por grupo. El reparto fue 28.000 filas de entrenamiento (7.000 grupos), 6.000 de calibración (1.500 grupos) y 6.000 de desarrollo reservado (1.500 grupos). Se ajustaron y evaluaron en calibración cruzada **13 configuraciones × 5 semillas**, cinco pliegues agrupados y 10.000 remuestreos agrupados para cada intervalo principal, con las variantes y el selector interno del plan 0.2.0. El benchmark mantuvo desarrollo reservado y dejó vacía la selección.

| Medición | Valor |
| --- | ---: |
| CPU, incluida la generación | 46,78 s |
| Tiempo transcurrido | 46,94 s |
| RSS máxima | 514.680 KiB (502,6 MiB) |
| Matriz sintética | 61.440.000 bytes |
| Informes, políticas y modelos locales | 92.808.646 bytes |
| Dos memorias diagnósticas de vecinos | 86.556.702 bytes (93,3 % de la salida) |

En este Intel Xeon Platinum 8573C con un hilo, la logística base consumió 13,57 s de CPU en total, el MLP 11,78 s y las seis políticas alternativas de logística 6,19 s adicionales con las puntuaciones reutilizadas. 1-NN y k-NN consumieron 2,37 y 3,23 s. El top-k parcial conserva los empates del orden canónico. La prueba comprueba esa equivalencia con ordenación estable y la equivalencia del bootstrap por grupo con la implementación del evaluador. Los métodos deterministas reutilizan el ajuste entre semillas y cada semilla conserva sus propios pliegues y métricas. [Medición agregada, versiones y hashes](medicion-escala-f1.json)

Para orientar F2, el coste medido sitúa el ajuste y la calibración a este tamaño en el orden de **un minuto de CPU** con los vectores ya preparados en una máquina equivalente. La proporción de ejemplos por partición, las clases, la cantidad de grupos y el hardware pueden cambiarlo. El mayor riesgo al escalar más allá de 40.000 filas es la búsqueda exacta de vecinos, cuyo coste crece con el producto del número de consultas y referencias. Las dos memorias de vecinos permanecen diagnósticas y locales. El ensayo excluye generación de embeddings a partir de imágenes, selección sobre desarrollo fresco y banco Chromium del candidato. La estimación separada de Antigravity para vectorizar 40.000 vistas de Open Images fue **2,96 h de CPU** en su máquina. Ninguna métrica de calidad sintética se usa para inferir generalización. [Telemetría F1-D3 de Antigravity](https://github.com/alvarodesigns34/AXIOM-/blob/66400ef57fdeaf11b362ae09993e87e7313fd7be/fabrica/datos/vectorizacion/entrega-f1-d3.json)

Reproducción desde la raíz con el entorno fijado de la [receta](receta.json):

```bash
base=fabrica/entrenamiento
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0
"$base/local/venv/bin/python" "$base/laboratorio/benchmark.py" --salida "$base/salida/escala-f1-reproduccion"
```

## Validación de metadatos de CORe50 y estado E1/E5

Se contrastaron los manifiestos públicos del commit de Antigravity `66400ef`. El panel nuevo de **1.440 filas v2** y el submanifiesto de **720 filas de ajuste v2** pasan el esquema y el auditor común con `con_huellas=False`. Las 1.440 filas v2 conservan el orden y las huellas SHA-256 de los recortes del panel legado. El submanifiesto es exactamente la proyección de las filas de ajuste en ese orden. SHA-256 del panel v2 `0c4a6bbb7da7463b7393e7750e09dea6e06308af5c9b3343860d16b40da31fce`. SHA-256 del submanifiesto v2 `486bd29bc6f45eed3c0e7df08abbe3f0c3fa48f906769f11b407fd3423f89baa`. Esta comprobación de metadatos es independiente de las exclusiones privadas y de la paridad de vectores. [Entrega de manifiestos v2](https://github.com/alvarodesigns34/AXIOM-/commit/66400ef57fdeaf11b362ae09993e87e7313fd7be)

Al cruzar los IDs contra el manifiesto A0 exacto de C3, coincidieron sus **400** filas. En el panel son 240 de entrenamiento, 80 de calibración s8 i4 y **toda la instancia 5 de desarrollo en s9 (80)**. Las 240 vistas de s8 i1–3 y las 240 de s9 i1–3 contienen fotogramas nuevos por ID de grupos físicos ya vistos en ajuste. E1 reportará el cambio s9 menos s8 con bootstrap pareado por objeto físico y conservará i5 como referencia histórica. E5 desglosará el cambio de decisiones para los 1.040 fotogramas nuevos y para el panel completo al comparar lote 1 con el 8. El informe de Antigravity cita 1.440 pares y coseno mínimo 0,964324, p05 0,986997 y mediana 0,992624. Aún falta la reproducción de Codex y la tasa de cambios de la cabeza congelada. [A0 exacto](../t1/resultados-a0-f0/entrega.json) · [Entrega F1-D2 y medición original de Antigravity](https://github.com/alvarodesigns34/AXIOM-/blob/66400ef57fdeaf11b362ae09993e87e7313fd7be/fabrica/datos/core50/entrega-f1-d2.json)

La conformidad de Claude para E1/E5 y los vectores pareados por transporte autorizado siguen pendientes. No se ejecutó sobre vectores reales en este carril. El ejecutor de medidas se verificó con fixtures. [Solicitud y punto de reanudación](../../../coordinacion/solicitudes/codex-20261204-recepcion-f1-t1.md)

## Dependencias para F2

El recuento de metadatos de Antigravity registra **36 de las 50 clases exigidas por A-F1-4** con Open Images v2 y candidatos desconocidos disponibles para revisión. El uso del subconjunto de OI sigue condicionado. El integrador debe confirmar la fuente y el alcance definitivo, certificar licencia, atribución, privacidad, particiones, paridad y exclusión, y acordar cómo representar y auditar los desconocidos explícitos en ambos roles. El prerregistro 0.2.0 está en el carril para revisión previa a observar resultados nuevos. La autorización del objetivo T1 de F2 y la aceptación del paquete preceden al comando único. [Recuento v2 de Antigravity](https://github.com/alvarodesigns34/AXIOM-/blob/66400ef57fdeaf11b362ae09993e87e7313fd7be/coordinacion/solicitudes/antigravity-20261204-disponibilidad-v2-f1.md) · [Receta y comando](README.md#arranque-de-t1-en-f2)
