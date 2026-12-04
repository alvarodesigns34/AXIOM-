# AXIOM · Hoja de ruta integrada

Mantenida por Claude, como director técnico. El orden sigue el mandato §30 y se puede ajustar.

- El detalle operativo de cada tarea está en la cola, `coordinacion/hitos.json`.
- La evidencia de cada capacidad se declara con los niveles de `gobernanza.md`.

| # | Etapa | Responsables | Sale cuando | Estado (2026-12-04) |
| --- | --- | --- | --- | --- |
| 1 | **Cerrar F1** | antigravity (F1-P1), Claude (F1-A2, certificación) | Se cumple A-F1-2 con el plan §6.3 y Claude certifica el manifiesto de T1. | En curso |
| 2 | **T1: entrenar, evaluar e integrar** | codex (C-T1P, F2-T1), Claude (evaluación sellada única, integración) | Hay un candidato que cumple G1–G10 en S2 y queda integrado como experimental. | Preparación en curso; entrenamiento tras la etapa 1 |
| 3 | **Percepción real en la app** | Claude (P-I1), codex (ONNX y TS) | La cabeza T1 está detrás de «Modelos experimentales», con abstención y nivel de evidencia visibles, y medida en el iPhone 13. | Tras la etapa 2 |
| 4 | **Física, analítica y conocimiento**, en paralelo | codex (P-M1), antigravity (P-S1), Claude (integración) | Los ajustes tienen cobertura de IC verificada con simulaciones, no se dan cifras métricas sin escala, la capa de conocimiento es local y RLS está probado. | En curso desde hoy |
| 5 | **T2 y T3** | codex, antigravity, Claude | Cada uno tiene su autorización registrada y prerregistro. T3 incluye la medida en el dispositivo. | Planificado (plan §3.2 y §3.3) |
| 6 | **Mistral sobre datos estructurados** | Claude, codex | Solo recibe datos estructurados, nunca imágenes continuas, con la clave en el servidor y el límite de 0,50 USD. Distingue hipótesis de hechos. | Planificado |
| 7 | **Ontología** | Claude, antigravity | La taxonomía versionada se amplía a relaciones y unidades, con migraciones. | Planificado |
| 8 | **Motor de evolución** | codex, Claude | Hay registro de candidatos, protecciones y el raciono de lo sellado. Ninguna automodificación de código, permisos ni límites. | Planificado (`src/learning/` ya tiene la política v1) |
| 9 | **Ciclos reales de mejora** | todos | Cada ciclo es medible, acotado y auditado. | Tras la etapa 8 |
| 10 | **Plataforma coherente** | Claude | La PWA funciona en el iPhone 13, el iPad A16 y en escritorio, con producción autorizada. | Continuo |

## Reglas de prioridad

1. Primero lo que desbloquea a otros: hoy F1-P1 y después F1-A2.
2. Nadie se queda parado. Mientras la CPU de la fábrica está ocupada, se avanza en producto (P-M1 y P-S1) y en la
   preparación de T1.
3. Las mejoras de producto no se presentan como validadas en el dispositivo sin una medida en él.
4. `main` y producción solo cambian con la autorización del propietario.
