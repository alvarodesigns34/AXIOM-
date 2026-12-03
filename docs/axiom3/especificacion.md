# AXIOM 3.0 · Especificación técnica común de la fábrica de modelos

Versión 1.0 · 2026-12-03 · Responsable: Claude Code (arquitecto e integrador)

Este documento es el acuerdo común entre los tres agentes que desarrollan AXIOM 3.0: Claude Code, Google
Antigravity y ChatGPT Codex. Los archivos de `coordinacion/` son su versión ejecutable y la CI los comprueba.
Si este texto y esos archivos discrepan, mandan los archivos, y la discrepancia se corrige en este documento.

## 0. Objetivo y principios

**Objetivo.** Construir una fábrica que entrene y mejore los modelos de AXIOM a partir de datos públicos
autorizados, **sin que el propietario tenga que etiquetar objetos**. Cada modelo nuevo debe demostrar en una
evaluación independiente que mejora a AXIOM 2.0 sin empeorar nada de lo que ya funciona.

Principios, por orden de prioridad:

1. **AXIOM 2.0 sigue en producción y no se toca.**
   - Nadie empuja a `main` ni modifica Supabase, la función `axiom`, los secretos ni GitHub Pages.
   - Pasar algo a producción exige la autorización expresa del propietario cada vez.
2. **Coste cero.** La fábrica no gasta dinero ni créditos. No hay Mistral ni APIs de pago, y tampoco
   cómputo de pago, suscripciones o recargas (§10).
3. **Solo objetos no personales.** Nada de personas, rostros, biometría, matrículas, vehículos en
   circulación, documentos, tarjetas ni armas (§4 y §12).
4. **Solo datos y modelos con licencia verificada en la fuente primaria.** Una licencia leída en un espejo o
   en un resumen no cuenta como verificada (§5).
5. **Evidencia antes que afirmaciones.**
   - Una mejora solo existe si la mide el evaluador independiente sobre un conjunto sellado.
   - Ninguna cifra de rendimiento en iPhone se afirma sin medirla en un iPhone 13.
6. **Separación de funciones.** Quien produce los datos no elige el conjunto final. Quien entrena no evalúa.
   Quien integra no entrena.

## 1. Arquitectura modular

```
 fuentes autorizadas ──► FÁBRICA DE DATOS (antigravity) ──► manifiestos + etiquetas con procedencia
 (registro/datos)            licencias · privacidad ·                    │
                             etiquetado automático · dedup               ▼
                                                     FÁBRICA DE MODELOS (codex)
                                                     recetas · destilación · ONNX · cuantización
                                                                         │ fichas candidatas
                                                                         ▼
 conjuntos sellados ───────────────────────────────► EVALUACIÓN INDEPENDIENTE (claude)
 (fabrica/evaluacion/sellado)                         protocolos S1–S4 · criterios G1–G10
                                                                         │ decisiones
                                                                         ▼
                                                     INTEGRACIÓN (claude) ─► axiom3/integracion
                                                     app tras ajuste experimental      │
                                                                                       ▼  autorización
                                                                                    main (producción)
```

| Módulo | Ubicación | Dueño | Entradas | Salidas |
| --- | --- | --- | --- | --- |
| Contratos | `coordinacion/contratos/` | claude | — | Esquemas JSON versionados |
| Taxonomía | `coordinacion/taxonomia/objetos.json` | claude | Solicitudes de los carriles | Clases estables |
| Registro | `coordinacion/registro/` | compartido por prefijo (§8) | Fichas | Estado de modelos, datos, resultados y decisiones |
| Fábrica de datos | `fabrica/datos/` | antigravity | Conjuntos registrados | Manifiestos, correspondencias y paquetes de etiquetas |
| Fábrica de modelos | `fabrica/entrenamiento/` | codex | Manifiestos y paquetes | ONNX, fichas candidatas y resultados de desarrollo |
| Evaluación | `fabrica/evaluacion/` | claude | Fichas candidatas | Resultados sellados y decisiones |
| Utilidades comunes | `fabrica/comun/` | claude | — | Lectura de taxonomía, licencias, hashes y vectores |
| App | `src/`, `public/`, `test/` | claude | Modelos aprobados | AXIOM 3.0 |

La app conserva su arquitectura de 2.0 (`docs/arquitectura.md`). En 3.0 se le añade un módulo de
**conocimiento previo**: un clasificador de categorías de la taxonomía que funciona sin enseñar nada. Su
contrato está en §9.

## 2. Ramas y responsabilidades exclusivas

| Rama | Agente | Qué puede cambiar |
| --- | --- | --- |
| `main` | nadie | Producción (AXIOM 2.0). Solo el integrador, con autorización expresa del propietario. |
| `axiom3/integracion` | Claude Code | Rama común de AXIOM 3.0. Recibe las entregas validadas. |
| `axiom3/claude` (y `axiom3/claude-*`, `claude/*`) | Claude Code | Todo, salvo las rutas exclusivas de los otros dos carriles. |
| `axiom3/antigravity` (y `axiom3/antigravity-*`, `antigravity/*`) | Google Antigravity | `fabrica/datos/`, `coordinacion/registro/datos/antigravity-*`, `coordinacion/registro/modelos/antigravity-*` (solo maestros), `coordinacion/estado/antigravity.md`, `coordinacion/solicitudes/antigravity-*` |
| `axiom3/codex` (y `axiom3/codex-*`, `codex/*`) | ChatGPT Codex | `fabrica/entrenamiento/`, `coordinacion/registro/modelos/codex-*`, `coordinacion/estado/codex.md`, `coordinacion/solicitudes/codex-*` |

La fuente ejecutable es `coordinacion/carriles.json`. La CI (`.github/workflows/axiom3.yml`) rechaza el push
de una rama de carril si:

- cambia rutas ajenas;
- toca `src/`, `public/`, `supabase/`, `.github/`, `legacy/` o `package*.json`;
- sube binarios de modelos o datos;
- sube archivos de más de 20 MB;
- contiene algo con forma de secreto.

**Responsabilidades:**

- **Claude Code · arquitecto, integrador y evaluador.**
  - Especificación, contratos, taxonomía, presupuesto y carriles.
  - Conjuntos sellados y evaluación independiente.
  - Decisiones de promoción, integración en la app y CI.
  - Publicación, solo con autorización.
- **Google Antigravity · fábrica de datos.**
  - Verifica las licencias y registra los conjuntos.
  - Recetas de descarga y manifiestos.
  - Correspondencias con la taxonomía y filtros de privacidad.
  - Etiquetado automático con maestros locales y su precisión estimada.
  - Deduplicación frente a los conjuntos sellados.
- **ChatGPT Codex · fábrica de modelos.**
  - Recetas de entrenamiento, adaptación y destilación.
  - Exportación ONNX y cuantización medida en su versión exacta.
  - Compatibilidad con ONNX Runtime Web y latencia.
  - Fichas candidatas y resultados de desarrollo.

**Flujo de trabajo:**

1. Cada agente trabaja solo en su rama. Para trabajos paralelos puede crear ramas `axiom3/<agente>-<tema>`;
   se usa un guion y no una barra, porque git no permite `axiom3/codex` y `axiom3/codex/x` a la vez.
   Si la herramienta del agente crea sus propias ramas (por ejemplo `codex/…`) y abre una PR, la PR debe ir
   **hacia la rama de su carril**, nunca hacia `main` ni hacia `axiom3/integracion`. La CI aplica a esa PR las
   reglas del carril de destino.
2. Para recibir los contratos nuevos, cada carril hace `git fetch origin` y luego
   `git merge origin/axiom3/integracion`. Nunca `rebase` de ramas publicadas ni `push --force`.
3. **Entrega.** El carril anota en `coordinacion/estado/<agente>.md` la sección «Listo para integrar»,
   con el commit y qué contiene, y hace push.
4. **Integración.** Claude valida la entrega (CI, validador, revisión y reproducción de la prueba de humo) y
   la fusiona en `axiom3/integracion` con `merge --no-ff`.
5. **Peticiones a otro carril o al integrador.** Se crea un archivo nuevo
   `coordinacion/solicitudes/<agente>-AAAAMMDD-<tema>.md`, con «Para», «Qué», «Por qué» y «Qué bloquea».
   Como son archivos nuevos y propios, nunca hay conflictos.
6. **Los contratos solo los cambia Claude.** Un cambio incompatible sube la versión del esquema
   (`$id …/2`) e incluye una migración.

## 3. Formatos de modelos y vectores

### 3.1 Modelos

- **Formato de entrega: ONNX.**
  - El opset debe ser compatible con ONNX Runtime Web 1.31.1.
  - Debe ejecutarse en WASM con un solo hilo; esa es la configuración de la app.
  - Los modelos de MediaPipe en uso (`.tflite`) siguen tal cual.
- **Cuantización.**
  - Se admiten `fp32`, `pesos_fp16` (pesos en fp16 con Cast a fp32, `experiments/weights16.py`), `q8` y `q4`
    (MatMulNBits).
  - **Cada variante se evalúa por separado y en su versión exacta.** En 2.0, las versiones int8, uint8 y q8
    publicadas de DINOv2 con registros, DINOv3 y MobileCLIP estaban rotas (`docs/extractores.md`).
- **Interfaz.** Se declara en la ficha (`interfaz`): nombre, forma y tipo de entrada y salida, preprocesado
  exacto, token de salida, dimensión y si viene normalizada.
- **Extractor actual** (referencia de compatibilidad):
  - entrada `pixel_values` [1, 3, 224, 224] float32;
  - redimensionado directo a 224×224, RGB, /255, media [0.485, 0.456, 0.406] y desviación
    [0.229, 0.224, 0.225];
  - salida `last_hidden_state`, token CLS (índice 0), 384 dimensiones.
- **Identidad.** Un modelo se identifica como `id@version`, con semver: el major sube cuando cambia la
  interfaz o el espacio vectorial. Cada artefacto lleva su SHA-256 y su tamaño en bytes. La app ya verifica el
  SHA-256 antes de usar un modelo.
- **Almacenamiento.** Los pesos nunca van a git desde los carriles. Para usarlos en la app, el integrador los
  copia a `public/models/` cuando se aprueban; la app los sirve desde allí, igual que en 2.0.

### 3.2 Vectores (embeddings)

- **Espacio vectorial.** Cada extractor define un `espacio` (por ejemplo `dinov2s-q8-cls-v1`, el de
  producción).
  - **Los vectores de espacios distintos nunca se comparan ni se mezclan.**
  - Cualquier cambio de pesos, preprocesado, token o cuantización crea un espacio nuevo.
  - La app guarda vectores por espacio (`Example.vectors[espacio]`) y puede recalcularlos desde las
    miniaturas.
- **Paquete en disco** (contrato `vectores.schema.json`), escrito y leído con `fabrica/comun/axiom3.py`:
  - `<nombre>.npy`: float32 little-endian, N×D, orden C;
  - `<nombre>.jsonl`: un id por fila, en el mismo orden;
  - `<nombre>.json`: cabecera con espacio, modelo, dimensión, filas, normalización, aumento y SHA-256 de
    ambos archivos.
- Los vectores derivados de imágenes heredan las condiciones de licencia del conjunto de origen.

### 3.3 Etiquetas

Las etiquetas se entregan en JSONL comprimido con gzip, una línea por objeto (contrato `etiqueta.schema.json`).

- **Caja:** coordenadas normalizadas `[x, y, ancho, alto]`.
- **Clase:** un id de la taxonomía.
- **`fuente`:** `humana_conjunto`, `consenso_maestros`, `maestro_unico`, `estructura_video` o `sintetica`.
- **`procedencia`:** modelos maestros, puntuaciones, acuerdo y receta.
- **`verificacion`:** cómo se estimó su calidad.
- **`privacidad`:** solape con personas y motivo de descarte.

**Una etiqueta automática nunca se presenta como humana.**

## 4. Taxonomía común de objetos cotidianos

La taxonomía está en `coordinacion/taxonomia/objetos.json` (versión 1.0.0, contrato `taxonomia.schema.json`)
y tiene:

- **13 grupos**, por ejemplo vajilla y cocina, electrodomésticos, alimentos, electrónica, oficina,
  mobiliario, hogar, higiene, herramientas, ocio y deporte, accesorios, envases, y energía e iluminación.
- **121 clases activas.** Cada una lleva:
  - un id estable en ASCII;
  - nombre en español e inglés;
  - frases en inglés para los maestros de vocabulario abierto (`prompts_en`);
  - correspondencias exactas con COCO-80 y con las 10 categorías de CORe50.
- **31 exclusiones con su motivo:**
  - persona, rostro, matrícula, documento de identidad, tarjeta de pago, medicamento, arma, espejo y corbata;
  - vehículos e infraestructura de la vía pública;
  - seres vivos, que quedan fuera del alcance de 3.0.

Reglas:

- Las 80 clases COCO tienen **exactamente un destino**: una clase activa o una exclusión. Lo comprueba el
  validador.
- Persona, rostro, matrícula, documento de identidad, tarjeta de pago y arma **no pueden ser activas nunca**.
- Un id no cambia de significado jamás. Para cambiarlo se crea un id nuevo y el antiguo se marca
  `"retirada": true`.
- Las correspondencias con otros conjuntos (Open Images, LVIS…) las genera el carril de datos en
  `fabrica/datos/<conjunto>/taxonomia.json`, **a partir de la lista oficial de clases del conjunto**, nunca de
  memoria. El integrador incorpora a la taxonomía las que se revisen.
- Las ampliaciones se piden con una solicitud. Las decide el integrador y suben la versión menor.

## 5. Conjuntos de datos y modelos maestros

### 5.1 Regla de autorización

Un conjunto solo se descarga o se usa si su ficha en `coordinacion/registro/datos/` cumple tres condiciones:

1. `licencia.verificada: true`, con URL y fecha de la **fuente primaria**: la web oficial o el archivo LICENSE
   del repositorio oficial. Espejos, agregadores y resúmenes no cuentan.
2. El uso concreto figura como `permitido` en `usos.entrenamiento` o en `usos.evaluacion`.
3. El contenido de personas está declarado y existe un filtro de privacidad.

`axiom3.exigir_uso(conjunto, uso)` aplica esta regla en código. Las licencias **no comerciales (NC)** se
excluyen del entrenamiento por defecto: AXIOM se publica en abierto y su uso futuro no está decidido.
Incluirlas es una decisión del propietario.

### 5.2 Candidatos (estado a 2026-12-03)

La columna «Lo comprobado» indica qué se ha leído y dónde. Solo CORe50 está verificado; el resto lo verifica
el carril de datos en F0.

| Conjunto | Licencia | Lo comprobado | Uso propuesto | Estado |
| --- | --- | --- | --- | --- |
| **CORe50** | CC BY 4.0 | Repositorio oficial del autor | Entrenamiento (sesiones 1–9) y regresión S1 (10–11) | **Verificado** (`base-core50`) |
| Open Images V7 | Anotaciones CC BY 4.0 (Google LLC); imágenes «listadas» como CC BY 2.0, que hay que verificar una a una | Página oficial `factsfigures_v7`, leída por el integrador el 2026-12-03 | Entrenamiento condicionado (train y validation); **test reservada para S2** | **Verificado** (`base-openimages-v7`) |
| COCO 2017 | Anotaciones CC BY 4.0; las imágenes siguen los términos de Flickr y el consorcio no tiene sus derechos | Avisos secundarios; falta leer los términos de uso de cocodataset.org | Entrenamiento condicionado: sin redistribuir imágenes, y con muchas personas que hay que filtrar | Pendiente |
| LVIS v1 | Anotaciones CC BY 4.0; imágenes de COCO | Fuentes secundarias | Vocabulario amplio para las correspondencias | Pendiente |
| Google Scanned Objects | CC BY 4.0 | Blog de Google Research a través de un buscador | Renders sintéticos con etiqueta automática | Pendiente |
| ObjectNet | Derivada de CC BY 4.0, con prohibición de ajustar parámetros de modelos | Archivo de licencia en un espejo | **Solo evaluación de robustez (S3)**, nunca entrenamiento | Pendiente (objectnet.dev) |
| Objectron | C-UDA-1.0 (Computational Use of Data Agreement), **no** CC BY | README oficial a través de un espejo | Revisar si C-UDA permite el uso previsto | Pendiente |
| CO3D v2 | El código es CC BY-NC 4.0; la licencia de los datos no está confirmada | Repositorio oficial | Probablemente NC: excluido por defecto | Pendiente |
| Amazon Berkeley Objects | CC BY-NC 4.0 | Registro de AWS y artículo | NC: excluido por defecto | No usar sin decisión del propietario |
| ImageNet, Ego4D, EPIC-KITCHENS | Investigación no comercial, o vídeo egocéntrico con personas | — | Excluidos | Excluidos |

**Los datos del propietario no forman parte de la fábrica.** La memoria de AXIOM 2.0, sus confirmaciones y
sus miniaturas siguen solo en sus dispositivos y en su cuenta. Usarlos como conjunto de evaluación propio
requeriría que el propietario lo ofreciera de forma explícita.

### 5.3 Modelos maestros (solo locales, a partir de F1)

| Maestro | Para qué | Licencia | Estado |
| --- | --- | --- | --- |
| DINOv2 (S/B) | Vectores, prototipos, deduplicación | Apache-2.0 | Verificada (S en producción) |
| SigLIP2-B | Clasificación de recortes por texto (sin ejemplos) | Apache-2.0 (`docs/extractores.md`) | Verificar la ficha exacta del punto de control |
| OWLv2 | Cajas de vocabulario abierto | Apache-2.0 según la ficha de Hugging Face | Pendiente de leer el LICENSE oficial |
| Florence-2 | Segunda opinión para cajas y descripción | MIT según fuentes secundarias | Pendiente |
| SAM 2 | Máscaras para ajustar recortes | Apache-2.0 según fuentes secundarias | Pendiente |
| DINOv3 | — | Licencia propia de Meta | **Bloqueado** hasta que el propietario la acepte |
| MobileCLIP | — | apple-amlr, no comercial | **Rechazado** |
| Mistral u otras API de pago | — | — | **Prohibido** como etiquetador: tiene coste, y la norma de 2.0 impide incorporar sus etiquetas sin verificar |

Cada maestro se registra (carril antigravity, `coordinacion/registro/modelos/antigravity-<id>.json`) con una ficha `tarea: "maestro"` antes de usarlo, con el mismo control de licencia
que cualquier otro modelo.

## 6. Aprender sin etiquetado manual

La fábrica obtiene la supervisión de cinco fuentes, por orden de fiabilidad:

1. **Etiquetas humanas que ya existen en conjuntos públicos.** Son cajas y clases hechas por los autores del
   conjunto (COCO, Open Images…) y se convierten a la taxonomía. No requieren trabajo del propietario.
2. **Estructura del vídeo.** En vídeos centrados en un objeto (CORe50), los fotogramas del mismo objeto son
   pares positivos y los de otros objetos son negativos. Sirve para el aprendizaje métrico de instancias
   (`estructura_video`).
3. **Consenso de maestros.** Se acepta una etiqueta automática solo si se cumplen tres condiciones:
   - un detector de vocabulario abierto propone la caja con una puntuación de al menos τ_det;
   - un clasificador de texto independiente coincide en la clase con un margen de al menos τ_cls;
   - en vídeo, se mantiene durante al menos k fotogramas.
4. **Datos sintéticos.** Renders de escaneos 3D con licencia permisiva sobre fondos autorizados y sin
   personas, con la etiqueta conocida por construcción.
5. **Autoaprendizaje controlado.** Los modelos de una generación pueden etiquetar datos para la siguiente
   solo si pasan el mismo control de precisión que los maestros, y siempre con `fuente` y `procedencia`
   registradas.

**Control de calidad de las etiquetas automáticas.**

- Los umbrales τ se calibran **por clase** sobre una partición de desarrollo con etiquetas humanas. El
  objetivo es una precisión estimada ≥ 0,95, con límite inferior de Wilson ≥ 0,90 y n ≥ 50.
- Una clase que no alcanza esa precisión **no recibe etiquetas automáticas**.
- Cada paquete declara su precisión estimada por clase. El integrador puede pedir una auditoría contra otro
  conjunto con etiquetas humanas.

**Privacidad en los datos.**

- Se descartan los recortes con solape ≥ 0,1 con una caja de persona, sea humana o del detector.
- No se usan rostros, matrículas, documentos ni pantallas con texto legible.
- Se registra cuántos recortes se descartan por cada motivo.

## 7. Protocolos de entrenamiento y evaluación independiente

### 7.1 Objetivos de entrenamiento (por valor y coste)

| Id | Objetivo | Idea | Coste |
| --- | --- | --- | --- |
| T1 | **Conocimiento previo de categorías** | Cabeza ligera (prototipos o lineal) sobre el espacio de producción `dinov2s-q8-cls-v1`, que reconoce las clases de la taxonomía sin enseñar nada y se abstiene ante lo desconocido. No cambia el extractor, así que la memoria del usuario sigue intacta. | Solo CPU |
| T2 | **Extractor adaptado a objetos cotidianos** | Ajuste métrico o LoRA de DINOv2-S (Apache-2.0) con instancias multivista y categorías, más exportación q8 medida. Tiene que mejorar los objetos concretos **sin** empeorar las categorías (el problema de DINOv3). | GPU recomendable |
| T3 | **Detector de la taxonomía** | Destilar el consenso de maestros en un detector móvil con licencia permisiva. Sustituiría a EfficientDet-Lite0 (COCO) en la propuesta de regiones. | GPU |

Reglas comunes de entrenamiento:

- Las semillas se declaran y se ejecutan **5 semillas** por configuración.
- Los hiperparámetros se eligen **solo** con la partición de desarrollo.
- Cada receta incluye una prueba de humo de menos de 15 minutos y registra `commit`, entorno y versiones. Se
  declara en un `receta.json` (`receta.schema.json`) que la auditoría ejecuta en un entorno limpio.
- Están prohibidas las imágenes selladas y sus duplicados casi exactos: el carril de datos los elimina con
  hash perceptual y similitud de vectores ≥ 0,97.

### 7.2 Conjuntos de evaluación

| Id | Conjunto | Para qué | Quién lo fija |
| --- | --- | --- | --- |
| S1 | CORe50: protocolo K=5 v1.2 (prueba en las sesiones 3, 7 y 10) y bucle de uso 2.0 (sesiones 10–11). Selladas: 3, 7, 10 y 11 | **Solo no regresión.** Ya influyó en el diseño 2.1, así que no demuestra mejoras. | Existente |
| S2 | Final 3.0: partición test de Open Images V7, con 3569 recortes de 95 clases de la taxonomía y 600 desconocidos de clases ajenas, sin personas ni matrículas (`fabrica/evaluacion/s2/`) | **Demostrar la mejora** | Claude. **Sellado el 2026-12-03** |
| S3 | ObjectNet, en las clases que coinciden con la taxonomía | Robustez fuera de dominio (solo evaluación, por su licencia) | Claude |
| S4 | iPhone 13 físico (`docs/validacion.md`, pruebas 1–20) | Latencia, memoria y comportamiento real | El propietario |

### 7.3 Métricas

- **Reconocimiento:**
  - exactitud equilibrada (media entre aciertos en lo conocido y rechazos de lo desconocido);
  - AUROC;
  - exactitud por clase y la peor clase;
  - ECE (calibración);
  - cobertura con una precisión de 0,95, para T1;
  - bucle de uso 2.0 tras 6 días.
- **Detección:**
  - mAP@0.5 sobre la taxonomía;
  - recall por grupo;
  - tasa de detecciones en recortes que contienen personas (debe ser 0 tras el filtrado).
- **Coste:**
  - bytes;
  - latencia p50 y p90 en Chromium WASM con un hilo, en la misma sesión que la referencia;
  - en el iPhone 13, solo en S4.
- **Estadística:**
  - 5 semillas;
  - bootstrap emparejado (10 000 remuestreos) con IC del 95 % para cada diferencia con producción.

### 7.4 Independencia

- Solo el carril claude consulta S2 y S3 y publica resultados con `sellado: true`. Las consultas se racionan:
  1 por candidato y 10 por fase (`presupuesto.json`).
- Los demás carriles solo ven las métricas agregadas de cada consulta, nunca las predicciones por imagen.
- Si un conjunto sellado influye en una decisión de diseño, deja de ser final; ocurrió con CORe50 en 2.1.
  Se sustituye y se documenta.
- **Implementación:** `fabrica/evaluacion/` (ver su README). Los protocolos están versionados en
  `protocolos.json` y los umbrales de G3–G7 en `criterios.json`; `evaluar.py` publica los resultados con
  commit y entorno, `decidir.py` aplica G1–G10, y `sellado.py` sella con semilla publicada y busca fugas y casi
  duplicados. Las listas selladas siguen `sellado.schema.json` y cada consulta sellada queda en
  `fabrica/evaluacion/consultas.jsonl`, que el validador contrasta con el presupuesto.

### 7.5 Criterios de promoción (G1–G10)

Un candidato pasa a pruebas en la app solo si cumple G1–G9. Pasa a producción solo si, además, cumple G10.

| Criterio | Exigencia |
| --- | --- |
| G1 Licencia | Pesos, código y **todos** los conjuntos usados verificados y con el uso permitido. |
| G2 Integridad | La ficha es válida, los artefactos tienen SHA-256 y la receta se reproduce (las métricas de desarrollo se repiten dentro de ±0,005). |
| G3 Sin regresión (S1) | Exactitud equilibrada con Δ ≥ −0,005 en K=5 y en el bucle 2.0, y rechazo de lo desconocido con Δ ≥ −0,02 en cada tarea. |
| G4 Mejora (S2) | Límite inferior del IC 95 % de la diferencia emparejada > 0 en la métrica principal del objetivo. |
| G5 Peor clase | Ninguna clase cae más de 0,05. |
| G6 Calibración | ECE ≤ la de producción + 0,02, y la abstención sigue funcionando. |
| G7 Coste | Descarga adicional ≤ 40 MB y latencia p90 ≤ 1,25× la de producción en Chromium. |
| G8 Privacidad | Cero clases excluidas y cero recortes con personas en los manifiestos de entrenamiento. |
| G9 Compatibilidad | Las pruebas e2e en verde, la memoria de 2.0 intacta (espacio nuevo, vectores antiguos conservados, recalculo desde miniaturas probado). |
| G10 Autorización | Autorización expresa del propietario tras la prueba S4 en su iPhone 13. |

## 8. Registro de modelos, datos, resultados y decisiones

Hay un archivo JSON por elemento. El prefijo del nombre del archivo indica qué carril puede escribirlo:

| Carpeta | Contrato | Prefijos y escritores |
| --- | --- | --- |
| `coordinacion/registro/modelos/` | `modelo.schema.json` | `base-` (claude: producción y referencias), `codex-` (candidatos), `antigravity-` (maestros), `claude-` |
| `coordinacion/registro/datos/` | `conjunto.schema.json` | `base-` (claude), `antigravity-` |
| `coordinacion/registro/resultados/` | `resultado.schema.json` | `base-` y `claude-` (los sellados, solo claude) |
| `coordinacion/registro/decisiones/` | `decision.schema.json` | `claude-` (solo el integrador) |

- El estado «aprobado» no se escribe en la ficha del modelo: lo concede una decisión. Así ningún carril
  puede aprobarse a sí mismo.
- El validador (`scripts/axiom3/validar.mjs`) comprueba los esquemas, los prefijos y las referencias
  cruzadas. Por ejemplo:
  - todo resultado apunta a un modelo registrado;
  - un candidato no puede usar datos sin licencia verificada;
  - una propuesta de producción exige autorización.
- **Referencias registradas hoy:**
  - producción: `dinov2s-q8`, `efficientdet-lite0`, `depth-anything-v2-small` y `magictouch`;
  - investigación: `dinov3-s-q4` (bloqueado por licencia) y `mobileclip-s0` (rechazado);
  - la línea base CORe50 de producción.

## 9. Contratos de integración

1. **Datos → modelos.**
   - Manifiestos `manifiesto.jsonl` con id, ruta relativa, sha256 y licencia por imagen.
   - Paquetes de etiquetas (`etiqueta.schema.json`) y de vectores (`vectores.schema.json`).
   - Codex no descarga por su cuenta: usa las recetas de `fabrica/datos/`.
2. **Modelos → evaluación.**
   - Ficha `codex-<id>-<version>.json` en estado `candidato`, con artefactos y SHA-256.
   - Instrucciones para obtener el artefacto: la receta que lo regenera y su sha256.
   - Interfaz exacta.
3. **Evaluación → integración.** Resultado sellado más una decisión `integrar_en_pruebas`.
4. **Integración → app.**
   - Cada modelo aprobado se añade a `src/perception/models.ts` como `ModelSpec`, con `file`, `bytes`,
     `sha256` y `license` copiados de su ficha.
   - Su preprocesado se implementa tal como declara `interfaz`.
   - **Extractor nuevo:** espacio nuevo. Los vectores antiguos se conservan. Las vistas se recalculan desde
     las miniaturas con el flujo de 2.0 (Memoria › Actualizar). Nunca se borran ni se reescriben los
     conceptos del usuario.
   - **Conocimiento previo (T1):** sus respuestas se muestran como «parece una taza», con estado de
     hipótesis.
     - Lo que el usuario ha enseñado o confirmado siempre tiene prioridad.
     - Nunca se guarda en la memoria sin confirmación.
     - Se abstiene igual que el reconocedor.
   - **Activación:** todo lo nuevo entra tras el ajuste «Modelos experimentales», desactivado por defecto,
     hasta que se cumpla G10.
5. **Diseño detallado y estado:** `docs/axiom3/integracion.md`. La cabeza T1 se entrega como JSON con
   `cabeza.schema.json`, se aplica en `src/perception/prior.ts` y tiene paridad probada con
   `fabrica/comun/cabeza.py`.
6. **Versionado de contratos.** Los esquemas llevan `$id …/<major>`. Un cambio incompatible crea un major
   nuevo, mantiene el anterior durante una fase y trae un script de migración.

## 10. Presupuesto computacional y económico

La fuente ejecutable es `coordinacion/presupuesto.json` y el validador falla si la fase en curso no está
autorizada.

- **Dinero: 0 USD para la fábrica.**
  - Prohibido comprar cómputo, activar planes, suscripciones o recargas, usar APIs de pago y crear cuentas
    para eludir condiciones.
  - El tope de 0,50 USD de Mistral es de AXIOM 2.0 en producción y la fábrica no lo usa.
  - Cada agente trabaja con la cuota que ya incluye el plan del propietario. Si una tarea la agotaría, se para
    y se avisa.
- **Fases y cómputo:**

| Fase | Contenido | Autorizada | Límite por trabajo |
| --- | --- | --- | --- |
| F0 | Preparación: contratos, licencias, recetas, pruebas de humo | **Sí** | 0,25 h de CPU, 2 GB de datos, sin GPU |
| F1 | Piloto de la fábrica de datos | No | 4 h de CPU, 20 GB |
| F2 | Entrenamiento de candidatos | No | 8 h de CPU o GPU gratuita ya disponible, 50 GB |
| F3 | Evaluación independiente e integración en pruebas | No | — |
| F4 | Publicación en producción | No (cada publicación) | — |

- **App:**
  - descarga adicional ≤ 40 MB;
  - latencia p90 ≤ 1,25× la de producción en la misma medida;
  - ninguna cifra de iPhone sin S4.

## 11. Prevención de regresiones

1. **Producción aislada.** `main` y los servicios de Supabase no se tocan. La CI solo publica desde `main`.
2. **Carriles con rutas exclusivas** comprobadas en cada push, más el rechazo de binarios y secretos.
3. **Conjuntos sellados** fijados antes de entrenar, con consultas racionadas y deduplicación obligatoria.
4. **Criterios G1–G10** con estadística emparejada. Ninguna mejora se acepta por una sola semilla.
5. **S1 como red de no regresión**, con el código de producción (`experiments/core50_loop.ts`).
6. **Pruebas de la app** (unitarias, legado 0.3 y e2e en Chromium y WebKit) en `axiom3/integracion` y en el
   carril claude.
7. **Conocimiento del usuario intocable.** Espacios vectoriales separados, vectores antiguos conservados,
   migración desde miniaturas y versiones de la memoria. La vuelta atrás de políticas de 2.0 sigue activa.
8. **Modelos versionados e inmutables.** Un `id@version` nunca cambia de bytes. Volver atrás consiste en
   recuperar la `ModelSpec` anterior, cuyo artefacto se conserva.
9. **Ajuste experimental desactivado por defecto** y autorización del propietario para pasar a producción.
10. **Registro de decisiones.** Cada promoción, rechazo o retirada queda escrita con sus criterios.

## 12. Usos prohibidos

La fábrica y la app no implementan, ni entrenan, ni evalúan:

- vigilancia, reconocimiento facial o identificación biométrica;
- seguimiento persistente de personas;
- lectura de matrículas o seguimiento de vehículos en circulación;
- aplicaciones de puntería o armas;
- perfiles de personas;
- recopilación de localizaciones o datos personales de terceros.

Tampoco se modifican de forma autónoma el código de seguridad, los permisos, los límites de gasto ni este
documento sin el integrador y, cuando afecte a esas garantías, sin el propietario.

## 13. Siguiente paso (F0)

Los encargos iniciales de cada carril están en `coordinacion/estado/<agente>.md`. El plan de transición a F1
y F2, con cómputo, datos, presupuesto y criterios de aceptación, está en `docs/axiom3/plan-f1-f2.md`. **No se inicia ningún
entrenamiento masivo hasta que el propietario autorice F1 o F2** en `coordinacion/presupuesto.json`.
