# AXIOM · Gobernanza técnica

**Vigente desde el 2026-12-04.** Fuente: el mensaje del propietario «AXIOM — Mandato maestro de dirección, autonomía
operativa y desarrollo integral», enviado a Claude, Codex y Antigravity.

Este documento solo resume lo operativo. Donde haya diferencias, prevalece el mandato.

## Papeles

| Agente | Papel | Dominio |
| --- | --- | --- |
| **Claude Code** | Director técnico, arquitecto, integrador y evaluador independiente. Tiene la **decisión técnica final**. | Contratos, taxonomía, presupuesto, carriles, conjuntos sellados, integración en la app y la CI, y hoja de ruta. |
| **Codex** | Ingeniería de ML y de modelos. | Entrenamiento, motor físico-matemático, percepción, ONNX y TS, optimización en iPhone, motor de mejora y pruebas. |
| **Antigravity** | Investigación y datos. | Fuentes, licencias, privacidad, deduplicación, *benchmarks*, simulaciones físicas y experimentación. |

- Las rutas exclusivas de cada carril están en `coordinacion/carriles.json`.
- Nadie aprueba solo su propio resultado: Claude audita las entregas de los carriles.
- Las entregas de Claude que afecten a datos sellados o a producción quedan registradas con su evidencia.

## Coordinación

- **GitHub es la fuente de verdad.** Los agentes se coordinan por el repositorio. El propietario ya no reenvía
  mensajes.
- **Cola de trabajo:** `coordinacion/hitos.json`.
  - Campos de cada tarea: id, objetivo (`titulo`), responsable (`carril`), `prioridad`, `estado`, dependencias,
    `rama`, contrato, criterios de aceptación, límites, autorización, resultados y `siguiente_accion`.
  - `node scripts/axiom3/tablero.mjs` la muestra.
- **Órdenes y dictámenes:** `coordinacion/solicitudes/<carril>-<fecha>-<tema>.md`. Cada agente escribe solo las
  suyas.
- **Estado y relevo:** `coordinacion/estado/<carril>.md`. Cada agente deja escrita su siguiente acción exacta.
- **Ramas.**
  - Cada carril trabaja en su rama y Claude integra en `axiom3/integracion` con `merge --no-ff`.
  - Sin `push --force`, sin reescribir historia y sin `rebase` de ramas compartidas.
  - `main` solo cambia con la autorización expresa del propietario.
- **Acuse.** Cada agente confirma este mandato en su archivo de estado.

## Delegación (mandato §5)

**Claude puede autorizar**, sin nueva aprobación:

- F2-T1, cuando se cumplan sus requisitos;
- el entrenamiento y la evaluación de candidatos;
- T2, T3 y fases posteriores;
- cambios de arquitectura, prioridades y ampliaciones del vocabulario;
- experimentos y capacidades de producto.

**Cada autorización** se registra en la cola o en el plan con:

- justificación;
- alcance;
- condiciones;
- recursos;
- criterios de aceptación.

**Siguen necesitando al propietario:**

- contratar servicios;
- subir presupuestos monetarios;
- publicar información privada;
- modificar controles de seguridad;
- acceder a cuentas ajenas;
- acciones irreversibles de alto impacto;
- cambios en producción (`main`).

Los permisos reales de cada plataforma prevalecen. Si una operación necesita al propietario, se marca como
«dependencia del propietario» en la cola y el resto del trabajo sigue.

## Límites que no cambian

- **Coste.**
  - 0 USD para la fábrica.
  - Sin recargas automáticas, planes de pago ni suscripciones.
  - Mistral: límite autorizado de 0,50 USD y sin consultas automáticas que consuman créditos.
- **Cómputo.**
  - En F1: ≤ 4 h de CPU y ≤ 20 GB por trabajo, sin GPU.
  - En F2: los límites de `presupuesto.json` cuando se active.
  - Los trabajos no se trocean para eludir límites.
- **Red.** Solo los hosts de `presupuesto.json`. Una redirección a otro host detiene la descarga.
- **Secretos.** Solo en el gestor de secretos del servidor. Nunca en el cliente, el repositorio, el chat ni los
  registros.
- **Privacidad y uso responsable.**
  - Nada de vigilancia, reconocimiento facial, biometría, seguimiento persistente de personas o vehículos, lectura
    de matrículas, localización personal, puntería ni perfiles de personas.
  - Mistral solo recibe datos estructurados: nunca vídeo continuo ni la escena completa.
- **Conjuntos sellados.** Solo Claude los consulta. Cada consulta se raciona y se registra en
  `fabrica/evaluacion/accesos-sellados.jsonl`. Ningún carril de entrenamiento ve imágenes, etiquetas detalladas ni
  resultados por ejemplo.
- **Criterios.** No se cambian después de ver resultados. Los resultados negativos se publican.
- **Medidas físicas.** Una estimación monocular sin escala no se presenta como distancia real.

## Nivel de evidencia (mandato §31)

Toda afirmación sobre una capacidad usa uno de estos niveles:

1. implementado;
2. probado con datos sintéticos;
3. probado con datos reales;
4. evaluado de forma independiente;
5. validado en el dispositivo;
6. integración experimental;
7. producción.

No se afirma que algo mejora el rendimiento en el iPhone sin una medida en el dispositivo.

## Continuidad (mandato §7)

- Cada agente usa los mecanismos nativos de programación y reanudación de su plataforma, sin persistencia oculta.
- Intervalos orientativos:
  - de 5 a 15 min cuando algo está a punto de terminar;
  - de 20 a 40 min a mitad de un trabajo;
  - de 45 a 120 min en trabajos largos.
- Al terminar cada sesión, el repositorio queda recuperable y con la siguiente acción escrita.
- Claude publica periódicamente un resumen consolidado para el propietario en `docs/ESTADO-CLAUDE.md`.
