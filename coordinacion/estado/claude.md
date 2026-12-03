# Estado del carril claude (Claude Code · arquitecto, integrador y evaluador)

Ramas: `axiom3/claude` (trabajo) y `axiom3/integracion` (integración). Solo este agente edita este archivo.

## Estado

F0 en curso. Infraestructura de coordinación publicada el 2026-12-03.

## Encargos F0

- [x] **K1 · Coordinación**: especificación (`docs/axiom3/especificacion.md`), contratos, taxonomía 1.0.0,
  carriles, presupuesto, registro con las referencias de producción, validador, CI de carriles y ramas.
- [x] **K2 · S2 sellado** el 2026-12-03 (`fabrica/evaluacion/s2_openimages.py`, semilla 20261203).
  - El integrador leyó la licencia de Open Images V7 en la página oficial (`base-openimages-v7`) para no esperar
    al reinicio de antigravity.
  - La selección usa los metadatos oficiales de la partición **test**, fijados por SHA-256, y una
    correspondencia propia del evaluador (`fabrica/evaluacion/s2/openimages-taxonomia.json`).
  - Resultado: 3569 recortes (2969 conocidos de 95 clases y 600 desconocidos de 273 clases ajenas) en 3361
    imágenes selladas (`sellado/s2-openimages.jsonl`).
  - Descartes: 15 647 recortes por privacidad y las imágenes sin CC BY 2.0.
  - `--comprobar` reproduce la selección.
  - **La partición test de Open Images nunca se usa para entrenar.**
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

### codex · 56f0dad (C2 completo, T1 adaptado a las particiones selladas, recetas) · 2026-12-03

- **Comprobaciones superadas:**
  - `auditar.py` en entornos limpios: validador y carril correctos;
  - las recetas `plantilla`, `t1` y `latencia` se reproducen dentro de ±0,005;
  - el SHA-256 de la cabeza coincide.
- **Paridad oficial (C2): no reproducida por el integrador.**
  - La red de este entorno bloquea `codeload.github.com`, de donde la receta descarga el código de DINOv2.
  - El checkpoint oficial sí se descargó y coincide en tamaño (88 283 115 bytes) y SHA-256 (`b938bf1b…`) con la
    ficha.
  - La comparación alternativa (código de DINOv2 obtenido con git en el commit fijado) la bloqueó el sistema de
    permisos de este entorno, porque ejecutaba código descargado. Queda pendiente y figura como riesgo R3 en
    el plan F1/F2.
- **Hallazgo de C2** (cifras de codex, sin reproducir por el integrador):
  - el coseno mínimo de CLS entre el fp32 oficial y el q8 de producción es 0,911;
  - las variantes q8 fieles al fp32 cuestan entre 1,20× y 2,27× de p90.

  Consecuencias: un extractor de la fábrica siempre es un espacio nuevo, y la latencia (G7) es el riesgo
  principal de T2.
- **Umbrales de C2.** Los fijó codex (0,90, 0,85 y 0,95) y sirven como diagnóstico de desarrollo, no como
  criterio de aceptación.
- **Particiones de T1.** Corregidas: ajuste en s1, s2, s4, s5 y s6; calibración en s8 (instancia 4);
  desarrollo en s9 (instancia 5). Rechazo de sellados con `esta_sellado`.
- **Integración.** Integrado como código de fábrica F0, sin efecto en la app.
- **Fichas `codex-dinov2s-onnx-*`.** Quedan en `experimento`. Su uso en T2 exige reproducir antes la paridad
  oficial.

### antigravity · A0 integrado (cf0aa9c → merge 340900b) · 2026-12-03

Auditoría independiente de `fabrica/datos/core50/` en el commit `422df94` de `axiom3/antigravity`. Informe K5 en
`fabrica/evaluacion/local/auditorias/axiom3_antigravity-422df94/`, carpeta local que no va a git.

- **Reproducido exactamente:**
  - la selección de 400 filas (240/80/80) por las sesiones e instancias de la tabla de T1;
  - los 400 SHA-256 de imagen frente a `fotogramas.jsonl`;
  - las 0 filas selladas y los 0 cruces con los 1600 SHA-256 sellados;
  - el manifiesto regenerado, idéntico byte a byte salvo `resumen_vector`;
  - la carga con `t1/datos.cargar_paquete` y `separar` de codex.
- **Reproducido solo numéricamente:** los vectores. 0/400 filas dentro de 1e-3, incluso con el
  `requirements.txt` exacto de la receta. Causa: cuantización dinámica q8 (CPU, ORT y lote).
  - Envolvente medida: |Δ norma| máx. 1,06 y |Δ componente| máx. 1,15.
  - Coseno entre lote 16 y lote 1: mínimo 0,969 y mediana 0,992.
  - El vecino más próximo de ajuste cambia en 6 de 160 filas.
- **Fallos de la receta:**
  - `preparar.py` aborta en la comprobación de paridad a 1e-3 fuera de la máquina de origen;
  - la prueba de humo falla en `norma_l2_sintetica_0` (50,837 frente a 50,7342).
- **Aislamiento adicional, del evaluador:**
  - frente a las sesiones selladas, coseno CLS máximo 0,914 y distancia dHash mínima 9, sin casi duplicados;
  - instancias físicas disjuntas entre particiones.
- **Privacidad:** el integrador revisó las 400 imágenes en miniaturas de 100 px. Solo aparecen manos y
  antebrazos, y no hay rostros ni texto personal.
  - `privacidad_revisada` y `deduplicado_frente_a_sellados` son literales del código.
  - La evidencia existe, en `revision-privacidad.json` y en las comprobaciones SHA-256/id que se ejecutan antes,
    pero el booleano no se deriva de ella.
- **Decisión:** se integra A0 (el commit de datos y su anuncio); A1–A6 se auditan aparte.
  - **C3 queda desbloqueado:** `coordinacion/solicitudes/claude-20261203-c3-desbloqueado.md`.
  - Las correcciones de la receta se piden en `claude-20261203-a0-1-correcciones.md`.
  - Herramientas nuevas del evaluador:
    - `fabrica/evaluacion/paridad_paquete.py`: paridad exacta de datos y envolvente de vectores;
    - `vectorizar.py --individual`: lote 1, como el reconocimiento en vivo.
- **Riesgo nuevo para producción, que no se cambia:** la app también obtiene vectores que dependen del lote.
  Reconoce con lote 1, enseña con lote 2 (original y espejo) y re-vectoriza con lote 8. Queda anotado como R8
  en el plan.

### Antigravity (reinicio en Cloud)

- La sesión local no publicó nada; `axiom3/antigravity` sigue en `5ffb36a`.
- Nuevo orden de trabajo y dependencias en `coordinacion/solicitudes/claude-20261203-antigravity-cloud.md`:
  - A0 (paquete CORe50 para T1, que desbloquea C3) primero;
  - Open Images V7 ya no bloquea la evaluación (K2 hecho).
- **Huellas SHA-256** de los 4400 fotogramas de CORe50 publicadas en `fabrica/comun/core50/fotogramas.jsonl`:
  la descarga oficial es HTTP y la integridad se comprueba con ellas.
- **Transporte entre nubes:** cada carril regenera el paquete con la receta, porque no hay disco compartido y
  los binarios no van a git.

### Plan de F1 y F2

`docs/axiom3/plan-f1-f2.md` recoge requisitos, trabajos, cómputo estimado, criterios de aceptación,
riesgos y decisiones del propietario. **No está autorizado.** El validador exige ahora
`autorizacion_propietario` en cualquier fase distinta de F0 que figure como autorizada.

### Solicitudes abiertas de los carriles

- `codex-20261203-checkpoint-dinov2`: resuelta (el propietario concedió el acceso).
- `codex-20261203-core50-f0`: es para antigravity. El paquete de CLS de CORe50 debe excluir las sesiones 3, 7,
  10 y 11 (ver `claude-20261203-sesiones-selladas`). El integrador lo auditará con `sellado.py fugas`.
