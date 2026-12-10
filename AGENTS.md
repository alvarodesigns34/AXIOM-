# Instrucciones para agentes · AXIOM

> **Aviso de estado vigente (actualizado a 2026-12-08):**
> Este archivo recoge tanto las reglas originales de la fábrica multiagente AXIOM 3.0 como las actualizaciones posteriores aprobadas por el propietario.
> 1. **Fases 1 y 2 integradas en `main` (Etapas 1–16):** AXIOM ya incluye la plataforma experimental completa (`src/intelligence/`, `InvestigateSheet`, informes IA con `mistral-large-4-0`, grafo ontológico, motor visual dual `T4 v3` + `SigLIP 2 Q4` vía Cloudflare Edge y estética Apple claro) publicada en `main` (`https://alvarodesigns34.github.io/AXIOM-/`). Ver [docs/ESTADO-CLAUDE.md](docs/ESTADO-CLAUDE.md) y [docs/axiom3/hoja-de-ruta.md](docs/axiom3/hoja-de-ruta.md).
> 2. **Gobierno actual:** Tras la Fase 2 autónoma de Antigravity (2026-12-06/07/08), **Claude Code** asume la continuidad sobre `main` desde la Etapa 16 (2026-12-08), por mandato del propietario.
> 3. **Presupuesto vigente:** El tope acumulado de Mistral es **2,241184 USD**: los 0,491184 USD gastados antes del 2026-12-09 más los 1,75 USD que el propietario autorizó ese día (`coordinacion/presupuesto.json`). La fábrica tiene un tope propio de **1,948245 USD**. Ni recargas, ni compras, ni suscripciones. Cualquier otro servicio sigue estrictamente a **0,00 USD**.
> 4. **Reglas de carril en CI:** El workflow `.github/workflows/axiom3.yml` solo restringe rutas en ramas `axiom3/*`, `codex/*` o `antigravity/*`. En `main` o ramas `claude/*`, `.github/workflows/axiom.yml` exige `typecheck`, `npm test`, `legacy/v03/test/*.test.js` y `npm run test:e2e`, además de `node scripts/axiom3/validar.mjs`.

Escribe siempre en **español**: código, comentarios, interfaz, documentación y mensajes de commit (salvo citas literales de licencias o IDs técnicos externos).

---

## 1. Contexto de ramas y arquitectura de coordinación

El repositorio conserva la infraestructura de coordinación de AXIOM 3.0 en `coordinacion/` (esquemas JSON, taxonomía `objetos.json`, registro de modelos/datos y presupuesto) y la batería de validación `node scripts/axiom3/validar.mjs`, que sigue verificándose antes de cualquier push.

- Si trabajas como **integrador / agente único en `main`** (o en rama `claude/<tema>` para PR hacia `main`): puedes modificar código de app (`src/`), pruebas (`test/`), servidor (`supabase/`), borde (`cloudflare/`), documentación (`docs/`) y fábrica (`fabrica/`), manteniendo siempre en verde toda la batería de CI.
- Si trabajas en una **rama de carril histórico** (`axiom3/antigravity`, `axiom3/codex`), `coordinacion/carriles.json` limita tus escrituras a tu carril y prohíbe `git push --force` o `rebase` de historia publicada.

---

## 2. Al empezar cada sesión

```sh
git fetch origin
git status
node scripts/axiom3/validar.mjs             # debe decir «válida»
```

Después lee siempre:

1. [`docs/ESTADO-CLAUDE.md`](docs/ESTADO-CLAUDE.md) — estado real completo del repositorio, infraestructura en vivo y qué falta;
2. [`docs/axiom3/hoja-de-ruta.md`](docs/axiom3/hoja-de-ruta.md) — historial de etapas 1 a 15;
3. [`docs/nube.md`](docs/nube.md) y [`coordinacion/presupuesto.json`](coordinacion/presupuesto.json) — despliegue Supabase/Cloudflare/Mistral y topes vigentes;
4. [`docs/validacion.md`](docs/validacion.md) — qué está cubierto por CI y qué pruebas físicas en iPad/iPhone quedan abiertas.

---

## 3. Reglas que no se negocian

1. **Producción segura.** No rompas AXIOM publicado en GitHub Pages, Supabase (`waywemumfoperzdxzmxm`) ni Cloudflare Edge (`axiom.alvarodesigns34.workers.dev`), ni expongas credenciales o secretos. Nunca dejes cuentas temporales de prueba activas tras experimentar.
2. **Presupuesto estricto.** Cero gasto en servicios externos o cómputo. En Mistral, respeta escrupulosamente el tope global acumulado de **2,241184 USD** (`global_budget_microusd = 2_241_184`) configurado en Supabase y `coordinacion/presupuesto.json`. Registra el coste de cada experimento. Las respuestas de Mistral nunca son verdad automática: se contrastan con etiquetas verificadas antes de usarlas.
3. **Licencias primero.** No descargues ni uses ningún conjunto de datos ni modelo sin comprobar la licencia en su **fuente primaria** (web oficial o `LICENSE` oficial) y registrarlo en `coordinacion/registro/`. Las licencias no comerciales (`NC`) quedan excluidas de distribución salvo decisión expresa del propietario.
4. **Solo objetos no personales (uso civil).** Prohibido:
   - personas, rostros o biometría;
   - matrículas o vehículos en circulación individualizados;
   - documentos de identidad o tarjetas bancarias;
   - armas, puntería o vigilancia;
   - perfiles de personas o recogida de localizaciones.
   En modo `Calle agregada`, está terminantemente prohibido guardar miniaturas/trayectorias individuales o enviar fotogramas a la nube.
5. **Sin binarios grandes ni secretos en git.** Pesos ONNX pesados (> 20 MB), vídeos de prueba pesados y vectores masivos van fuera de git (`local/`, `salida/` o alojamiento inmutable verificado por SHA-256 como Supabase Storage + Cloudflare Edge para `siglip2-b16-vision-q4.onnx`). Nunca escribas API keys, tokens ni contraseñas en código, documentación o commits.
6. **Conjuntos sellados.** Nunca uses para entrenar, calibrar ni seleccionar modelos las imágenes de `fabrica/evaluacion/sellado/`, `fabrica/evaluacion/local/`, las sesiones 3, 7, 10 y 11 de CORe50 ni la partición `test` de Open Images V7 (`S2`).
7. **Honestidad.** No inventes métricas, licencias, cifras de iPhone/iPad ni resultados. Lo que no se haya medido en hardware físico (iPhone 13 / iPad A16 11") se declara explícitamente como pendiente.
8. **Calidad y accesibilidad antes de publicar.** Ejecuta siempre antes de cada push a `main`:
   ```sh
   node scripts/axiom3/validar.mjs
   npm run typecheck
   npm test
   node --test legacy/v03/test/*.test.js
   npm run build
   AXIOM_CHROMIUM=/usr/bin/google-chrome npm run test:e2e
   ```
   Cero infracciones WCAG 2.2 AA (`axe-core`), cero desbordamiento horizontal y cero fallos de la auditoría de HUD (`test/e2e/hud.spec.ts`) en iPad 11" horizontal e iPhone 13.

---

## 4. Contratos principales

| Qué | Contrato | Dónde |
| --- | --- | --- |
| Ficha de conjunto | `coordinacion/contratos/conjunto.schema.json` | `coordinacion/registro/datos/` |
| Ficha de modelo | `coordinacion/contratos/modelo.schema.json` | `coordinacion/registro/modelos/` |
| Cabeza de conocimiento previo | `coordinacion/contratos/cabeza.schema.json` | `public/models/cabezas/` |
| Etiquetas (JSONL gzip) | `coordinacion/contratos/etiqueta.schema.json` | `fabrica/datos/` (fuera de git si pesan > 20 MB) |
| Vectores (`.npy` + `.jsonl` + `.json`) | `coordinacion/contratos/vectores.schema.json` | `fabrica/comun/axiom3.py` |
| Resultados y decisiones | `resultado.schema.json` / `decision.schema.json` | `coordinacion/registro/{resultados,decisiones}/` |

Reglas de los modelos en navegador:

- Compatibles con **ONNX Runtime Web 1.31.1** en WASM (un hilo cuando corresponde) y verificados por **SHA-256** antes de cargarlos.
- Todo cambio de pesos o preprocesado crea un **espacio vectorial nuevo** (`dinov2s-q8-cls-v1`, `t3-dinov2s-q8-media-v1`, `siglip2-b16-q4-pooler-v1`), y los espacios distintos nunca se mezclan.

---

## 5. Commits

Escribe mensajes en **español**, en imperativo y explicando qué y por qué. Un commit por cambio lógico. No reescribas la historia publicada.
