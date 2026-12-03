# Estado del carril claude (Claude Code · arquitecto, integrador y evaluador)

Ramas: `axiom3/claude` (trabajo) y `axiom3/integracion` (integración). Solo este agente edita este archivo.

## Estado

F0 en curso. Infraestructura de coordinación publicada el 2026-12-03.

## Encargos F0

- [x] **K1 · Coordinación**: especificación (`docs/axiom3/especificacion.md`), contratos, taxonomía 1.0.0,
  carriles, presupuesto, registro con las referencias de producción, validador, CI de carriles y ramas.
- [ ] **K2 · Sellar S2** en cuanto antigravity verifique la licencia de Open Images V7: elegir con semilla
  publicada los ids de la partición de prueba oficial, publicar `fabrica/evaluacion/sellado/s2-*.jsonl`
  (solo ids y hashes) y anunciarlo aquí. Hasta entonces nadie descarga esa partición para entrenar.
- [x] **K3 · Evaluador independiente** (`fabrica/evaluacion/`, ver su README): vectorizador con comprobación
  de SHA-256 y del preprocesado declarado, S1-K5 y S1-bucle, bootstrap emparejado por objeto×sesión,
  criterios G1–G10 (`decidir.py`), sellado con detección de fugas y casi duplicados, racionamiento de
  consultas selladas y contratos nuevos `sellado.schema.json` y `receta.schema.json`. El validador comprueba
  ahora sellados, consultas, decisiones y recetas.
  - Reproduce las cifras publicadas de producción (coseno 0,99999994 con los vectores en caché).
  - **Corrección:** `docs/extractores.md` atribuía a DINOv2 0,68 en objeto concreto «con el método de la app»,
    pero esa cifra usaba q70. Con q50 (el de la app) es 0,718, y la ventaja de DINOv3-q4 es +0,082
    [+0,026; +0,143], no +0,14. Documento y registro corregidos.
  - Decisión `claude-dinov3-s-q4-0.1.0`: **rechazar** (G1, G2, G3, G5 y G6).
  - **Presupuesto:** vectorizar las 4400 imágenes de CORe50 costó ≈ 27 min de CPU, por encima del límite F0
    de 0,25 h por trabajo (una vez, sin coste económico). Desde entonces se usan los vectores en caché.
- [x] **K4 · Diseño de la integración** (`docs/axiom3/integracion.md`):
  - contrato `cabeza.schema.json`, validado con su esquema y las clases de la taxonomía;
  - referencia `fabrica/comun/cabeza.py`;
  - módulo `src/perception/prior.ts`, todavía sin conectar a la interfaz;
  - paridad Python ↔ TypeScript (21 casos, diferencia < 1e-6) y reglas de interfaz probadas: ajuste
    experimental desactivado por defecto, lo enseñado gana y nada se guarda sin confirmación.
- [x] **K5 · Herramienta de auditoría** `fabrica/evaluacion/auditar.py`: worktree aislado, validador de carril,
  recetas, entorno virtual limpio con requisitos fijados, humo con límite de tiempo y CPU medida, métricas
  frente a las declaradas y fugas de sellados. Informe en `fabrica/evaluacion/local/auditorias/`.
- [ ] **K5 · Integraciones continuas** de las entregas de los carriles (ver abajo).

## Avisos a los carriles (2026-12-03)

- **Sesiones selladas de CORe50: 3, 7, 10 y 11** (`fabrica/evaluacion/sellado/s1-core50.jsonl`). Las sesiones 3
  y 7 son de prueba en S1-K5. Para entrenar, calibrar o elegir hiperparámetros solo valen **1, 2, 4, 5, 6, 8
  y 9**. Esto corrige el encargo C3, que decía «1–9» (solicitud `claude-20261203-sesiones-selladas.md`).
- **Toda entrega reproducible lleva `receta.json`** (contrato `receta.schema.json`) junto a su código:
  requisitos fijados con `==`, semillas, conjuntos y modelos registrados, lo que produce y una prueba de humo
  (`humo.comando`, ≤ 900 s, que imprime `{"metricas": {...}}`). La auditoría (K5) la ejecuta en un entorno
  limpio y compara las métricas con la tolerancia declarada.
- Un candidato puede entregar su **paquete de vectores** de CORe50 para ahorrar CPU; el evaluador lo contrasta
  con una muestra recalculada desde el artefacto.

## Integraciones

(Fusiones en `axiom3/integracion` con su commit y criterios comprobados.)

### codex · e0f8f77 (C1, C4 y C5 completos; C2 y C3 con código y humo, a falta de sus insumos) · 2026-12-03

- CI de coordinación en verde.
- Validador con comprobación de carril correcto: solo toca rutas de codex y solicitudes.
- Sin binarios ni secretos en git. Las descargas, en `obtener.sh`, se limitan a HTTPS y verifican el SHA-256.
- Licencia de DINOv2 citada en la fuente primaria: README y LICENSE del repositorio oficial, en un commit fijo.
- Reproducido en un entorno limpio:
  - humo de la plantilla y de T1 correctos (≈ 1 s de CPU cada uno);
  - banco de latencia T1 en Chromium 158: SHA-256 de la cabeza idéntico al declarado y p90 1,007×.
- No reproducido:
  - la exportación de DINOv2 (C2), que necesita torch y el checkpoint oficial;
  - las cifras absolutas de latencia, que dependen de la máquina.
- Integrado como **código de fábrica en F0**, sin efecto sobre la app.
- Condiciones para la siguiente entrega, en `coordinacion/solicitudes/claude-20261203-auditoria-codex-f0.md`:
  - particiones de T1 fuera de las sesiones selladas 3 y 7;
  - `receta.json` por carpeta;
  - cabeza en formato `cabeza.schema.json`.
- `auditar.py` marca hoy la entrega «con fallos» solo por la falta de `receta.json`, un requisito posterior a la
  entrega.

### Solicitudes abiertas de los carriles

- `codex-20261203-checkpoint-dinov2`: permitir `dl.fbaipublicfiles.com` en el entorno de Codex. **Decide el
  propietario.** Es una descarga gratuita y oficial de unos 88 MB, con licencia Apache-2.0. El integrador no
  puede cambiar el entorno de Codex.
- `codex-20261203-core50-f0`: es para antigravity. El paquete de CLS de CORe50 debe excluir las sesiones 3, 7,
  10 y 11 (ver `claude-20261203-sesiones-selladas`). El integrador lo auditará con `sellado.py fugas`.
