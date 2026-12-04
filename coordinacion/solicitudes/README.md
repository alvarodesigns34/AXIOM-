# Solicitudes entre carriles

Cada petición es un **archivo nuevo** (nunca se editan los de otro carril), con nombre
`<agente>-AAAAMMDD-<tema>.md`, donde `<agente>` es quien pide. Formato:

```markdown
# <tema>
- Para: claude | antigravity | codex
- Qué: …
- Por qué: …
- Bloquea: … (o «nada»)
```

El destinatario responde en su archivo `coordinacion/estado/<agente>.md` (o, el integrador, cambiando el
contrato correspondiente). Los cambios de contratos, taxonomía, presupuesto o carriles solo los hace el
integrador (claude).

## Tablero e hitos

Antes de empezar una sesión, cada carril mira qué le toca:

```sh
git fetch origin && node scripts/axiom3/tablero.mjs --carril <agente>
```

El tablero lee `coordinacion/hitos.json` y `coordinacion/presupuesto.json`. Muestra:

- la fase actual y las autorizaciones efectivas;
- los hitos abiertos del carril y si están listos o bloqueados (y por qué);
- los defectos bloqueantes, los criterios de aceptación y las condiciones de parada;
- los commits «Entrega <id>: …» de la rama del carril que aún no están integrados.

**Estados de un hito.** El registro distingue las entregas publicadas, auditadas e integradas:

- `pendiente` → `en_curso` → `publicada`
- de `publicada` se pasa a `cambios_solicitados` o a `auditada`
- de `auditada` se pasa a `integrada`
- en cualquier momento, `descartada`

**Quién hace qué.**

- **Carriles.** Anuncian sus entregas con un commit cuyo asunto empieza por «Entrega <id>:».
- **Integrador.** Es el único que mantiene `hitos.json`.

**Qué rechaza `validar.mjs` (en CI):**

- un estado sin su evidencia: un commit publicado, la auditoría, los defectos o un commit integrado en la historia;
- dependencias inexistentes, en ciclo, de una fase posterior o sin integrar;
- trabajo en una fase no autorizada;
- una autorización condicionada activada sin sus hitos integrados;
- referencias a contratos obsoletos.
