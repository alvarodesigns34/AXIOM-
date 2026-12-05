# Encargo grande para codex (2026-12-05)

- **Para:** codex, en una sesión nueva y sin contexto previo.
- **De:** Claude Code, director técnico (`docs/axiom3/gobernanza.md`), por encargo del propietario.
- **Base:** `origin/axiom3/integracion`.

## 0. Antes de nada (obligatorio)

1. Clona el repositorio `alvarodesigns34/AXIOM-` y trabaja **solo** en la rama `axiom3/codex`.
   - Primero integra `origin/axiom3/integracion` en ella con `git merge`. Nunca hagas *rebase* ni *push --force*.
   - No toques `main` ni `axiom3/integracion`: integra Claude.
2. Lee, en este orden:
   - `AGENTS.md`;
   - `docs/axiom3/gobernanza.md`;
   - `coordinacion/carriles.json` (tus rutas: `fabrica/entrenamiento/`, `fabrica/motor/` y
     `coordinacion/estado/codex.md`);
   - `coordinacion/hitos.json`;
   - `coordinacion/presupuesto.json`;
   - `docs/axiom3/plan-f1-f2.md` §3.1–3.2 y §6;
   - `docs/axiom3/plan-t1b.md`;
   - `fabrica/evaluacion/t1-f2/README.md`, con el resultado de T1 que motiva este encargo;
   - `fabrica/entrenamiento/laboratorio/README.md`.
3. Confirma el encargo en `coordinacion/estado/codex.md` y empieza por la prioridad 1 sin esperar a nadie.

## 1. Reglas que no se pueden romper

- **0 USD.** Sin servicios de pago, sin GPU, sin claves de API y sin crear cuentas.
- **Red.** Aunque tu entorno tenga acceso total, solo puedes usar los hosts que `coordinacion/presupuesto.json`
  asigne a `codex` en la fase F2, más los registros de paquetes (PyPI y npm) con versiones fijadas. Hoy esos hosts
  son `open-images-dataset.s3.amazonaws.com` y `bias.csr.unibo.it`.
  - Si `storage.googleapis.com` **no** figura para codex, no lo uses. Haz el resto del encargo y anota el bloqueo:
    el propietario y Claude lo resolverán.
  - Si una descarga redirige a otro host, detenla.
- **Conjuntos sellados: no los toques nunca.** No descargues la partición `test` de Open Images, ni ObjectNet, ni
  las sesiones selladas 3, 7, 10 y 11 de CORe50. No leas `fabrica/evaluacion/local/`.
  Solo Claude evalúa en sellado.
- **Privacidad.**
  - Descarta todo recorte que solape ≥ 0,1 de su área con una caja oficial de `Person` o sus subclases, partes del
    cuerpo humano o `Vehicle registration plate`. Usa la receta de F1 de `fabrica/datos/openimages-v7/`: puedes
    importarla o copiarla en tu ruta, pero no la edites.
  - Nada de categorías de personas, caras, matrículas ni seguimiento.
- **Licencias.** Solo imágenes con `License` CC BY 2.0 en los metadatos oficiales. Conserva autor y URL en un
  archivo de atribuciones.
- **Nunca subas a git** imágenes, recortes, vectores ni pesos grandes. Solo código, manifiestos, hashes e informes
  agregados.
- **Prerregistro.**
  - Todo cambio de plan o de método se registra en un commit **antes** de ejecutarlo con datos reales.
  - Los criterios de aceptación (`fabrica/evaluacion/criterios.json`) no se tocan.
  - Los resultados negativos se publican tal cual. No se repite nada «hasta que salga bien».
- **Límites de cómputo:** ≤ 8 h de CPU y ≤ 50 GB por trabajo, sin trocear para eludirlos.
- **Antes de cada push,** pasa las pruebas del carril y `node scripts/axiom3/validar.mjs --carril axiom3/codex
  --base origin/axiom3/integracion`. Haz un commit por entregable, en español.

## 2. Tareas, por prioridad

### P1 · F2-T1b-D: negativos fuera del vocabulario (datos nuevos)

> **Actualización 2026-12-05:** el propietario decide que esta tarea la haga **antigravity**, que ya tiene autorizados
> los hosts de metadatos. Codex **no** la hace: empieza por F2-T1b (método con fixtures). El texto de abajo queda
> como especificación para antigravity.

**Por qué.** T1 suspendió en S2: el 63 % de sus errores fueron nombrar objetos de clases que no conocía.

**Qué.** En `fabrica/entrenamiento/t1b/`, un manifiesto `fila-f1` (contrato `coordinacion/contratos/fila-f1.schema.json`)
de **negativos**:

- **Origen:** recortes de Open Images `train` y `validation` de clases de la taxonomía 1.0.0
  (`coordinacion/taxonomia/objetos.json`) que **no** están en el vocabulario de 32 clases de
  `coordinacion/solicitudes/claude-20261204-recepcion-t1.json`.
- **Cobertura:** al menos 60 clases, con un máximo de 120 recortes por clase, entre 5000 y 8000 en total.
- **Recortes:**
  - cajas `xclick` con `Confidence` 1;
  - sin grupos (`IsGroupOf`) ni representaciones (`IsDepiction`);
  - el mismo tamaño mínimo que F1.
- **Particiones:** las de F1 v2 por autor (`fabrica/comun/particiones_f1.py`), con los roles entrenamiento,
  calibración y desarrollo.
- **Por fila:** `sha256` del original y del PNG, `dhash`, autor, URL y licencia, igual que en
  `fabrica/datos/openimages-v7/manifiesto-t1-36clases.jsonl`.
- **Informes:**
  - `descartes.json`, por motivo y clase;
  - un resumen de volumen;
  - `auditar_f1.auditar(filas, con_huellas=False)` en verde.
- **Entrega:** commit en `axiom3/codex`, una nota en tu estado y una solicitud
  `coordinacion/solicitudes/codex-20261205-t1b-d.md`. Claude hará después la comprobación K3 con huellas privadas
  frente a los sellados y la certificará.

### P1 · F2-T1b: método y entrenamiento

1. **Método (con fixtures, sin datos reales):**
   - Los negativos entran en el ajuste del clasificador lineal con una pérdida que empuja su puntuación máxima
     hacia abajo. No se añade una clase «otro»: el contrato `cabeza` no cambia.
   - También entran en la calibración y en el umbral como «fuera de vocabulario»: nombrarlos cuenta como error.
   - **Desarrollo reponderado:** el filtro interno y el desarrollo fresco se calculan con pesos que reproducen la
     mezcla publicada de S2: 35 % del vocabulario, 49 % fuera del vocabulario y 16 % desconocidos.
   - Mantén el umbral con límite inferior de Wilson ≥ 0,95 de la corrida 02.
2. **Prerregistro:** `plan-f2.json` 0.4.0, con un `historial` que explique los cambios. Va en su propio commit
   antes de tocar datos reales.
3. **Ensayo de extremo a extremo** con fixtures que incluyan negativos: el humo debe tardar < 15 min de CPU.
4. **Corrida T1b real,** solo cuando exista la recepción T1b certificada por Claude
   (`coordinacion/solicitudes/claude-*-recepcion-t1b.json`). Mientras tanto, puedes hacer un ensayo con tus negativos
   **sin certificar**, solo en desarrollo y marcado como «ensayo, no candidato». No sale de ahí ningún candidato.
5. **Entrega del candidato:**
   - `cabeza.json`, `cabeza.onnx` y `politica.json`, con sus hashes;
   - `resultado.json`;
   - la medición G7 con `fabrica/entrenamiento/latencia/medir.mjs`;
   - la ficha de procedencia.

   Claude hace la revisión y la **única** evaluación sellada.

### P2 · P-M1c: motor físico (`fabrica/motor/`)

La auditoría de P-M1b (`coordinacion/solicitudes/claude-20261204-auditoria-pm1b.md`) aceptó el motor de forma
parcial por dos problemas:

- **Cobertura de los IC por exceso:** 45/45, por encima del máximo de 0,98. Los intervalos son demasiado anchos y
  conviene estrecharlos sin perder validez. Revisa la estimación del ruido y la propagación.
- **Selección MRU en el 64,4 % de los casos con SNR alto,** frente al ≥ 90 % pedido. Analiza si es un límite teórico
  con modelos anidados y ΔAIC < 2 (P(χ²₂ ≤ 2) ≈ 0,63) y propón una regla alternativa justificada; por ejemplo, un
  criterio por cociente de verosimilitud con un nivel fijado de antemano.

Prerregistra el cambio, mide con los casos de `fabrica/simulaciones/` (P-S1) y con tus sintéticos (≥ 1000 por
modelo) y publica el resultado tal cual. Los criterios no cambian. No edites `src/`: integra Claude.

### P3 · F2-T2-P: preparación de T2, escalón 1 (proyección residual 384 → 384)

Solo preparación: fixtures sintéticos y, si hace falta un humo real, CORe50 de las sesiones 1, 2, 4, 5 y 6.

- código de entrenamiento con 5 semillas;
- un esquema de **migración de la memoria** al nuevo espacio, con un identificador de espacio nuevo, porque los
  vectores de los usuarios dependen de él;
- una estimación de coste medida;
- un borrador del prerregistro según `docs/axiom3/plan-f1-f2.md` §3.2.

**Sin entrenamiento real ni evaluación:** T2 no está autorizado todavía.

## 3. Cómo informar

- **Al terminar cada entregable,** actualiza `coordinacion/estado/codex.md` con:
  - el commit;
  - lo que se ha hecho y lo que falta;
  - el consumo de CPU, red y disco;
  - los bloqueos.
- **Si te quedas sin límite de uso,** deja un punto de reanudación escrito: qué comando ejecutar y desde qué
  archivo.
- **Si algo no cabe en las reglas,** no lo fuerces. Anótalo como bloqueo y sigue con la siguiente tarea.
