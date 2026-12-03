# Instrucciones para agentes · AXIOM

Este repositorio contiene **AXIOM 2.0**, una PWA en producción (rama `main`, publicada en GitHub Pages), y la
**fábrica de modelos de AXIOM 3.0**, que desarrollan en paralelo tres agentes. Léelo entero antes de tocar
nada. La especificación completa está en `docs/axiom3/especificacion.md`. Escribe siempre en **español**:
código, comentarios, documentos y mensajes de commit.

## 1. Identifícate y quédate en tu carril

| Agente | Rama | Rol | Puede escribir solo en |
| --- | --- | --- | --- |
| Claude Code | `axiom3/claude`, `axiom3/integracion` | Arquitecto, integrador y evaluador | Todo, salvo las rutas exclusivas de los otros dos carriles |
| Google Antigravity | `axiom3/antigravity` | Fábrica de datos | `fabrica/datos/`, `coordinacion/registro/datos/antigravity-*`, `coordinacion/registro/modelos/antigravity-*` (solo maestros), `coordinacion/estado/antigravity.md`, `coordinacion/solicitudes/antigravity-*` |
| ChatGPT Codex | `axiom3/codex` | Fábrica de modelos | `fabrica/entrenamiento/`, `coordinacion/registro/modelos/codex-*`, `coordinacion/estado/codex.md`, `coordinacion/solicitudes/codex-*` |

La fuente ejecutable es `coordinacion/carriles.json`. La CI rechaza cualquier cambio fuera de tus rutas.

- **Nunca** empujes a `main` ni a `axiom3/integracion`, y nunca abras PR hacia ellas. Solo integra Claude Code.
- **Nunca** modifiques `src/`, `public/`, `supabase/`, `.github/`, `legacy/`, `package.json`,
  `package-lock.json`, `coordinacion/contratos/`, `coordinacion/taxonomia/`, `coordinacion/carriles.json` ni
  `coordinacion/presupuesto.json`. Si necesitas un cambio en ellos, escribe una solicitud (§4).
- Para trabajos paralelos usa ramas `axiom3/<agente>-<tema>`, con guion y no con barra. Si tu herramienta crea
  sus propias ramas y abre una PR, la base de esa PR debe ser **tu rama de carril**.
- Sin `git push --force` y sin `rebase` de ramas publicadas.

## 2. Al empezar cada sesión

```sh
git fetch origin
git checkout axiom3/<tu-agente>            # antigravity o codex
git merge --no-edit origin/axiom3/integracion   # recibe contratos y taxonomía nuevos
node scripts/axiom3/validar.mjs             # debe decir «válida»
```

Después lee:

1. `coordinacion/estado/<tu-agente>.md`, con tus encargos;
2. `coordinacion/estado/claude.md`, con las decisiones del integrador;
3. las solicitudes nuevas de `coordinacion/solicitudes/`.

## 3. Reglas que no se negocian

1. **Producción intacta.** No toques AXIOM 2.0, Supabase, la función `axiom`, sus secretos ni GitHub Pages.
2. **Cero gasto.** No compres cómputo ni actives planes, suscripciones, recargas o APIs de pago. No llames a
   Mistral ni a otros servicios de pago. No crees cuentas para eludir condiciones de uso. Si una tarea agotaría
   tu cuota incluida, para y avisa en tu archivo de estado.
3. **Fase autorizada.** Solo puedes trabajar dentro de la fase marcada como autorizada en
   `coordinacion/presupuesto.json`; hoy es **F0, preparación**. Eso significa:
   - sin entrenamientos largos;
   - sin GPU;
   - como máximo 0,25 h de CPU y 2 GB de datos por trabajo.
4. **Licencias primero.** No descargues ni uses un conjunto o un modelo sin su ficha en
   `coordinacion/registro/` con la licencia leída en la **fuente primaria** (web oficial o LICENSE del
   repositorio oficial) y el uso permitido. Los espejos y los resúmenes no cuentan. En Python, comprueba con
   `fabrica/comun/axiom3.exigir_uso(conjunto, uso)`. Las licencias no comerciales (NC) quedan excluidas salvo
   que el propietario decida otra cosa.
5. **Solo objetos no personales.** Prohibido:
   - personas, rostros o biometría;
   - matrículas o vehículos en circulación;
   - documentos o tarjetas;
   - armas, puntería o vigilancia;
   - perfiles de personas y localizaciones.
   Descarta los recortes que solapen con personas (≥ 0,1). Usa solo las clases de
   `coordinacion/taxonomia/objetos.json`.
6. **Sin binarios en git.** Imágenes, pesos (`.onnx`, `.pt`, `.safetensors`…), vectores (`.npy`) y archivos de
   más de 20 MB se quedan fuera. Se identifican por SHA-256 en el registro y se regeneran con su receta. Usa las
   carpetas `local/` o `salida/`, que están ignoradas.
7. **Sin secretos.** Nunca escribas claves, tokens ni contraseñas en el repositorio, en registros o en
   mensajes.
8. **Conjuntos sellados.** Nunca uses para entrenar, calibrar o elegir las imágenes de
   `fabrica/evaluacion/sellado/`, ni sus duplicados. Las sesiones 3, 7, 10 y 11 de CORe50 tampoco: son la
   prueba de regresión. Con CORe50 solo se entrena con las sesiones 1, 2, 4, 5, 6, 8 y 9. La partición test de Open Images V7
   está reservada para S2: nunca se descarga para entrenar.
9. **Honestidad.** No inventes métricas, licencias, cifras de iPhone ni resultados. Lo que no hayas medido o
   leído se marca como pendiente.
10. **Reproducibilidad.** Cada receta debe cumplir:
    - versiones fijadas;
    - semillas declaradas;
    - commit y entorno registrados;
    - una prueba de humo de menos de 15 minutos de CPU;
    - un `receta.json` válido según `coordinacion/contratos/receta.schema.json`.

## 4. Comunicación entre agentes

- Tu progreso va en tu archivo `coordinacion/estado/<tu-agente>.md`:
  - marca los encargos hechos;
  - anota los bloqueos;
  - cuando tengas una entrega, añade bajo «Listo para integrar» el commit y una línea con lo que contiene.
- Para pedir algo a otro carril o al integrador, crea un archivo **nuevo**
  `coordinacion/solicitudes/<tu-agente>-AAAAMMDD-<tema>.md` con «Para», «Qué», «Por qué» y «Bloquea».
- No edites archivos de otros carriles, aunque veas un error: avísalo con una solicitud.

## 5. Contratos (resumen; detalle en la especificación)

| Qué | Contrato | Dónde |
| --- | --- | --- |
| Ficha de conjunto | `coordinacion/contratos/conjunto.schema.json` | `coordinacion/registro/datos/` |
| Ficha de modelo | `coordinacion/contratos/modelo.schema.json` | `coordinacion/registro/modelos/` |
| Etiquetas (JSONL gzip) | `coordinacion/contratos/etiqueta.schema.json` | Paquetes de `fabrica/datos/` (fuera de git si son grandes) |
| Vectores (`.npy` + `.jsonl` + `.json`) | `coordinacion/contratos/vectores.schema.json` | `fabrica/comun/axiom3.py` los escribe y los lee |
| Resultados y decisiones | `resultado.schema.json` y `decision.schema.json` | Solo el evaluador publica resultados sellados y decisiones |

Reglas de los modelos:

- Se entregan en **ONNX**, compatibles con ONNX Runtime Web 1.31.1 en WASM con un hilo.
- Cada cuantización (fp32, pesos fp16, q8, q4) se mide en su versión exacta.
- Un cambio de pesos o de preprocesado crea un **espacio vectorial nuevo**, y los espacios distintos nunca se
  mezclan.
- Ninguna ficha se marca como aprobada a sí misma: la aprobación la da una decisión del integrador.

Antes de cada push ejecuta `node scripts/axiom3/validar.mjs` y tus pruebas.

## 6. Commits

Escribe mensajes en español, en imperativo y con qué y por qué. Un commit por cambio lógico. No reescribas la
historia publicada.
