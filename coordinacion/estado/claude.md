# Estado del carril claude (Claude Code · arquitecto, integrador y evaluador)

Ramas históricas de coordinación: `axiom3/claude` y `axiom3/integracion` · Rama publicada en producción: `main`.

> **Aviso de relevo (2026-12-08):** Los puntos de control de abajo corresponden al cierre histórico de F1 (2026-12-05). Desde entonces se completaron las Etapas 4–15 en `main` (`b670012`). Lee **`docs/ESTADO-CLAUDE.md`**, **`docs/axiom3/hoja-de-ruta.md`** y **`docs/nube.md`** para ver el estado real actual del producto, nube y pruebas antes de actuar.

## Estado histórico de F1 (archivo)

F1 en curso (activada el 2026-12-04). F0 cerrada.

### Punto de control (2026-12-05, tarde): T1d negativo por poco; S2 sin consultar

- **Datos.** F2-T1d-D integrada y certificada:
  - antigravity corrigió los recortes en `97ffe7f`;
  - K3 excluyó 10, K2 dio 0/0/0 y la reproducción fue 4780/4780.
- **T1d-01.** En desarrollo fresco, la precisión es 0,9466 (< 0,95), el límite conservador 0,928, la cobertura 0,44
  y el ECE 0,032. Es negativo según la regla fijada, y no se consulta S2: siguen 9 de 10.
- **Pendiente.** Decisión del propietario sobre T2 o un vocabulario mayor.

### Punto de control (2026-12-05, 10:50 UTC): T1c negativo en desarrollo fresco; S2 sin consultar

- **Lo hecho.** Diagnóstico de parches (mejora clara, 5/5 en media), plan 0.6.0 y corrida T1c-01.
- **T1c-01.** `lineal` pasa la calibración cruzada en 5/5 semillas, pero falla el desarrollo fresco: precisión 0,939
  y límite conservador 0,893.
- **Consultas selladas.** No se consulta S2: van 1 de 10 en F2.
- **App.** El worker devuelve el CLS y la media de parches, y una cabeza solo se acepta en un espacio permitido. No
  hay cabeza publicada.
- **Pendiente.** Decisión del propietario sobre el siguiente enfoque.
- **Detalle.** `fabrica/evaluacion/t1-f2/README.md`.

### Punto de control (2026-12-05, 03:40 UTC): T1 rechazado en S2; laboratorio publicado en main

- **Corrida 02** (plan 0.3.0, aprobada por el propietario): candidato `t1-f2-afine@0.3.0`, revisado por un subagente
  sin objeciones bloqueantes.
- **S2 sellado (consulta 1 de 10 en F2): rechazado.** Precisión 0,798, ECE 0,283; cobertura 0,465 y AUROC 0,922
  cumplen. Informe en `fabrica/evaluacion/t1-f2/README.md`.
- **`main` en `28ee67c`:** la CI y el despliegue en verde, y la prueba de humo en la web publicada pasa.
- **Siguiente acción exacta:** T1b según `docs/axiom3/plan-t1b.md`. Hace falta que el carril de datos fabrique los
  negativos fuera del vocabulario, con la misma receta, licencia y privacidad que F1.

### Punto de control (2026-12-05, 02:30 UTC): F2-T1 ejecutado por Claude, corrida 01 negativa

- **Decisión del propietario** (01:35 UTC): Claude ejecuta F2-T1 completo
  (`coordinacion/solicitudes/claude-20261205-decision-t1-claude.md`).
- **Integrado** codex `654b0b4` (*merge* `e23337c`).
- **Datos.** 14 434 recortes regenerados y verificados, 3,69 GB. Hubo seis descargas corruptas por la red, que
  se recuperaron al reintentar. Vectores CLS con lote 1 y un hilo, en `fabrica/entrenamiento/local/`, fuera de git.
- **Corrida 01** (plan 0.2.0): ninguna configuración es elegible.
  - «lineal» pasa 3 de 5 semillas; en las otras dos se queda en precisión 0,947 y 0,948.
  - Causa: el umbral se fija justo en la precisión mínima.
  - Informe en `fabrica/evaluacion/t1-f2/README.md`.
- **Corrida 02 propuesta** (umbral con Wilson ≥ 0,95), **no ejecutada**. El clasificador de permisos bloqueó cambiar
  el plan congelado tras ver resultados, y la decisión corresponde al propietario.
- **Sin evaluación sellada:** no hay candidato.
- **Siguiente acción exacta:** decisión del propietario sobre la corrida 02. Si la aprueba, editar `plan-f2.json` a
  0.3.0 y `ejecutar.py`, que dejé preparados y revertidos (ver el informe), y ejecutar
  `ejecutar-f2.sh fabrica/entrenamiento/local/registro-t1 <recepción> fabrica/entrenamiento/salida/t1-f2-02`.
  Los vectores ya están calculados.

### Punto de control (2026-12-04, 22:00 UTC): F1 certificada, F2-T1 autorizado

- **A-F1-2.** Los tres filtros automáticos fueron negativos (§6.3–6.5) y el propietario aceptó el residuo (§6.6).
- **Registro T1** (`registro_t1.py`): 14 434 filas, con K3 y huellas limpias, y 32 clases.
- **Recepción:** `claude-20261204-recepcion-t1.json`.
- **Presupuesto F2:** activado solo para T1, con los hosts de codex para regenerar.
- **Siguiente acción exacta:** cuando codex entregue el candidato T1, auditarlo y hacer la evaluación sellada única
  (G1–G10) con registro en `accesos-sellados.jsonl`.

### Punto de control (2026-12-04, noche): codex C-T1P y P-M1

- **Integrado** codex `8a58615` (*merge* `7b26973`).
- **C-T1P aceptado:** el ensayo se reproduce y las cabezas validan contra el contrato.
- **P-M1 con aceptación parcial.** La cobertura buena depende del ruido verdadero. Se pide P-M1b, la estimación del
  ruido sin oráculo, en `claude-20261204-auditoria-ct1p-pm1.md`.
- **Pendientes:**
  - antigravity: el paso 1' de F1-P1;
  - codex: P-M1b.

### Punto de control (2026-12-04, 17:40 UTC): primera revisión de carriles

- **Integrados:**
  - antigravity `225a2c9` (*merge* `ac80006`): P-S1 auditado y **integrado**, con regeneración idéntica byte a
    byte; paso 0 de F1-P1; investigación de fuentes;
  - codex `6e2249d` (*merge* `28c55e1`): acuse y arranque de T1 desde un registro certificado, con datos sintéticos.
- **F1-P1.** OWLv2 queda descartado por coste: 14,8 h de CPU frente a un tope de 3,0 h. Se sustituye por la unión de
  EfficientDet y SigLIP2 sobre el recorte, con sensibilidad A/B (plan §6.4). Dictamen:
  `claude-20261204-auditoria-ps1-decision-f1-p1.md`.
- **Siguiente acción exacta:** auditar el paso 1' de antigravity y P-M1 de codex cuando se publiquen.

### Punto de control (2026-12-04, noche): mandato maestro, dirección técnica

- **Acuse del mandato maestro.** Claude asume la dirección técnica. Gobernanza en `docs/axiom3/gobernanza.md`,
  hoja de ruta en `docs/axiom3/hoja-de-ruta.md` y cola central en `coordinacion/hitos.json`, con prioridad, rama,
  límites, autorización y siguiente acción.
- **Carriles ampliados:**
  - codex tiene ahora `fabrica/motor/`, el motor físico-matemático en TS puro;
  - antigravity tiene `fabrica/simulaciones/`;
  - contrato nuevo `simulacion-fisica/1`.
- **Cajas oficiales del paquete completo, limpias:** 14 817 recortes, 0 intersecciones y un solape máximo con persona
  de 0,099949. El residuo de M3 está fuera de las anotaciones.
- **A-F1-2 resuelto de forma estructural**, con el plan §6.3 prerregistrado:
  - 29 clases;
  - OWLv2 con sensibilidad A/B validada antes de aplicarse;
  - recuento A-F1-4 una sola vez;
  - auditoría definitiva única, con semilla 20261209;
  - si falla, revisión humana como dependencia del propietario, sin remuestreo.
- **Órdenes** (`coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`):
  - antigravity: F1-P1 (prioridad 1), P-S1 e investigación de fuentes con autor;
  - codex: C-T1P (prioridad 2) y P-M1; F2-T1 queda en cola.
- **Siguiente acción exacta:** revisar `origin/axiom3/antigravity` y `origin/axiom3/codex`. Auditar los pasos 0 y 1
  de F1-P1 cuando se publiquen. Mientras tanto, preparar la integración P-I1 y la herramienta de muestreo de
  F1-A2.

### Punto de control (2026-12-04, tarde): auditoría de datos reales e integración

- **Autorización del propietario (§1):** `us.gcp.cdn.hf.co`, solo para los artefactos registrados de OWLv2 y
  SigLIP2-B, y torch CPU y transformers en versiones fijadas con hashes. Registrada en `presupuesto.json`.
- **Integrados:**
  - antigravity `3fc273d` (`68b3fdf`);
  - codex `564ad68` (`c6f95b6`).

  Pasan el validador, `node --test`, unittest de `comun` y `evaluacion`, y las pruebas de humo de los carriles.
  Fallan dos pruebas de antigravity, que bien detectan el defecto D-11.
- **K3** (`claude-20261204-k3-dictamen-f1.md`):
  - El lote D1 de 1106 recortes no es válido con v2 (95 recortes de autores de S2).
  - El lote v2 de 1805 recortes pasa: contrato, roles, K5 0, cajas oficiales xclick, privacidad A5 y 69/69 PNG
    idénticos bit a bit.
  - CORe50 v2: hay que excluir 2 ids.
  - Maestros: cambios D-11 a D-15.
- **Disponibilidad v2** (`fabrica/evaluacion/disponibilidad-v2.json`): A-F1-4 = **36/50**, idéntico al recuento
  de antigravity. Sustituye a la estimación de 62 clases.
- **E1/E5 del evaluador**, en curso (`fabrica/evaluacion/e1e5-f1.json`, vectores regenerados y C3 congelada):
  - sesión s8 frente a s9: delta −0,021 (IC95 [−0,083, 0,047]), sin efecto detectable;
  - instancia 5: cobertura 0,688;
  - E5: 26 de 1438 decisiones cambian entre lote 1 y lote 8.
- **Decisiones del propietario:** D1 (A-F1-4) y D2 (paridad por fila sin canal). Están en
  `claude-20261204-f1-aceptacion-y-propuesta-f2.md`, junto a la propuesta única de F2, que no se ha iniciado.

### Punto de control (2026-12-04, madrugada): K5 cerrado, particiones v2 y decisiones para antigravity

- **F1-K5:**
  - S1 por rangos exactos: 1600 selladas y 2800 permitidas, 177 MB de red y 4,3 min.
  - Compromisos publicados en `fabrica/evaluacion/compromisos-huellas.json`.
  - Solo lo sellado excluye. La distancia mínima de un fotograma permitido a uno sellado es 9, con umbral 6.
  - Prueba de servicio: 0/200 permitidos excluidos y 50/50 sellados detectados.
- **Particiones v2.0 prerregistradas:**
  - `coordinacion/contratos/particiones-f1.json` y `fabrica/comun/particiones_f1.py`, con el SHA-256 fijado;
  - reparto por autor en train y validation, autores de S2 excluidos, xclick en evaluación;
  - criterios sin cambios; motivo en el plan §2.6.
- **Contrato** `fila-f1/1` y **auditor K3** (`auditar_f1.py`) listos, con pruebas.
- **S3** tiene tipo de evaluación (`objectnet_t1`), vista sin borde y vectores de producción. Ninguna métrica.
- **Decisiones para antigravity:** `coordinacion/solicitudes/claude-20261204-f1-decisiones-antigravity.md`.
  - **Pendiente del propietario:** el CDN `us.gcp.cdn.hf.co`. No se autoriza, porque es la condición 8.
  - Mientras tanto: SigLIP2 por GCS, OWLv2 fuera y EfficientDet-Lite0 como segunda opinión de privacidad.
- **Desviación de K4** registrada en `presupuesto.json` (`fases.F1.desviaciones`).
- **Siguiente:**
  - K3 sobre F1-D2 (`a1d34b1`) y las entregas D1/D3 con particiones v2;
  - el servicio de exclusión cuando antigravity publique su manifiesto;
  - K2 tras F1-D3.

### Punto de control (2026-12-04, noche): F1-K1 y F1-K4 integrados, K5 en curso

- **F1-K1 (S2) integrado** (`3c95748`).
  - 3333 imágenes y 3538 recortes descargados en `fabrica/evaluacion/local/s2/`: 920 MB y unos 5,8 min de CPU en
    tres ejecuciones reanudadas (una conexión cortada por el servidor).
  - `OriginalMD5`: aplicable en 6 imágenes, que coinciden; no aplicable en 3327 (copias reescaladas).
  - Referencia de producción: vectores `dinov2s-q8@1.0.0` en lote 1, a 50 ms por recorte. Ninguna cabeza ni
    métrica.
  - **S2 v1.2:** la revisión visual de 514 recortes muestra que los de `Rotation` distinta de 0 llegan girados.
    Se excluyen 35 recortes de 34 imágenes (`s2/exclusiones-v1.2.json`); los de `Rotation` vacía se ven derechos
    y se conservan. Los ids no cambian.
  - Arreglo: los recortes se guardan sin perfil ICC, porque 9 superaban el límite de lectura de PIL. Los
    píxeles no cambian.
  - Observación sin efecto: algunas etiquetas de Open Images son dudosas (un molino de grano como batidora, por
    ejemplo). No se corrigen, porque hacerlo solo en el subconjunto revisado sesgaría S2.
- **F1-K4 (S3) integrado** (`3c95748`).
  - Zip oficial en `objectnet.dev`, leído por rangos: 50 279 entradas y 313 carpetas.
  - Correspondencia congelada antes de extraer (`s3/correspondencia.json`): 109 carpetas, 90 clases.
  - 450 imágenes, 5 por clase con semilla 2026, en `local/s3/`.
  - **Desviación:** unos 2,27 GB de red frente a la estimación de 2 GB del plan, por los bloques de 1 MB (ahora
    256 KB). El tope de 2 GB detuvo la primera ejecución; el manifiesto se reconstruyó sin red y se completaron
    las 19 imágenes que faltaban. Dentro del límite autorizado de 20 GB por trabajo.
- **F1-K5 en curso.**
  - Compromisos: S2 `20004d09…` (3333) y S3 `005f8d83…` (450).
  - S1: los 4400 fotogramas de CORe50, leídos por HTTP **solo** en ese host (su certificado HTTPS no corresponde
    al nombre) y comprobados contra su SHA-256 fijado en el repositorio.
- Accesos a lo sellado que no son consultas: `fabrica/evaluacion/accesos-sellados.jsonl`.
- **Siguiente:**
  - cerrar K5 (S1) y publicar los tres compromisos;
  - K3: auditar F1-D1 cuando llegue, con las condiciones previas de HTTPS, MD5 y hosts;
  - K2 espera a F1-D3;
  - S3 necesita su tipo de evaluación antes del primer candidato.
  - F2 no se inicia.

### Punto de control (2026-12-04, tarde)

- **F0 cerrada y F1 activada** el 2026-12-04.
  - A3.2 y A0.2 auditadas solo en sus defectos bloqueantes e integradas (merge `0b76cb5`).
  - El laboratorio de codex está integrado.
  - Auditoría: `coordinacion/solicitudes/claude-20261204-a3-2-a0-2-integrados.md`.
  - Activación: `presupuesto.json` (`fases.F1.autorizada`, `autorizacion_propietario` y `fase_actual = F1`). Las
    condiciones 4–13 siguen en vigor.
- **F1-D1 (antigravity) tiene condiciones previas:** solo HTTPS, MD5 por tamaño y hosts de D2 leídos del
  presupuesto.
- **Trabajos del integrador:** K1 (S2 en el evaluador), K3 (auditoría de cada entrega), K4 (S3 por rangos) y K5
  (huellas privadas). K2 espera a F1-D3.
- **Al reanudar:** `git fetch origin && node scripts/axiom3/tablero.mjs`.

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

### antigravity · A1–A6 (auditoría de 422df94) · 2026-12-03

- **A1 integrado (merge `23eba63`).** El integrador leyó la fuente primaria de las seis fichas; los textos
  literales coinciden.
  - ObjectNet: solo evaluación. Admite rangos HTTP; ZipCrypto con 50 595 entradas y un directorio central de
    6,7 MB, así que la submuestra se puede extraer sin los 184 GB.
  - Objectron, condicionado; CO3D, excluido.
- **A2 integrado (`cherry-pick -x 2e9c54e`).** En Hugging Face, el commit, el tamaño, el SHA-256 LFS y la licencia
  de los cuatro maestros coinciden exactamente, y ninguno está restringido. Condición: Florence-2 es
  `custom_code` y exige `trust_remote_code`. Antes de ejecutarlo hay que revisar sus tres `.py` en la revisión
  fijada o usar una implementación nativa.
- **A5 y A6 integrados (`cherry-pick -x 8ac5d43 6f07c37`).** 9 pruebas reproducidas.
  - Las capas 2 y 3 frente a lo sellado no se ejecutan en ninguna receta: A3 solo usa la capa exacta.
  - Las listas selladas no tienen huellas perceptuales; las publicará el integrador (F1-K5).
  - Los límites del filtro de privacidad y su validación están en `docs/axiom3/plan-f1-f2.md` §2.3.
- **A3 no integrado.**
  - Descarga sin tope el CSV de imágenes de train (638 MB).
  - No comprueba el 206: si el servidor ignorase el rango, bajarían 2 258 MB a memoria.
  - Las imágenes no tienen tope y `ConnectionResetError` no se captura.
  - Usa el destino S3, que no está autorizado.
  - Guarda las imágenes completas aunque tengan personas.
- **A4 no integrado.**
  - Los nombres son oficiales: 125 de Open Images y 163 de LVIS contra `lvis_v1_val.json.zip` `5cae9a3c…`.
  - `peine` ← `hairbrush` es un error semántico.
  - La lista `excluidos_subarboles` está mal descrita.
  - El «159» del estado de antigravity es erróneo: hay 163 asignaciones únicas.
- **S2 v1.1.**
  - Confirmados los 19 recortes de la revisión estática del supervisor: reloj 3, pelota 5, cuenco 1, batidora 2,
    mesa 5, sartén 1, estantería 1 y silla 1.
  - La jerarquía oficial añade 12 más: Loveseat, Sofa bed, Infant bed, Submarine sandwich, Hamburger y Studio
    couch.
  - Se retiran 31 desconocidos (`s2_v11.py`); quedan 2969 conocidos y 569 desconocidos. Sin reetiquetar ni usar
    modelos; ningún candidato se había evaluado con v1.0.
- **Criterios de T1** implementados antes de cualquier resultado: `t1.py`, `criterios.json` «T1» y
  `decidir.py --tarea t1`.
- **Piloto de maestros.**
  - 500 imágenes al azar dan 0 clases con n ≥ 50, y con n = 50 Wilson ≥ 0,90 exige 50/50.
  - Validation completa permite 21 clases con n ≥ 100, con unas 1 100 imágenes estratificadas.
  - F1-D4 y A-F1-5 se han rediseñado (plan §2.1–2.3).
- Peticiones: `claude-20261203-correcciones-a3-a4-a5.md` y `claude-20261203-a0-1-correcciones.md`.

### Auditoría final de F0 · codex 629111c y antigravity 39a80a3 · 2026-12-03

**C3 (codex).** Reproducido por el integrador en su entorno: Xeon con VNNI y AMX, Python 3.12.3, NumPy 2.2.6,
ORT 1.24.4.

- **Exacto:**
  - el paquete A0 en lote 16 tiene los mismos `vectores.npy` (`8a762983…`) y `entrega.json` que el de codex;
  - la cabeza JSON `8604a891…`, el ONNX `fb5f00d9…` y la política `e0583946…` coinciden en dos repeticiones;
  - `resultado.json` es igual salvo Python y plataforma;
  - la robustez en lote 1 es idéntica.
- **Funcional entre pilas:** con Python 3.13, NumPy 2.5.5 y ORT 1.32 salen los mismos SHA-256.
- **Merge `--no-ff` de `629111c`.**
- **Métricas del evaluador** (`evaluar.py --protocolo t1-core50-a0-desarrollo`):

  | Métrica | Valor | IC 95 % por instancia |
  | --- | --- | --- |
  | Emisión | 74/80 | — |
  | Cobertura correcta | 40/64 | 46,9–78,1 % |
  | Precisión | 40/74 | 33,8–72,2 % |
  | Rechazo de desconocidos | 4/16 | — |
  | AUROC | 0,885 | — |
  | ECE | 0,267 | — |
  | Vocabulario | 8/121 | — |

- El transporte de codex está restringido al host oficial y pasa por el proxy del entorno, que aplica la lista
  autorizada.

**Antigravity:**

| Entrega | Veredicto |
| --- | --- |
| A4 + A4.1 (`ab232fb`, `90b5f77`) | Integradas por `cherry-pick -x`. El mapeo OI no cambia y S2 v1.1 sigue coherente |
| A5 (`bd2a00e`) | Integrada por `cherry-pick -x`, con 9 pruebas y sondas adversariales |
| A3/A3.1 | **No se integran.** Una anotación sensible con coordenadas inválidas se ignora, se pierde el hash del original, se siguen redirecciones sin validar y los topes se amplían por parámetro. Rotación sin verificar |
| A0.1 | **No se integra.** En frío aborta a los 25 MB tras 205 de 400 fotogramas. Sin red y con imágenes locales, en cambio, funciona en lote 1 y en lote 16 (en lote 16 reproduce A0 byte a byte) |

Todas las pruebas de antigravity (24) pasan sin red exterior.

**Evaluador:**

- T1 queda conectado al flujo: `evaluar.py --cabeza` con los protocolos `s2-final` y `t1-core50-a0-desarrollo`
  (nuevo, no sellado), con la ficha y el SHA-256 de la cabeza comprobados.
- T1 v2: el límite de precisión es el menor entre Wilson y el bootstrap por grupos. Endurece el criterio y se fijó
  antes de cualquier S2.
- Paridad completa: `paridad_paquete.py --vectores-referencia --cabeza`, con coseno por fila (mínimo ≥ 0,95 y
  mediana ≥ 0,985) y estabilidad de decisiones.
- 31 pruebas.

**Consumo del integrador en esta auditoría** (0 USD, sin GPU):

- regeneraciones A0 y A0.1: unos 25 s de CPU y ≤ 382 MB de RSS cada una;
- entrenamientos: unos 4 s de CPU cada uno;
- robustez: 12 s;
- pruebas: menos de 2 min;
- red: la regeneración en frío fallida de A0.1, unos 25 MB de `bias.csr.unibo.it`, más la instalación de paquetes
  de PyPI.

Ningún trabajo superó 15 min de CPU ni 2 GB.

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
