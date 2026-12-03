# AXIOM 3.0 · Plan de transición a F1 y F2

Propuesta del integrador para que el propietario decida. **Nada de lo que aquí se describe está autorizado.**
`coordinacion/presupuesto.json` sigue en F0. Ningún agente empieza F1 ni F2 hasta que el propietario lo autorice
de forma expresa y el integrador lo registre con la referencia de esa autorización, cosa que el validador exige.

Las cifras de este documento son de tres tipos:

- **Medido:** cifras obtenidas en este proyecto.
- **Estimado:** cálculo aproximado, que se mide en el piloto antes de comprometerse.
- **Pendiente:** dato que todavía nadie tiene.

## 0. Punto de partida (estado a 2026-12-03)

| Pieza | Estado |
| --- | --- |
| Contratos, carriles, validador y CI | Listos |
| Evaluador S1 (CORe50), criterios G1–G10, decisiones, auditoría de entregas | Listos y probados |
| **S2 sellado** (Open Images V7 test: 3569 recortes, 3361 imágenes, 95 clases conocidas y 600 desconocidos) | Listo (K2). Las imágenes se descargan para evaluar, no antes |
| S3 (ObjectNet) | Pendiente de la licencia en su fuente primaria (A1) |
| Contrato e integración de la cabeza T1 en la app (sin conectar) | Listos (K4) |
| Exportación de DINOv2 oficial a ONNX (C2) | Hecha por codex. El integrador ha reproducido el humo, pero no la paridad oficial (§5, riesgo R3) |
| Paquete CORe50 para T1 (A0) | Pendiente: antigravity se reinicia en Cloud |
| Licencias de maestros (A2), filtro de privacidad (A5), deduplicación (A6) | Pendientes |

## 1. Requisitos para pedir la autorización de F1

1. **Datos de F0 completos:**
   - A0 entregado e integrado;
   - C3 medido en desarrollo con CORe50 real;
   - A1 con al menos COCO, LVIS y ObjectNet resueltos.
2. **Piezas listas:**
   - A2: fichas de OWLv2 y de SigLIP2-B con la licencia leída en su repositorio oficial;
   - A5: filtro de privacidad con pruebas;
   - A6: deduplicación con pruebas.
3. **Las dos decisiones del propietario de §6**, sobre todo D1 (canal de artefactos).

## 2. F1 · Piloto de la fábrica de datos

**Objetivo.** Demostrar, a pequeña escala y solo con CPU, que la fábrica produce datos etiquetados **sin
trabajo manual**, con licencia comprobada, sin personas, sin fugas hacia lo sellado y con precisión medida.

### 2.1 Trabajos

| Id | Carril | Trabajo | Datos | Cómputo (estimado) |
| --- | --- | --- | --- | --- |
| F1-D1 | antigravity | Recortes de Open Images V7 **train** de las clases de la taxonomía: hasta 300 por clase, con licencia CC BY 2.0 por imagen, filtro de privacidad, exclusión de S2 y de casi duplicados | ≈ 20 000 imágenes en miniatura de unos 300 kpx, ≈ 2–3 GB | Descarga y filtrado, < 1 h de CPU |
| F1-D2 | antigravity | CORe50 ampliado: 30 fotogramas por objeto y sesión, solo en las sesiones 1, 2, 4, 5 y 6 | ≈ 0,6 GB | < 0,5 h |
| F1-D3 | antigravity | CLS de producción de F1-D1 y F1-D2 con `vectorizar.py` | ≈ 40 000 vistas | ≈ 2 h de CPU. Medido: 5,4 vistas por segundo de CPU con DINOv2-S q8 |
| F1-D4 | antigravity | **Estudio de consenso de maestros** (OWLv2 y SigLIP2-B) en 500 imágenes de Open Images **validation**, con etiquetas humanas: precisión por clase de las etiquetas automáticas | ≈ 0,1 GB | 1–3 h de CPU. Estimado: OWLv2-B a varios segundos por imagen en CPU, por medir |
| F1-K1 | claude | Descargar las 3361 imágenes de S2 **solo en el entorno del evaluador**, comprobar la licencia y calcular la referencia de producción en S2 | ≈ 0,5 GB | < 0,5 h |
| F1-K2 | claude | Fugas y casi duplicados de F1-D1 frente a S2 y S1 (`sellado.py fugas` con vectores; coseno ≥ 0,97) | — | Minutos |
| F1-K3 | claude | Auditoría de cada entrega con `auditar.py` | — | Minutos por entrega |

**Límites solicitados para F1** (ya escritos en `presupuesto.json`, sin autorizar):

- 4 h de CPU por trabajo;
- 20 GB de datos por trabajo;
- sin GPU;
- 0 USD.

Total estimado de F1: unas 6–8 h de CPU repartidas entre carriles, dentro de las cuotas que ya incluyen los
planes de cada agente.

### 2.2 Criterios de aceptación de F1 (para pasar a F2)

| Criterio | Exigencia |
| --- | --- |
| A-F1-1 Licencias | El 100 % de las imágenes usadas tiene licencia CC BY 2.0 por imagen, o la licencia verificada de su conjunto. Maestros con ficha verificada. |
| A-F1-2 Privacidad (G8) | Cero recortes con solape ≥ 0,1 con personas o matrículas, y cero clases excluidas. Recuento de descartes por motivo publicado. |
| A-F1-3 Sin fugas | Cero imágenes de S1 o S2 en los manifiestos, y cero casi duplicados con coseno ≥ 0,97, comprobado por el integrador. |
| A-F1-4 Volumen | Al menos 50 clases de la taxonomía con ≥ 200 recortes de entrenamiento y ≥ 30 de desarrollo. |
| A-F1-5 Etiquetado automático | Por clase: precisión del consenso de maestros con límite inferior de Wilson ≥ 0,90 y n ≥ 50 frente a las etiquetas humanas de validation. Las clases que no llegan **no reciben etiquetas automáticas** (§6 de la especificación). Se publica cuántas clases pasan. |
| A-F1-6 Reproducibilidad | Cada receta pasa `auditar.py` en un entorno limpio, con métricas dentro de ±0,005. |
| A-F1-7 Coste | 0 USD. Ningún trabajo supera los límites de la fase. |

**Si F1 falla A-F1-5 en casi todas las clases, F2 sigue siendo posible**: T1 y T2 pueden entrenarse solo con
las etiquetas humanas de Open Images y con la estructura de vídeo de CORe50. El etiquetado automático se
reserva entonces para F2b.

## 3. F2 · Entrenamiento de candidatos

Hay tres objetivos, por orden de valor y de coste. **Se propone autorizar F2 por objetivos**, empezando por T1 y
T2 en CPU. T3 queda para una autorización posterior.

### 3.1 T1 · Conocimiento previo de categorías (solo CPU)

- **Datos:**
  - CLS de producción de F1-D1 (Open Images train) y de F1-D2 (CORe50);
  - calibración con Open Images validation y CORe50 s8;
  - desarrollo con CORe50 s9.
- **Cómputo.** Medido en el humo: segundos. Estimado con 40 000 vectores y 5 semillas: < 0,5 h de CPU.
- **Prerregistro** antes de entrenar, en un archivo de codex que el integrador congela:
  - rejilla de hiperparámetros;
  - semillas;
  - métricas de desarrollo;
  - regla de elección.
- **Criterios de aceptación** (S2, una consulta sellada; además de G1, G2 y G5–G9):
  - G4: la referencia de producción no nombra categorías sin enseñanza, es decir, cobertura 0. T1 mejora si la
    **cobertura con precisión ≥ 0,95** en S2 tiene un límite inferior del IC 95 % mayor que 0,30. La
    precisión de lo que se muestra debe tener un límite inferior de Wilson ≥ 0,90.
  - Rechazo de lo desconocido: AUROC conocido/desconocido ≥ 0,85 en S2.
  - Calibración: ECE top-1 ≤ 0,05.
  - G3 se cumple por construcción porque el extractor no cambia. Aun así, el evaluador comprueba que S1 da
    exactamente lo mismo.
- **Integración:** `cabeza.schema.json` en `public/models/cabezas/`, detrás de «Modelos experimentales»
  (`docs/axiom3/integracion.md`). Pasar a producción requiere S4 en el iPhone 13 y G10.

### 3.2 T2 · Extractor adaptado (CPU; GPU solo si es gratuita y la autorizas)

Son dos escalones:

1. **Proyección residual sobre el CLS** (384 → 384, unos 148 000 parámetros).
   - Se entrena con los vectores en caché, solo en CPU.
   - Estimado: < 1 h de CPU con 5 semillas.
   - En la app es una multiplicación sobre el CLS actual: no cambia el modelo ONNX ni la latencia de forma
     apreciable, pero **crea un espacio nuevo**, así que hay que migrar la memoria.
2. **LoRA de rango 8** en los últimos 4 bloques de DINOv2-S oficial, con exportación q8 medida.
   - Estimación de codex, contrastada con la tasa medida de inferencia: 150 000 exposiciones por
     configuración, unas 4–6 h de CPU por semilla. Cabe en 8 h por trabajo, con una semilla por trabajo.
   - **Se mide la tasa real en un piloto de 15 minutos antes de lanzar nada.**

Condiciones del escalón 2:

- **Riesgo conocido (C2).** Las variantes q8 que conservan la fidelidad al fp32 oficial cuestan entre 1,20× y
  2,27× de latencia p90, y una pesa 44 MB. G7 exige como máximo 1,25× y 40 MB adicionales. El escalón 2
  solo continúa si su exportación cumple G7 antes de evaluar la calidad.
- **Datos:**
  - pares multivista de la misma instancia en CORe50, solo con las sesiones 1, 2, 4, 5 y 6. No se usan
    los fotogramas de s8, s9 y s11 que S1-K5 usa como fondo;
  - negativos difíciles de la misma categoría;
  - categorías de Open Images train.
- **Criterios de aceptación:** los G1–G9 completos.
  - Se exige especialmente G3: no empeorar las categorías, que es lo que hizo fracasar a DINOv3.
  - G4: mejora en S2 con el límite inferior del IC 95 % mayor que 0.
  - G9: la migración de la memoria de 2.0, probada desde las miniaturas.

### 3.3 T3 · Detector de la taxonomía (aplazado a F2b)

- **Motivo.** Requiere GPU para ser razonable.
- **Licencia pendiente.** Hay que revisar la licencia de los pesos preentrenados del esqueleto, porque los
  checkpoints de ImageNet y de COCO tienen procedencias distintas de su código (C5).
- **Requisitos.** Se pedirá cuando T1 y T2 estén resueltos y exista una GPU gratuita autorizada, o un plan de
  CPU medido.

### 3.4 Límites solicitados para F2

- 8 h de CPU por trabajo;
- 50 GB de datos por trabajo;
- GPU solo si es gratuita y la autorizas expresamente;
- 0 USD.

Total estimado:

- T1: < 1 h de CPU;
- T2, escalón 1: < 1 h;
- T2, escalón 2: unas 25 h de CPU en 5 trabajos, solo si el escalón 1 y el piloto de tasa lo justifican.

Consultas selladas: como máximo 1 por candidato y 10 en la fase.

## 4. Cómo se autoriza y cómo se para

1. Tú escribes en una conversación con Claude Code, por ejemplo, «Autorizo F1 con los límites del plan».
2. El integrador cambia `fase_actual` a F1, marca la fase como autorizada y anota en
   `autorizacion_propietario` la fecha y tu frase literal. El validador rechaza cualquier fase autorizada sin
   esa anotación, así que ningún agente puede autorizarse solo.
3. Los agentes lo reciben al fusionar `axiom3/integracion`.
4. **Parada.** Si escribes «Para F1» (o F2), el integrador vuelve la fase a no autorizada. Los agentes paran
   en su siguiente sincronización. Lo ya producido se conserva, pero no se integra.
5. Cada fase termina con un informe del integrador sobre los criterios A-F1 o G1–G10. Pasar a la siguiente
   fase vuelve a necesitar tu autorización.

## 5. Riesgos y cómo se controlan

| Riesgo | Control |
| --- | --- |
| R1 · Se agota la cuota incluida de un agente | Se para y se avisa en su estado. No se compra cómputo. |
| R2 · Las dos nubes no comparten disco | Las recetas son deterministas y cada carril regenera los datos. Los artefactos grandes necesitan la decisión D1. |
| R3 · La paridad oficial de C2 no está reproducida por el integrador | La red de su entorno bloquea `codeload.github.com`, y el permiso de ejecución impidió la comparación alternativa con el código de DINOv2 descargado. Hay que reproducirla antes de usar esos ONNX en T2, con la red adecuada o con tu permiso para ejecutar ese código aquí. |
| R4 · El extractor de producción no es el fp32 oficial | Codex midió un coseno mínimo de CLS de 0,91 entre el fp32 oficial y el q8 de producción. Todo extractor de la fábrica es un **espacio nuevo** y obliga a migrar la memoria. T1 usa los vectores de producción y no se ve afectado. |
| R5 · Imágenes de Open Images caducadas en Flickr | Se usan las copias oficiales del conjunto (miniaturas y su servidor de descargas), con la licencia por imagen de los metadatos. Se registra cuántas faltan. |
| R6 · Pocos ejemplos por clase en S2 | 23 clases tienen menos de 20 recortes en S2. La peor clase (G5) se calcula solo con las de n ≥ 20, y las demás se agregan. |
| R7 · CORe50 se sirve por HTTP | La integridad se comprueba con las huellas SHA-256 publicadas (`fabrica/comun/core50/fotogramas.jsonl`). |
| R8 · Los vectores q8 no son reproducibles bit a bit | La cuantización dinámica hace que el CLS dependa de la CPU, de ORT y del lote (coseno 0,97–0,99, auditoría de A0). La paridad entre nubes es exacta en los datos y numérica en los vectores (`paridad_paquete.py`). El evaluador vectoriza con lote 1 (`--individual`), como el reconocimiento en vivo. La app también mezcla lotes 1, 2 y 8: no se cambia en F0, pero T1 debe demostrar que tolera esa variación. |

## 6. Decisiones del propietario

| Id | Decisión | Recomendación del integrador |
| --- | --- | --- |
| D1 | **Canal para los artefactos grandes** (ONNX de 20–45 MB y paquetes de vectores), que no pueden ir en git | **Releases de GitHub** en este repositorio, marcadas como preliminares y publicadas solo por el integrador tras auditar. Son gratuitas en un repositorio público, pero dejan los archivos visibles. Alternativa sin publicar nada: regenerar por receta, lo que hace T2 mucho más lento de auditar. |
| D2 | Hosts de red de cada entorno en F1 | Antigravity: `bias.csr.unibo.it`, `storage.googleapis.com` y el servidor oficial de imágenes de Open Images. Codex: además, `dl.fbaipublicfiles.com` (ya concedido). |
| D3 | GPU en F2 | No por ahora: T1 y T2 caben en CPU. Se replantea para T3. |
| D4 | Autorizar F1 | Cuando se cumplan los requisitos de §1. |
| D5 | Autorizar F2 (T1 y T2) | Después de cumplir A-F1. |
