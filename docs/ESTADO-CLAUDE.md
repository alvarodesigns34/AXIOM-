# Estado del trabajo (relevo técnico · 2026-12-10)

> **Documento de entrada para cualquier sesión nueva (sin contexto previo).**  
> **Rama principal y única fuente de producción:** `main` (Etapa 20 por Claude Code).  
> **Relevo vigente (Operación Horizonte):** [`docs/relevo/OPERACION-HORIZONTE.md`](relevo/OPERACION-HORIZONTE.md); el anterior, [`docs/CONTINUACION.md`](CONTINUACION.md), queda como histórico.  
> **App publicada:** `https://alvarodesigns34.github.io/AXIOM-/`  
> **Borde Cloudflare en vivo:** `https://axiom.alvarodesigns34.workers.dev/`

---

## 0. Etapa 20 (Claude Code, 2026-12-10): movimiento, análisis progresivo, afirmaciones verificables y preguntas sobre la grabación

- **Movimiento de cámara frente a movimiento de objetos** (`src/perception/egomotion.ts`):
  - El desplazamiento global solo cuenta como paneo si lo respalda la mayoría neta de una rejilla de 3×3 bloques: los que mejoran con el desplazamiento menos los que empeoran (`blockSupport`).
  - Banco de fotos sin cambios: desarrollo F1 0,964; validación P 1,0, R 0,95, F1 0,974.
  - Barrido sintético (`experiments/movimiento/barrido_objeto.mts`): con un objeto grande moviéndose sobre un fondo fijo con textura, 0 de 360 paneos falsos, frente a 1 sin la regla. **Efecto pequeño.**
  - Banco de 24 vídeos deterministas:
    - escenas con «paneo y objeto»: pistas espurias 11 → 11,25;
    - escena de cámara fija: cobertura 0,989 → 0,985.
    - Sin mejora significativa en vídeo; detalle en `experiments/resultados/movimiento-egomovimiento-2026-12-10.json`.
  - **Límite conocido:** un objeto sobre un fondo totalmente uniforme se sigue leyendo como paneo.
  - No se calculan velocidades físicas a partir de píxeles.
- **Análisis progresivo durante la grabación** (`src/intelligence/progressive.ts`, `observer.ts`):
  - Libro local de observaciones provisionales, sin coste: conceptos con al menos 2 apoyos y p ≥ 0,5, y movimiento de cámara.
  - El HUD muestra hasta 3, marcadas «Provisional».
  - Opción desactivada por defecto: «Lectura de Mistral durante la grabación» (`livecheck.ts`):
    - como máximo 2 llamadas, la primera a los 20 s y separadas por al menos 60 s;
    - comprueba el presupuesto antes de llamar;
    - envía un fotograma clave solo en modo personal, nunca en Calle agregada.
  - El informe final revisa cada provisional como confirmada, descartada o sin datos.
- **Informe con afirmaciones tipadas:**
  - Hasta 8 afirmaciones, cada una de tipo observación, inferencia, hipótesis, predicción o confirmado, con su intervalo en segundos y su evidencia.
  - AXIOM comprueba el intervalo y las cifras; un «confirmado» sin respaldo baja a «inferencia».
  - Se exporta en Markdown y HTML.
- **Preguntas sobre una grabación ya analizada** (`askvideo.ts`, `AskRecording.tsx`):
  - responde con citas a segundos concretos (que saltan al vídeo) y marca las cifras sin respaldo;
  - no envía imágenes.
- **Servidor:** Edge Function `axiom` **v21** (`axiom-edge-7`):
  - el esquema del informe añade `claims` y `provisional_review`; las respuestas antiguas siguen siendo válidas;
  - tope de 10 000 tokens en los informes.
  - Prueba real desde la fábrica con una grabación real de 15,7 s, a 43 073 µUSD:
    - 8 afirmaciones bien tipadas;
    - descartó la provisional falsa puesta a propósito («piano»);
    - corrigió una detección local («camión» → coche aplastado);
    - usó 8 147 tokens de salida, por eso el margen.
- **T6 v2:** reentrenado con un remuestreo sin sesgo de confianza y solo con imágenes con cajas (el bucket público da 404 al resto). **No mejora** a la 1.2.0 en la misma mitad B (mAP +0,004, IC95 [−0,001, +0,011]; la cobertura baja 0,008): no se publica. La 1.2.0, medida sin sesgo, mantiene sus cifras (mAP 0,887; top-1 97,0 %). Script: `fabrica/entrenamiento/t6/comparar_cabezas.py`.
- **Sin probar todavía:**
  - la lectura en directo y las preguntas sobre la grabación con una sesión real de la app; solo se han probado con simulaciones y desde la fábrica;
  - nada de esta etapa se ha probado en un iPhone o iPad físico.
- **Batería:** validar, tsc, 165 pruebas unitarias, 12 heredadas, build y E2E (42 pasan, 2 omitidas por diseño). Todo en verde.

## 0a. Etapa 19 (Claude Code, 2026-12-10): campaña de elevación, corrección de etiquetas y Mistral como profesor

- **Error grave encontrado y corregido en las etiquetas de T6.**
  - Open Images escribe la confianza como `"1"` o `"1.0"`. `fabrica/entrenamiento/t6/datos.py` comparaba `conf == "1"`, así que el 85 % de los positivos verificados (los escritos como `"1.0"`) se trataban como negativos.
  - Consecuencias: la cabeza **T6 1.0.0 se entrenó con etiquetas erróneas** y **sus métricas publicadas quedan retiradas** (ver la sección 0a). Además, el veto de privacidad (imágenes con personas) se saltaba esas imágenes.
  - Corrección: comparación numérica, y [`corregir_etiquetas.py`](../fabrica/entrenamiento/t6/corregir_etiquetas.py) reconstruye positivos y negativos.
  - Veto: **909 imágenes más con personas** retiradas del conjunto y borradas del disco (validation 203, train 706).
  - Positivos verificados tras la corrección: validation 12 189 → 40 589, train 70 931 → 115 845.
- **Presupuesto reconciliado.**
  - El gasto que cuenta el servidor era **0,491184 USD**, no los 0,324 USD documentados: `axiom_reserve` borraba las filas inciertas o fallidas al reintentar, y su coste desaparecía de `axiom_usage` aunque los contadores eran correctos.
  - La migración [`20261209000003_axiom_v7_campana_auditoria.sql`](../supabase/migrations/20261209000003_axiom_v7_campana_auditoria.sql) crea `axiom_private.usage_archive` (cada reintento se archiva antes de borrarse) y una fila de reconciliación.
  - Aplica la ampliación autorizada de **1,75 USD**: tope global 2,241184 USD y tope de la fábrica 1,948245 USD.
- **Mistral como profesor (Fase D), medido.**
  - Aprendizaje activo: [`profesor_activo.py`](../fabrica/entrenamiento/t6/profesor_activo.py) elige conceptos sin verificar cerca del umbral y mezcla controles ocultos con etiqueta humana.
  - Puntuación: [`evaluar_profesor.py`](../fabrica/entrenamiento/t6/evaluar_profesor.py) solo cuenta las etiquetas verificadas vigentes.
  - Resultados en las mismas 32 imágenes de *train*:

    | Profesor | Sensibilidad | Especificidad | Precisión | Coste |
    |---|---|---|---|---|
    | Small, 8 imágenes por consulta a 448 px | 0,481 | 0,750 | 0,893 | ≈ 80 µUSD por imagen |
    | Large 4 con razonamiento bajo, 4 a 640 px | **0,827** | 0,667 | **0,915** | ≈ 2 900 µUSD por imagen |

  - Varios «falsos positivos» de Large 4 son errores de las propias negativas de Open Images: un vagón de tren como «no vehículo terrestre», una fachada como «no edificio».
  - **Decisión:** las respuestas del profesor no se usan como verdad ni como supervisión. Su precisión medida sigue por debajo de la de la cabeza en clases verificadas, y la ganancia en conceptos sin verificar no se puede medir sin etiquetas humanas.
  - Gasto de la campaña en la fábrica: **0,166874 USD**. Incluye 0,051288 USD de cuatro intentos de Large 4 que razonaron hasta agotar el máximo de tokens; desde entonces, la fábrica no reintenta cortes por longitud ni errores 4xx.
- **T6 1.2.0 publicada (02:40 UTC; sustituye a la 1.1.0)** ([`public/models/cabezas/t6-vocab-siglip2-1.2.0.json`](../public/models/cabezas/t6-vocab-siglip2-1.2.0.json), informe en [`experiments/resultados/t6-vocab-siglip2-1.2.0.json`](../experiments/resultados/t6-vocab-siglip2-1.2.0.json)):
  - Misma receta que la 1.1.0 más 15 371 recortes de caja con peso 0,5. La app usa el vocabulario en recortes de foco
    (en vivo) y en fotogramas completos (vídeo); la 1.1.0 solo había visto imágenes completas.
  - El peso se eligió en la mitad A: el mayor acierto en recortes sin salir de la banda de ruido del mAP de imágenes.
    Con peso 1, el mAP de imágenes en A bajaba a 0,9013, fuera de la banda 0,9039–0,9067.
  - Mitad B, mismo script e IC95 por bootstrap emparejado por imagen:

    | Métrica | 1.1.0 | 1.2.0 | Diferencia |
    |---|---|---|---|
    | Imágenes: mAP | 0,8805 | 0,8783 | −0,0022, IC95 [−0,0065, +0,0035]: sin diferencia significativa |
    | Imágenes: «también veo» (precisión / cobertura) | 96,7 % / 0,299 | 96,5 % / 0,295 | — |
    | Recortes: mAP (84 clases) | 0,8781 | 0,8835 | +0,0054, IC95 [−0,0069, +0,0163]: sin diferencia significativa |
    | Recortes: top-1 igual a la etiqueta de la caja (2 312) | 35,3 % | **46,0 %** | **+10,7 puntos, IC95 [+9,1, +12,3]** |

  - Verificación: el JSON exportado se reevalúa igual que el informe; la paridad TS/Python es de 200/200 vectores;
    reentrenar con los valores por defecto da los mismos pesos, bit a bit; en la app real carga en 3,1 s y etiqueta
    5 de 6 fotos de forma plausible (la sexta se abstiene). La 1.1.0 queda en el historial de git como reversión.
  - El top-1 contra la etiqueta de la caja es estricto: «persona» frente a «hombre» cuenta como fallo.
- **T6 1.1.0** (sustituida por la 1.2.0; informe en [`experiments/resultados/t6-vocab-siglip2-1.1.0.json`](../experiments/resultados/t6-vocab-siglip2-1.1.0.json)):
  - Reentrenada con las etiquetas corregidas, solo con imágenes completas.
  - El umbral base es el más bajo que da un 97 % de precisión multietiqueta global en la mitad A.
  - Comparación en la mitad B, con las etiquetas corregidas y el mismo script para ambas:

    | Métrica | 1.0.0 (retirada) | 1.1.0 |
    |---|---|---|
    | mAP (159 clases) | 0,860 | **0,880** |
    | Acierto top-1 | 96,2 % | **96,4 %** |
    | AUROC macro | 0,803 | **0,825** |
    | ECE | 0,344 | **0,205** |
    | «También veo»: precisión | 95,6 % | **96,7 %** |
    | «También veo»: cobertura | 0,207 | **0,299** |
    | «También veo»: etiquetas por imagen | 1,14 | 1,70 |

  - Las probabilidades no están calibradas: la app usa solo los umbrales y no muestra la probabilidad.
- **Servidor:** Edge Function `axiom` **v19** (`axiom-edge-6`). En la fábrica, Large 4 va con `reasoning_effort: low` y 2500 tokens más de margen; el proveedor no admite `none`.
- **Flujo de coordinación** (fallo #342 y siguientes), arreglado sin reescribir el historial:
  - el control de carriles compara con `merge-base origin/main` y no con la rama de integración desfasada;
  - los ONNX de más de 20 MB (dinov2s, dinov2s-T3 y profundidad) se sirven en partes de 15 MB desde el propio origen, con el espejo de Cloudflare como respaldo. Cada parte se verifica con el SHA-256 del fichero completo ([`scripts/dividir-modelo.mjs`](../scripts/dividir-modelo.mjs), `localParts`).
  - El flujo pasa en verde en la rama (50753a9).
- **Vídeo.**
  - Muestreo adaptativo: una segunda pasada mide instantes extra donde hay corte de plano, actividad o cambio de objetos.
  - El inventario pondera la presencia por el tiempo que representa cada muestra.
  - Comprobado en Chromium con un WebM generado: un corte en el segundo 4 queda acotado entre 4,0 y 4,5 s (antes, entre 3,5 y 4,5 s).
- **Agente:** no repite herramientas ya ejecutadas con los mismos argumentos y, si un paso solo repite, el siguiente es el último.
- **Hipótesis con naturaleza explícita:** cada una se marca como predicción estadística, correlación o causa por comprobar, con una frase que explica la diferencia. Las métricas predichas se muestran en español.
- **Datos de ejemplo distinguibles:** la etiqueta «Ejemplo» aparece en la lista de sesiones, y el agente y el informe saben que no son mediciones del usuario.
- **Batería de esta etapa:** `npm test` 141/141, E2E Chromium 42 pasan y 2 se omiten (igual que antes), validador y typecheck en verde. WebKit no está disponible en este servidor.
- **Despliegue verificado (02:10 UTC):** CI de main en verde (verify y publish). GitHub Pages y el borde Cloudflare
  sirven `t6-vocab-siglip2-1.1.0.json` con el SHA-256 del repositorio (`4a6bc91f…`); la 1.0.0 ya no se sirve.
- **Después de publicar (en la rama):** el grafo muestra los tipos en español; «Informe IA» pasa a «Informe»; y todo
  el texto que lee una persona usa coma decimal (`src/intelligence/es.ts`: `num()` y `deci()`, que respeta versiones
  y fechas). Los datos para Mistral, las coordenadas SVG y el CSS conservan el punto. `npm test` 142/142; E2E 42 pasan
  y 2 se omiten.
- **Pendiente (honestidad):**
  - Nada de esta etapa se ha medido en un iPhone 13 ni en un iPad A16 físicos.
  - ~~Las latencias no se habían repetido.~~ Medidas a las 02:45 UTC, con la CPU libre, en un servidor Linux con Xeon a 2,1 GHz y 4 núcleos, Chromium de escritorio, ONNX Runtime Web en WASM con un hilo y 12 inferencias
    (`experiments/medir_latencia_escritorio.mjs` → `experiments/resultados/latencia-escritorio-2026-12-10.json`).
    **Son cifras de escritorio, no de iPhone ni de iPad:**

    | Extractor | Tamaño | p50 | p90 | Calentamiento |
    |---|---|---|---|---|
    | DINOv2-S base (`MatMulInteger`) | 24,4 MB | 319 ms | 331 ms | 0,4 s |
    | T4 v3 (QDQ: `DequantizeLinear` + `MatMul` en coma flotante) | 23,1 MB | 533 ms | 546 ms | 1,4 s |
    | SigLIP 2 q4 (T5 y T6) | 63,2 MB | 1 537 ms | 1 570 ms | 4,1 s |

  - **Hallazgo:** T4 v3 tiene la misma arquitectura que la base, pero tarda un 67 % más porque está cuantizado en
    formato QDQ, y en WASM esos pesos se descuantizan y se multiplican en coma flotante. Propuesta para el carril
    de antigravity: recuantizar en dinámico (`MatMulInteger`) y verificar la paridad del coseno (≥ 0,999) y la
    precisión de su cabeza antes de sustituirlo. No se ha cambiado: el modelo y su cabeza calibrada son de ese carril.

## 0b. Etapa 18 (Claude Code, 2026-12-09): vocabulario abierto de 1449 conceptos y búsqueda en lo que se ve

> **Retractación (2026-12-10):** las métricas de esta sección (mAP 0,654 → 0,696, top-1 67,9 % → 78,5 %, precisión 79,1 %)
> se midieron con etiquetas corrompidas por el error de `datos.py` descrito en la Etapa 19 y **no son válidas**. Lo mismo vale
> para la frase de la Fase D y el gasto de 0,324 USD. Se conservan solo como registro histórico.

- **Cabeza T6 entrenada y publicada** (`public/models/cabezas/t6-vocab-siglip2-1.0.0.json`, retirada el 2026-12-10 y sustituida por la 1.1.0; sigue en el historial de git para volver atrás; 3,1 MB, formato `axiom3-cabeza-2` con su contrato [`coordinacion/contratos/cabeza-vocab.schema.json`](../coordinacion/contratos/cabeza-vocab.schema.json)):
  - 1449 conceptos cotidianos sobre el pooler 768-D de SigLIP 2, sin conceptos de personas.
  - Es multietiqueta, con umbral propio por clase. Pesos en float16 con SHA-256.
  - Parte de los embeddings de texto de SigLIP 2 (zero-shot) y se ajusta con las etiquetas verificadas de 15 412 imágenes de Open Images V7 *train*.
  - Receta: [`fabrica/entrenamiento/t6/entrenar_vocab.py`](../fabrica/entrenamiento/t6/entrenar_vocab.py). Exportación: `exportar_vocab.py`, con 83 correcciones de nombres en español.
- **Evaluación honesta** ([`experiments/resultados/t6-vocab-siglip2-1.0.0.json`](../experiments/resultados/t6-vocab-siglip2-1.0.0.json)):
  - La partición *validation* se divide por imagen en dos mitades fijas:
    - A elige la época, los hiperparámetros (rejilla de 17 combinaciones) y los umbrales;
    - B solo informa.
  - No se usaron `test` ni los conjuntos sellados.
  - En B (2595 imágenes, 149 clases evaluables):
    - **mAP 0.654 → 0.696**;
    - **acierto top-1 67.9 % → 78.5 %**;
    - «También veo…» con objetivo de precisión 0,8: **precisión 79.1 %**, cobertura 34.5 % de las etiquetas verificadas, 1.14 etiquetas por imagen.
  - **Límite:** solo 156 de 1449 clases tienen datos para calibrar su umbral. El resto usa un umbral global conservador, elegido en A, y su precisión no está medida clase a clase.
- **En la app:**
  - Con el motor de alta precisión, la hoja de Interpretación muestra **«También veo…»**. Cada etiqueta se puede tocar para usarla como nombre al enseñar.
  - El análisis de grabaciones etiqueta hasta 48 fotogramas con conceptos de escena. Esos conceptos entran en:
    - el inventario;
    - el resumen que recibe Mistral;
    - la búsqueda entre grabaciones.
  - Si el vocabulario falta o está dañado, todo sigue funcionando sin él.
  - Se guarda al primer uso, no al instalar: el núcleo de la app sigue en 2,0 MB.
  - Verificado en Chromium con SigLIP 2 real: las etiquetas de TypeScript son idénticas a las de Python. En 6 fotos de *validation*, 3 reciben etiqueta, todas correctas, sin falsos positivos. En este servidor sin GPU, SigLIP tarda unos 1,6 s por imagen.
- **Preguntar localiza en local (0 USD):**
  - Responde a «¿dónde aparece…?», «¿en qué grabaciones sale…?» y «busca…» con `search_all_recordings`, con evidencias que saltan al instante.
  - Las preguntas rápidas se anticipan con lo que de verdad aparece en tus grabaciones.
- **Carriles de la grabación** en el Informe: tramos, luz y un carril por objeto o concepto. Tocar un punto salta a ese instante.
- **Validador:** `scripts/axiom3/validar.mjs` aplica el contrato que corresponde a cada `formato` de cabeza.
- **Fase D (Mistral como profesor):** descartada por ahora, con criterio. Open Images ya aporta etiquetas verificadas por personas, y etiquetar con Mistral añadiría coste y ruido sin una ganancia medible. Gasto Mistral sin cambios en esta etapa: **0,324 USD** de 1,00 USD.
- **Pendiente (honestidad):**
  - Nada de esto se ha medido en un iPad A16 ni en un iPhone 13 físicos: ni la latencia de SigLIP 2 ni la del etiquetado de grabaciones.
  - ~~La vectorización de recortes de cajas sigue en curso.~~ Terminada: la 1.2.0 se entrena con recortes (Etapa 19).

## 0c. Etapa 17 (Claude Code, 2026-12-09): portada nueva y Mistral que ve las grabaciones

- **Portada rediseñada (Fase A):** la pantalla de inicio es ahora el archivo de observaciones: «Tus observaciones», un visor oscuro «Abrir cámara» como único gesto, acciones «Usar una foto» e «Investigar», lista de recientes que abre el informe de cada grabación y la memoria con acceso a Evolución. La barra superior solo aparece con la cámara activa (botón «Inicio»). Neutros `#f5f5f7` / `#1d1d1f` y un único acento `#0066cc`; cristal solo sobre la cámara.
- **Escáner de grabaciones en el dispositivo (0 USD)** ([`src/intelligence/videoscan.ts`](../src/intelligence/videoscan.ts)): al detener una grabación se recorre el vídeo (~1 muestra/s) con luz, movimiento, cortes de plano y objetos (EfficientDet sin personas) → cronología, tramos e inventario guardados en la sesión. Genera **hojas de contacto** (mosaicos ≤ 1024 px con la marca de tiempo impresa en cada viñeta) y fotogramas sueltos para el agente.
- **Búsqueda verificada en el vídeo:** cada salto comprueba que el vídeo llegó al instante pedido y que el fotograma está pintado; si no, el fotograma se descarta. Antes se enviaba en silencio el fotograma anterior con la marca nueva (fallo hallado en la prueba en vivo: el «7,0 s» era el del segundo 2).
- **JPEG sin perfil ICC:** Chrome incrusta un segmento APP2 en los JPEG del lienzo y el servidor lo rechaza; la limpieza (`src/intelligence/jpeg.ts`) se aplica ahora a todas las hojas y fotogramas, no solo a los del informe.
- **Informe con Mistral que ve la grabación:** envía la cronología, hasta 3 hojas de contacto y 2 fotogramas, y devuelve descripción de la escena, capítulos, inventario de objetos, observaciones visuales y lagunas. Se guarda por sesión. **Medido en vivo** (grabación simulada de 15,6 s con 6 fotos reales de la partición *validation* de Open Images): Large 4 describió los 7 planos, corrigió al detector local («camión» y «barco» eran un coche abandonado) y encontró lo que el dispositivo no detectó (ave roja, magnolio, escultura de dragones). Coste: **0,037 USD por informe** (6013 tokens de entrada, 6871 de salida, 68 s).
- **Agente con 18 herramientas**, entre ellas `view_frames`, `search_timeline`, `inventory_objects` y `search_all_recordings`: el agente pide fotogramas y los recibe en el paso siguiente. Medido en vivo: 0,014 USD por paso con 3 fotogramas.
- **Servidor:** Edge Function `axiom` **v17** (`axiom-edge-5`) y migración `20261209000002_axiom_v6_informe_largo.sql` (salida máxima de 8000 tokens). El informe usa `reasoning_effort: low`: con `medium` o con el valor por defecto, Large 4 gastaba los 8000 tokens razonando y no llegaba a escribir el JSON (dos intentos fallidos medidos: 0,025 y 0,042 USD). La ruta privada de fábrica (`x-axiom-action: fabrica`, con token cuyo hash está en `axiom_private.config` y tope propio de 0,60 USD) admite los modos `informe` y `agente` para probar sin cuenta de usuario y devuelve un diagnóstico cuando falla.
- **Gasto Mistral acumulado a 2026-12-09:** **0,324 USD** de 1,00 USD; de ellos, 0,198 USD en la fábrica (0,078 USD de vocabulario y 0,120 USD de pruebas de informe y agente).
- **Pendiente (honestidad):** nada de esto se ha medido aún en un iPad A16 ni en un iPhone 13 físicos. El entrenamiento de vocabulario abierto con SigLIP 2 (Fase C) está en curso y todavía no está publicado.

## 0d. Etapa 16 (Claude Code, 2026-12-08): estética, HUD, Grabar, noche e inteligencia verificada

- **Visor estilo Cámara de iOS:** selector **Identificar · Grabar · Medir**, disparador contextual, contador de grabación e interruptor Personal/Agregado; tipografía del sistema, paleta agrupada de iOS y controles de 44 px.
- **Modo Grabar:** graba el vídeo real (solo modo personal, solo en el dispositivo), lo enlaza a la sesión y al detener abre el Informe de esa grabación. En Calle agregada nunca se guarda vídeo.
- **Poca luz:** realce nocturno automático (`src/perception/lowlight.ts`) en detector, reconocimiento, enseñanza, Preguntar, Escena/OCR, análisis de vídeo y fotogramas de informes; aviso «Poca luz» y ajuste para desactivarlo. Resultado de la simulación en [`experiments/resultados/poca-luz-v1.json`](../experiments/resultados/poca-luz-v1.json) (pendiente de medir en hardware real).
- **Inteligencia verificada:** el agente Mistral parte de evidencia local previa (0 USD), verifica cada cifra y cita y corrige en 1 paso si hace falta; los informes IA retiran métricas inventadas, descartan citas a sesiones inexistentes y usan fotogramas nítidos del vídeo grabado.
- **Auditoría de HUD** (`test/e2e/hud.spec.ts`): detectó y se corrigieron 6 fallos reales (portada desplazable en iPhone, pestañas de Investigar aplastadas, barra inferior bajo Medir, carril de iPad desbordado, avisos sobre títulos, Investigar inaccesible desde la cámara).
- **Servidor:** Edge Function `axiom` **v11** (`axiom-edge-3`) desplegada el 2026-12-08 con instrucciones de Mistral mejoradas (poca luz, evidencia previa, cifras literales y corrección del verificador) y los mismos esquemas JSON; verificada en vivo (CORS 204, sin sesión 401, origen ajeno 403). Base de datos y Cloudflare sin cambios; 0 USD gastados en esta etapa.
- **Hallazgo de seguridad resuelto:** el único usuario de Supabase era la cuenta temporal `axiom-pruebas@axiom-test.local`, que seguía con acceso a Mistral (tope propio 0,25 USD, 0,0806 USD gastados) en contra de lo documentado. Con la confirmación del propietario se le retiró el acceso el 2026-12-08 (`external_enabled = false`, sin borrarla). Ese mismo día se generó un **código de alta nuevo de un solo uso** para el correo del propietario (solo se guarda su hash SHA-256 en `axiom_private.config`; intentos a 0). **Pendiente:** que el propietario cree su cuenta en Ajustes › Crear con código; el disparador `axiom_enroll_owner` la inscribe con el tope global de 1,00 USD (0,9194 USD disponibles).

## 1. Dónde estamos hoy (Etapas 1–15 completadas)

Entre el 2026-12-03 y el 2026-12-08, AXIOM evolucionó desde AXIOM 2.0 + fábrica multiagente de modelos hasta una **plataforma experimental de inteligencia visual y de datos** completa para **iPad A16 de 11" en horizontal** e **iPhone 13** ([`docs/axiom3/hoja-de-ruta.md`](axiom3/hoja-de-ruta.md)):

### Lo que ya está construido, probado y publicado en vivo

1. **Identidad visual y rediseño Apple claro minimalista:**
   - Nueva paleta clara HIG (`#f5f5f7` fondo, `#ffffff` tarjetas elevadas, `#0066cc` azul óptico, `--accent-text: #004ea2`, barras translúcidas con desenfoque) en [`src/ui/styles.css`](../src/ui/styles.css).
   - Nuevo logotipo óptico geométrico ([`public/icons/axiom.svg`](../public/icons/axiom.svg), `axiom-512.png`, `axiom-192.png`, `apple-touch-icon.png`, [`AxiomMark`](../src/ui/icons.tsx)).
   - **0 infracciones WCAG 2.2 AA (`axe-core`)** y 0 desbordamiento horizontal en iPhone 13 (`390×844`), iPad 11" horizontal (`1180×820`) y WebKit iPhone.

2. **Mesa de trabajo `Investigar` (`src/ui/InvestigateSheet.tsx`, 3 paneles en iPad horizontal):**
   - **Explorar:** sesiones de cámara o vídeos importados persistentes tras recargar en IndexedDB v4 (`media`, hasta 120 MB) con reproductor cuadro a cuadro (`−0,1 s` / `+0,1 s`), re-análisis de tramos/zonas, **editor táctil de zonas y líneas de cruce** ([`ZoneCanvas.tsx`](../src/ui/ZoneCanvas.tsx)) y gráfica de tendencia con punto de cambio (`CUSUM`).
   - **Informe y grafo (`BriefingPanel.tsx`, `OntologyGraph.tsx`):**
     - Informe local instantáneo (`0 USD`) con dinámica de flujo (`analyzeFlowDynamics`), dirección dominante, ráfagas/congestión (CV), anomalías e hipótesis rivales (`src/intelligence/briefing.ts`).
     - Botón **«Elaborar informe con Mistral Large 4»** (`mode: 'briefing'`): combina métricas locales + hasta 2 fotogramas JPEG con limpieza binaria EXIF/ICC/COM (`cleanJpegSegments`). En **`Calle agregada`** nunca envía imágenes (0 fotogramas garantizados).
     - Citas temporales tocables que saltan al segundo exacto del vídeo, exportación **HTML/PDF** y **Markdown**, y **Grafo Ontológico interactivo** (Escenas, Sesiones, Objetos, Fuentes CSV, Reglas, Hipótesis).
   - **Comparar, Preguntar (14 herramientas + Agente Mistral Large 4), Mediciones (reglas sin código) y Datos (CSV, hipótesis rivales y aprendizaje real con rollback en `RuntimePolicy`).**

3. **Motor visual local dual + filtro multiobjeto de reflejos:**
   - **Rápido (por defecto):** `dinov2s-t3-q8.onnx` (`23,1 MB`, Apache-2.0) + cabeza `t4-cabeza-v3@3.0.0` (90 categorías, 384D).
   - **Alta precisión (selector en Ajustes):** **`SigLIP 2 ViT-B/16 Q4`** (`63,21 MB`, Apache-2.0, **0 bytes en git**, **0 USD**) dividido en `.part0` (`32 MB`) + `.part1` (`31,2 MB`) en Supabase Storage público `models`, servido por Cloudflare Edge (`axiom.alvarodesigns34.workers.dev`) con caché inmutable de 1 año, ensamblado en un buffer con verificación SHA-256 en [`src/perception/models.ts`](../src/perception/models.ts) y cabeza [`t5-siglip2-cabeza-1.0.0.json`](../public/models/cabezas/t5-siglip2-cabeza-1.0.0.json) (768D, 90 clases; **79,3 %** cobertura fuerte, **93,6 %** precisión).
   - Memoria personal del usuario intacta en `dinov2s-q8-cls-v1`.
   - Detector de movimiento resistente a reflejos especulares, sombras y sacudidas (`updateAdaptiveBackground` + `extractMotionBlobs` + `frameShakeScore`, `MOTA 97,0 %` y `0 FP` en benchmark controlado).

4. **Infraestructura nube en vivo (Supabase + Cloudflare + Mistral Large 4):**
   - **Supabase (`waywemumfoperzdxzmxm`):** migración `20261208000001_axiom_v4_frontier_models.sql` aplicada y Edge Function **`axiom` v11** (`supabase/functions/axiom/handler.js`, `axiom-edge-3`, `verify_jwt: false`) desplegada. Enruta **todos los modos** (`identify`, `scene`, `chat`, `investigate`, `agent_step`, `briefing`) a **`mistral-large-4-0`** con `reasoning_effort` (`low`/`medium`) y esquema JSON estricto.
   - **Cloudflare Workers (`axiom`):** [`cloudflare/axiom-edge/worker.js`](../cloudflare/axiom-edge/worker.js) desplegado en `https://axiom.alvarodesigns34.workers.dev/`. Cachea la app, los ONNX locales y las partes de `SigLIP 2 Q4`.

---

## 2. Presupuesto, verificación y seguridad al día de hoy

- **Presupuesto Mistral (2026-12-10):** tope global **2,241184 USD** = 0,491184 USD ya gastados antes de la campaña + 1,75 USD autorizados por el propietario el 2026-12-09. La fábrica tiene su propio tope de **1,948245 USD** dentro del global. Gasto de la fábrica verificado: 0,365119 USD acumulados (0,166874 USD en esta campaña). Sin recargas, compras ni suscripciones. Resto de servicios estrictamente a **0,00 USD**.
- **Seguridad / limpieza:** lo que se documentó como hecho (cuenta temporal `axiom-pruebas@axiom-test.local` deshabilitada) no se cumplía según la base de datos; se corrigió el 2026-12-08 (`external_enabled = false`). Ver la sección 0.
- **Pruebas automatizadas en verde:**
  - `node scripts/axiom3/validar.mjs` ✓
  - `npm run typecheck` ✓
  - `npm test` → **107/107** ✓
  - `node --test legacy/v03/test/*.test.js` → **12/12** ✓
  - `npm run test:e2e` (Chromium + WebKit) → **50/50 activas** (5 skipped de MediaRecorder en WebKit Linux / variantes cubiertas) ✓
  - Prueba en vivo [`experiments/verificar_salto_frontier.mjs`](../experiments/verificar_salto_frontier.mjs) ✓ (SigLIP 2 Q4 descargado desde Cloudflare Edge + vídeo real de tráfico urbano analizado con `mistral-large-4-0` + salto a cita `0,17 s` + grafo de 25 nodos).

---

## 3. Qué NO está medido ni cerrado todavía (importante no darlo por hecho)

1. **Validación física en hardware real de Apple (iPad A16 11" horizontal e iPhone 13):** la latencia real, consumo de RAM WASM (especialmente **SigLIP 2 Q4** de 63 MB en Safari iOS), estabilidad de cámara prolongada y contraste de **Medir (Laboratorio)** contra cronómetro/regla reales solo se conocen probando en el iPad e iPhone físicos del propietario (checklist en [`docs/validacion.md`](validacion.md)).
2. **Evaluación sellada independiente `S1–S3` de los últimos candidatos de Fase 2 (`t4-cabeza-v3` y `SigLIP 2 Q4`):** se midieron en escenas reales reservadas de Wikimedia/Open Images (`comparativa_candidatos_t5.json`), manteniendo intactos los conjuntos sellados de `fabrica/evaluacion/sellado/`.
3. **Fábrica local de datos (`local/`):** el directorio `local/` (ignorado por git) contiene las fotos/vídeos públicos descargados y pesos intermedios en esta máquina, pero no forma parte del repositorio Git; al trabajar desde un clon limpio, habrá que re-descargar con las recetas de `fabrica/` si se vuelve a entrenar o evaluar.

---

## 4. Nota histórica (diciembre 2026)

El historial detallado de las iteraciones iniciales (AXIOM 1.0, 2.0 y las entregas F0/F1 de los tres carriles) queda preservado en [`docs/axiom3/hoja-de-ruta.md`](axiom3/hoja-de-ruta.md), [`coordinacion/hitos.json`](../coordinacion/hitos.json) y [`coordinacion/estado/claude.md`](../coordinacion/estado/claude.md).
