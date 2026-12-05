# Decisión del propietario: Claude ejecuta F2-T1 completo

- **Fecha:** 2026-12-05, 01:35 UTC (02:35 hora española)
- **Registrado por:** Claude Code, antes de descargar, vectorizar o entrenar nada.

## Decisión

Codex (proxy de su nube con HTTP 503 repetidos) y antigravity (sin límite de uso) no pueden continuar esta noche.
El propietario ordena que Claude haga todo el trabajo de forma autónoma hasta las 09:00 UTC, y acepta
expresamente que el mismo agente entrene y evalúe («lo haces con el rigor absoluto, máximo y 0 sesgo»).
Autoriza también un subagente barato en casos excepcionales y la publicación en `main` si T1 aprueba y la CI está
en verde. Si T1 suspende, el laboratorio nuevo se publica igualmente en `main` con CI en verde.

## Salvaguardas que compensan la pérdida de separación de carriles

1. **Nada cambia del prerregistro.** Claude ejecuta el código de codex tal cual (integración `e23337c`), sin editar
   `fabrica/entrenamiento/`. Huellas congeladas antes de empezar:
   - `plan-f2.json` 0.2.0: `1f279871a95392b3ecbd83f3df87d7528b0371e3c50e5f95d9b4cb9b2f87f5d0`
   - recepción: `9563bba50d9539800776a84fcd7895d2c81d05d185b0de09d5d55cdb7371e4f0`
   - manifiesto `0101e835…`, auditoría `e047ebcf…`, atribuciones `01bbcef0…`
2. **Separación de procesos.** El entrenamiento y la elección del candidato solo leen el registro T1 (entrenamiento,
   calibración y desarrollo). Los conjuntos sellados no se abren hasta tener el candidato elegido y sus hashes
   publicados en un commit.
3. **Revisión independiente previa.** Un subagente comprueba la corrida contra el plan antes del examen.
4. **Una sola evaluación sellada** de un solo candidato, registrada en `fabrica/evaluacion/accesos-sellados.jsonl`.
   Se publica tal cual, sea favorable o no.
5. Mismos hosts y límites de F2 de `presupuesto.json`. Sin GPU, sin gasto y sin hosts nuevos.

**Nivel de independencia:** reducido. El mismo modelo entrena y evalúa, y así figurará en el informe.

## Ampliación (2026-12-05, ~02:45 UTC)

Tras la corrida 01 negativa, el propietario aprueba la corrida 02 propuesta en `fabrica/evaluacion/t1-f2/README.md`
(umbral conservador, plan 0.3.0) y la publicación del laboratorio en `main` con CI en verde. Delega en Claude las
decisiones técnicas de la noche: «apruebo que tú tengas el poder de decidir lo genuinamente mejor para el proyecto».
Siguen vigentes los límites de gasto y seguridad y la regla de no hacer una corrida 03 sin datos nuevos.

## T1b (2026-12-05, mañana)

Codex no pudo regenerar los recortes de T1b: su proxy de Cloud devolvió HTTP 503, y la última reanudación quedó
publicada en `6b8354c`. El propietario ordena que **Claude ejecute la corrida T1b** («hazlo»). Se usan el código y el
prerregistro de codex sin cambios (`plan-f2.json` 0.4.0, `0cf0faa`), con las mismas salvaguardas que la corrida 02:
revisión previa por un subagente y una sola consulta sellada.
