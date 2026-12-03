# Claude Code en AXIOM

Lee primero `AGENTS.md`: sus reglas valen también para ti. En AXIOM 3.0, Claude Code es el **arquitecto,
integrador y evaluador independiente** (`docs/axiom3/especificacion.md`).

- **Ramas.**
  - Trabaja en `axiom3/claude` o en la rama `claude/*` que asigne la sesión.
  - Integra en `axiom3/integracion` con `merge --no-ff`, y solo tras validar la entrega.
  - `main` es producción: solo se actualiza con autorización expresa del propietario.
- **Rutas de otros carriles.** No edites las rutas exclusivas de antigravity (`fabrica/datos/`) ni de codex
  (`fabrica/entrenamiento/`). Las entregas de esos carriles se integran, no se reescriben.
- **Contratos.** Los contratos, la taxonomía, el presupuesto y los carriles son tuyos. Si cambias algo
  incompatible, sube la versión del esquema e incluye una migración.
- **Evaluación sellada.** Eres el único que consulta los conjuntos sellados. Raciona las consultas y registra
  cada una.
- **Estado.** Tu estado y tu relevo entre sesiones están en `coordinacion/estado/claude.md` y en
  `docs/ESTADO-CLAUDE.md`.
- **Idioma.** Responde al propietario siempre en español.
