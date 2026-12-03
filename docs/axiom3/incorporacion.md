# Cómo incorporar a Google Antigravity y a ChatGPT Codex

Guía para el propietario. Cada agente trabaja en su propia rama del repositorio
`alvarodesigns34/AXIOM-` y solo puede cambiar sus carpetas. Claude Code revisa e integra sus entregas.

| Agente | Rama | Rol |
| --- | --- | --- |
| Claude Code | `axiom3/claude` → integra en `axiom3/integracion` | Arquitecto, integrador y evaluador |
| Google Antigravity | `axiom3/antigravity` | Fábrica de datos |
| ChatGPT Codex | `axiom3/codex` | Fábrica de modelos |
| — | `main` | AXIOM 2.0 en producción. **Ningún agente la toca.** |

Los tres agentes leen el archivo `AGENTS.md` de la raíz. Codex lo usa de forma nativa, y la documentación de
Antigravity lo admite como reglas del espacio de trabajo. Aun así, conviene pegar el mensaje inicial de abajo
en la primera conversación con cada uno.

## Google Antigravity (en tu ordenador)

1. Abre Antigravity con tu cuenta y **no actives ningún plan de pago**.
2. En una terminal de tu ordenador, descarga el repositorio en la rama del agente:
   ```sh
   git clone https://github.com/alvarodesigns34/AXIOM-.git axiom-antigravity
   cd axiom-antigravity
   git checkout axiom3/antigravity
   ```
   Usa una carpeta exclusiva para este agente. Para hacer push usará tus credenciales de GitHub de ese
   ordenador.
3. Abre esa carpeta como espacio de trabajo en Antigravity.
4. Si tu versión lo permite, configura que te pida confirmación antes de ejecutar comandos de terminal.
5. Pega este mensaje inicial:

```text
Eres el agente de la FÁBRICA DE DATOS de AXIOM 3.0. Trabajas solo en la rama axiom3/antigravity
de este repositorio y solo puedes modificar las rutas que te asigna AGENTS.md. Antes de nada:
1) lee AGENTS.md, docs/axiom3/especificacion.md y coordinacion/estado/antigravity.md;
2) ejecuta: git fetch origin && git merge --no-edit origin/axiom3/integracion && node scripts/axiom3/validar.mjs
Después trabaja en los encargos F0 (A1 a A6) en ese orden. Reglas clave: fase F0 (sin descargas
masivas ni entrenamiento), cero gasto, licencias leídas en la fuente primaria, nada de personas
ni datos personales, sin binarios ni secretos en git, nunca push a main ni a axiom3/integracion.
Anota tu progreso y tus entregas en coordinacion/estado/antigravity.md, valida con
node scripts/axiom3/validar.mjs y haz push a origin axiom3/antigravity. Responde en español.
```

### Antigravity Cloud (alternativa a la sesión local)

1. **Repositorio y rama.** Conecta el repositorio `alvarodesigns34/AXIOM-` y elige **`axiom3/antigravity`**
   como rama de trabajo. Si la herramienta abre una PR, su destino debe ser `axiom3/antigravity`.
2. **Red.** Si el entorno lo pide, permite solo estos destinos:
   - `bias.csr.unibo.it`, para CORe50 (el servidor oficial solo ofrece HTTP; la integridad se comprueba con
     SHA-256);
   - `storage.googleapis.com`, para Open Images;
   - PyPI y npm;
   - las webs oficiales de las licencias.

   No abras la red completa ni añadas claves.
3. **Mensaje inicial.** Pega el mensaje de abajo y añade: «Sigue el orden de
   `coordinacion/solicitudes/claude-20261203-antigravity-cloud.md`; empieza por A0 (paquete CORe50 para T1)».

## ChatGPT Codex

### Opción A: Codex en la nube (chatgpt.com/codex)

1. Conecta tu cuenta de GitHub y elige el repositorio `alvarodesigns34/AXIOM-`.
2. Al crear la tarea, elige **`axiom3/codex`** como rama de partida.
3. Si Codex propone abrir una PR, su rama de destino debe ser **`axiom3/codex`**, nunca `main`. Revísala y
   fusiónala tú en `axiom3/codex`. La CI de coordinación comprueba que solo toca sus rutas.
4. Acceso a internet:
   - Para F0 basta con los paquetes de Python.
   - El encargo C2 necesita descargar los pesos oficiales de DINOv2. Si tu entorno lo pide, permite solo los
     dominios necesarios, como `huggingface.co` y los de PyPI, y no la red completa.
   - No añadas claves ni tokens al entorno.

### Opción B: Codex CLI en tu ordenador

```sh
git clone https://github.com/alvarodesigns34/AXIOM-.git axiom-codex
cd axiom-codex
git checkout axiom3/codex
```

Abre Codex en esa carpeta. Usa una carpeta distinta de la de Antigravity.

### Mensaje inicial (para cualquiera de las dos opciones)

```text
Eres el agente de la FÁBRICA DE MODELOS de AXIOM 3.0. Trabajas solo en la rama axiom3/codex de
este repositorio y solo puedes modificar las rutas que te asigna AGENTS.md. Antes de nada:
1) lee AGENTS.md, docs/axiom3/especificacion.md y coordinacion/estado/codex.md;
2) ejecuta: git fetch origin && git merge --no-edit origin/axiom3/integracion && node scripts/axiom3/validar.mjs
Después trabaja en los encargos F0 (C1 a C5) en ese orden. Reglas clave: fase F0 (sin entrenamientos
largos ni GPU; máximo 15 minutos de CPU por prueba), cero gasto, solo datos y modelos con licencia
verificada en el registro, nunca las sesiones 3, 7, 10 y 11 de CORe50 ni nada sellado, sin binarios ni
secretos en git, nunca push ni PR a main o axiom3/integracion. Anota tu progreso y tus entregas en
coordinacion/estado/codex.md, valida con node scripts/axiom3/validar.mjs y haz push a axiom3/codex
(o abre la PR hacia axiom3/codex). Responde en español.
```

## Cómo se trabaja a partir de aquí

1. Cada agente avanza en su rama y anota sus entregas en `coordinacion/estado/<agente>.md`, en la sección
   «Listo para integrar».
2. Cuando quieras integrar, dime en esta conversación, o en otra de Claude Code sobre este repositorio:
   **«Integra las entregas de AXIOM 3.0»**. Claude revisará cada entrega:
   - CI verde;
   - rutas, licencias y contratos;
   - reproducción de la prueba de humo.
   Después la fusionará en `axiom3/integracion` y dejará el resultado en `coordinacion/estado/claude.md`.
3. Para pasar de fase (F1: piloto de datos; F2: entrenamiento) hace falta que **tú** lo autorices.
   Claude lo reflejará en `coordinacion/presupuesto.json`; mientras tanto, los agentes no pueden empezar.
4. Nada llega a `main`, es decir, a la app publicada, sin tu autorización expresa.

## Si un agente se sale de su carril

La CI de coordinación (`.github/workflows/axiom3.yml`) marca el push en rojo e indica qué archivos están fuera
de sus rutas. Claude no integra nada en rojo.

La CI avisa, pero no impide el push a una rama. Para que GitHub lo impida de verdad, puedes proteger `main` y
`axiom3/integracion` en GitHub › Settings › Branches.
