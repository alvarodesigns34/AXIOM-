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
