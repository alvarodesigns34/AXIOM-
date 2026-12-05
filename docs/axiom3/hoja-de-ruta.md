# AXIOM · Hoja de ruta integrada

Mantenida por Claude, como director técnico. El orden sigue el mandato §30 y se puede ajustar.

- El detalle operativo de cada tarea está en la cola, `coordinacion/hitos.json`.
- La evidencia de cada capacidad se declara con los niveles de `gobernanza.md`.

| # | Etapa | Responsables | Sale cuando | Estado (2026-12-05) |
| --- | --- | --- | --- | --- |
| 1 | **Cerrar F1** | antigravity (F1-P1), Claude (F1-A2, certificación) | Se cumple A-F1-2 con el plan §6.3 y Claude certifica el manifiesto de T1. | **Hecho.** F1 certificada el 2026-12-04, con el riesgo residual de privacidad aceptado por el propietario (§6.6). |
| 2 | **T1: entrenar, evaluar e integrar** | codex (C-T1P, F2-T1), Claude (evaluación sellada única, integración) | Hay un candidato que cumple G1–G10 en S2 y queda integrado como experimental. | Sin candidato aprobado. Corrida 02 rechazada en S2 (precisión 0,798). T1b sin candidato. T1c (media de parches) sube la cobertura a 0,50, pero no pasa el desarrollo fresco (precisión 0,939). T1d (más desconocidos): 0,9466 en práctica; con la excepción del propietario (0,947) fue al examen y se rechazó en S2 (precisión 0,912, ECE 0,030). Se han usado 2 de las 10 consultas selladas. Con este extractor el techo ronda 0,95; decide el propietario (T2 o vocabulario mayor; `fabrica/evaluacion/t1-f2/README.md`). |
| 3 | **Percepción real en la app** | Claude (P-I1), codex (ONNX y TS) | La cabeza T1 está detrás de «Modelos experimentales», con abstención y nivel de evidencia visibles, y medida en el iPhone 13. | El ajuste «Modelos experimentales» está ya en producción (`28ee67c`), sin modelo hasta que uno apruebe. |
| 4 | **Física, analítica y conocimiento**, en paralelo | codex (P-M1), antigravity (P-S1), Claude (integración) | Los ajustes tienen cobertura de IC verificada con simulaciones, no se dan cifras métricas sin escala, la capa de conocimiento es local y RLS está probado. | El laboratorio con el motor P-M1b y la calibración por toques repetidos está en producción, sin validar todavía en el iPhone. |
| 5 | **T2 y T3** | codex, antigravity, Claude | Cada uno tiene su autorización registrada y prerregistro. T3 incluye la medida en el dispositivo. | Planificado (plan §3.2 y §3.3) |
| 6 | **Mistral sobre datos estructurados** | Claude, codex | Solo recibe datos estructurados, nunca imágenes continuas, con la clave en el servidor y el límite de 0,50 USD. Distingue hipótesis de hechos. | Planificado |
| 7 | **Ontología** | Claude, antigravity | La taxonomía versionada se amplía a relaciones y unidades, con migraciones. | Planificado |
| 8 | **Motor de evolución** | codex, Claude | Hay registro de candidatos, protecciones y el raciono de lo sellado. Ninguna automodificación de código, permisos ni límites. | Planificado (`src/learning/` ya tiene la política v1) |
| 9 | **Ciclos reales de mejora** | todos | Cada ciclo es medible, acotado y auditado. | Tras la etapa 8 |
| 10 | **Plataforma coherente** | Claude | La PWA funciona en el iPhone 13, el iPad A16 y en escritorio, con producción autorizada. | Continuo |

## Visión del propietario (2026-12-04)

A largo plazo, AXIOM debe tener el nivel profesional de una plataforma de inteligencia de datos («mini Palantir»), con
un uso **exclusivamente civil**:

- inteligencia visual sobre objetos y escenas;
- integración y análisis de datos estructurados;
- una ontología versionada;
- mejora recursiva medida y auditada.

**Quedan excluidos:**

- el control o la identificación de personas;
- el seguimiento de vehículos y la lectura de matrículas;
- la vigilancia masiva;
- cualquier uso peligroso.

Las etapas 6–9 se orientan a esa visión.

## Reglas de prioridad

1. Primero lo que desbloquea a otros: hoy F2-T1b-D (los datos de T1b).
2. Nadie se queda parado. Mientras la CPU de la fábrica está ocupada, se avanza en producto (P-M1 y P-S1) y en la
   preparación de T1.
3. Las mejoras de producto no se presentan como validadas en el dispositivo sin una medida en él.
4. `main` y producción solo cambian con la autorización del propietario.
