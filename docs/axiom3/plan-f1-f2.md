# AXIOM 3.0 · Plan de transición a F1 y F2

Propuesta del integrador para que el propietario decida. **Nada de lo que aquí se describe está autorizado.**
`coordinacion/presupuesto.json` sigue en F0. Ningún agente empieza F1 ni F2 hasta que el propietario lo autorice
de forma expresa y el integrador lo registre con la referencia de esa autorización, cosa que el validador exige.

Las cifras de este documento son de tres tipos:

- **Medido:** cifras obtenidas en este proyecto.
- **Estimado:** cálculo aproximado, que se mide en el piloto antes de comprometerse.
- **Pendiente:** dato que todavía nadie tiene.

## 0. Punto de partida (estado a 2026-12-03, auditoría final de F0)

| Pieza | Estado |
| --- | --- |
| Contratos, carriles, validador y CI | Listos |
| Evaluador S1 (CORe50), criterios G1–G10, decisiones, auditoría de entregas | Listos y probados |
| **S2 sellado** (Open Images V7 test, v1.1: 3538 recortes, 2969 conocidos y 569 desconocidos; 3361 imágenes) | Listo (K2). v1.1 retira 31 desconocidos que eran subclases de clases conocidas (`s2/correccion-v1.1.json`). Las imágenes se descargan para evaluar, no antes |
| S3 (ObjectNet) | Licencia verificada (A1): solo evaluación, nunca ajustar parámetros, umbrales ni calibración. El zip oficial (184 GB) admite rangos HTTP y usa ZipCrypto, así que una submuestra se extrae imagen a imagen sin descargarlo entero (F1-K4) |
| Contrato e integración de la cabeza T1 en la app (sin conectar) | Listos (K4) |
| Exportación de DINOv2 oficial a ONNX (C2) | Hecha por codex. El integrador ha reproducido el humo, pero no la paridad oficial (§5, riesgo R3) |
| Paquete CORe50 para T1 (A0) | Integrado. Datos exactos; vectores con paridad numérica (R8). A0.1 (lote 1) **no se integra**: su tope de 25 MB impide regenerar en frío (§2.4) |
| **C3 · primer T1 real** (codex) | Integrado como experimento (`5a5e228`). **Reproducido de forma exacta** por el integrador: mismos SHA-256 de vectores, cabeza JSON, ONNX, política y resultado. En desarrollo, precisión 40/74 = 54,1 % y 4/16 desconocidos rechazados. No apto para producción (§2.4) |
| Licencias de maestros (A2), filtro de privacidad (A5 con intersección cero), deduplicación (A6), correspondencias (A4 y A4.1) | Integrados. A3/A3.1 (receta de Open Images) **no**: tiene defectos de privacidad y de red (`claude-20261203-a3-2-a0-2.md`) |
| Criterios propios de T1 | Prerregistrados (`t1.py`, `criterios.json` «T1» v2) y **conectados al flujo**: `evaluar.py --cabeza` (protocolos `s2-final` y `t1-core50-a0-desarrollo`) y `decidir.py --tarea t1` |
| Paridad de paquetes | Dos niveles: datos exactos y envolvente (norma y 4 componentes), y **paridad completa** fila a fila (coseno y estabilidad de decisiones), disponible para F1 (`paridad_paquete.py --vectores-referencia`) |

## 1. Requisitos para pedir la autorización de F1

1. **Datos de F0 completos:**
   - A0 entregado e integrado (hecho);
   - C3 medido en desarrollo con CORe50 real y reproducido por el integrador (hecho, 2026-12-03);
   - A1 con al menos COCO, LVIS y ObjectNet resueltos (hecho);
   - A4.1 corregido e integrado (hecho);
   - **A3.2 corregido e integrado (pendiente: único bloqueo de F0)**. A0.2 es recomendable, pero no bloquea: A0
     sigue siendo la referencia válida.
2. **Piezas listas:**
   - A2: fichas de OWLv2 y de SigLIP2-B con la licencia leída en su repositorio oficial;
   - A5: filtro de privacidad con pruebas;
   - A6: deduplicación con pruebas;
   - el rediseño de F1-D4 y la validación de privacidad de §2.3, aceptados por el propietario junto con F1.
3. **Las dos decisiones del propietario de §6**, sobre todo D1 (canal de artefactos).

## 2. F1 · Piloto de la fábrica de datos

**Objetivo.** Demostrar, a pequeña escala y solo con CPU, que la fábrica produce datos etiquetados **sin
trabajo manual**, con licencia comprobada, sin personas, sin fugas hacia lo sellado y con precisión medida.

### 2.1 Trabajos

| Id | Carril | Trabajo | Datos | Cómputo (estimado) |
| --- | --- | --- | --- | --- |
| F1-D1 | antigravity | Recortes de Open Images V7 **train** de las clases de la taxonomía: hasta 300 por clase, con licencia CC BY 2.0 por imagen, filtro de privacidad, exclusión de S2 y de casi duplicados | ≈ 20 000 imágenes en miniatura de unos 300 kpx, ≈ 2–3 GB | Descarga y filtrado, < 1 h de CPU |
| F1-D2 | antigravity | CORe50 ampliado. Para E1 y E2 (§2.4): 8 fotogramas de las instancias 1–4 en las sesiones 8 y 9, sin tocar nunca las selladas. Para el ajuste: hasta 30 fotogramas por objeto en las sesiones 1, 2, 4, 5 y 6. Más fotogramas del mismo objeto **no añaden diversidad independiente**: CORe50 solo tiene 5 objetos por clase | ≈ 0,6 GB | < 0,5 h |
| F1-D3 | antigravity | CLS de producción de F1-D1 y F1-D2 con `vectorizar.py --individual` (lote 1, como el reconocimiento en vivo) | ≈ 40 000 vistas | **≈ 40 min de CPU con un hilo**. Medido en F0 (A0.1, 400 fotogramas): 55,8 ms por imagen en lote 1 y 51,6 ms en lote 16, preprocesado incluido |
| F1-D4 | antigravity | **Estudio de consenso de maestros** (OWLv2 y SigLIP2-B) con muestreo **estratificado por clase** sobre Open Images **validation**, con etiquetas humanas. Objetivo: n = 100 por clase, como mucho una instancia por imagen y clase. Con 500 imágenes al azar no llega ninguna clase a n ≥ 50 (§2.3) | ≈ 1 100–2 000 imágenes, ≈ 0,4 GB | 2–4 h de CPU (OWLv2-B, por medir en las primeras 50 imágenes; si se pasa, se reduce el número de clases y no el n) |
| F1-K1 | claude | Descargar las 3333 imágenes de S2 v1.1 (3538 recortes) **solo en el entorno del evaluador** (`s2_preparar.py`), comprobar la licencia, medir la coincidencia con `OriginalMD5` y la rotación, recortar sin conservar el original, y calcular la referencia de producción con `vectorizar.py --individual --conjunto openimages --id-sin-extension` | 0,5–5,5 GB (§2.5) | 0,3–1 h |
| F1-K2 | claude | Fugas y casi duplicados de F1-D1 frente a S1, S2 y S3 con `huellas.exclusiones`: SHA-256 exacto, dHash con Hamming ≤ 6 y coseno ≥ 0,97. Al carril solo vuelven sus ids a excluir y los recuentos por capa | — | Minutos |
| F1-K3 | claude | Auditoría de cada entrega con `auditar.py` | — | Minutos por entrega |
| F1-K4 | claude | S3: submuestra estratificada de ObjectNet por rangos HTTP (`objectnet_rangos.py`: `listar`, correspondencia congelada por el integrador y `extraer`), solo en el entorno del evaluador; nunca para ajustar nada | ≤ 2 GB (≈ 450 imágenes de 3,9 MB de media) | < 0,5 h |
| F1-K5 | claude | Huellas dHash de 64 bits de S1, S2 y S3, **privadas** en el entorno del evaluador. Solo se publica su compromiso (SHA-256 y número). Rediseñado el 2026-12-04: publicarlas dejaría sondear qué se parece a lo sellado, y los carriles no deben acceder a nada por ejemplo de lo sellado. La capa 2 de A6 funciona así: el carril envía los dHash de sus candidatas y recibe los ids a excluir | — | Minutos |

**Transferencias medidas en F0.** Regenerar A0 en frío (400 fotogramas) recibe unos 32,8 MB: unos 18 MB del
directorio central del zip de CORe50, que es un coste fijo por ejecución, y 14,2 MB de imágenes. En Open Images, el
CSV de imágenes de train **no está ordenado por ImageID** (comprobado sin red en el CSV de test, y declarado por
antigravity para el de train). Leerlo por rangos con parada temprana puede acabar leyendo casi todo: hasta 638 MB.

**Límites solicitados para F1** (ya escritos en `presupuesto.json`, sin autorizar):

- 4 h de CPU por trabajo;
- 20 GB de datos por trabajo;
- sin GPU;
- 0 USD.

Total estimado de F1: unas 5–7 h de CPU repartidas entre carriles. Lo que más pesa es el piloto de maestros. Todo
cabe en las cuotas que ya incluyen los planes de cada agente.

### 2.2 Criterios de aceptación de F1 (para pasar a F2)

| Criterio | Exigencia |
| --- | --- |
| A-F1-1 Licencias | El 100 % de las imágenes usadas tiene licencia CC BY 2.0 por imagen, o la licencia verificada de su conjunto. Maestros con ficha verificada. |
| A-F1-2 Privacidad (G8) | Cero recortes con solape ≥ 0,1 con personas; **cero intersecciones con caras, cabezas o matrículas**; cero clases excluidas. Recuento de descartes por motivo publicado. Además, la auditoría de §2.3: límite superior de Wilson del residuo ≤ 0,01. |
| A-F1-3 Sin fugas | Cero imágenes de S1 o S2 en los manifiestos, y cero casi duplicados con coseno ≥ 0,97, comprobado por el integrador. |
| A-F1-4 Volumen y diversidad | Al menos 50 clases de la taxonomía con ≥ 200 recortes de entrenamiento y ≥ 30 de desarrollo, contados como **instancias físicas independientes**: en Open Images, una imagen distinta; en CORe50, un objeto distinto. Los fotogramas del mismo objeto no suman. El número real de clases que llegan solo se sabe al contar las cajas de train (pendiente: se mide en F1-D1 antes de descargar imágenes). **2026-12-04: no cumplido (36/50); el umbral no cambia y el primer T1 se limita a esas 36 clases por decisión del propietario (§6.2).** |
| A-F1-5 Etiquetado automático | Por clase: precisión del consenso de maestros con límite inferior de Wilson ≥ 0,90 frente a las etiquetas humanas de validation, con n ≥ 100 etiquetas aceptadas (una por imagen y clase). Con n = 100 se toleran 4 errores; con n = 50, ninguno. Las clases que no llegan **no reciben etiquetas automáticas** (§6 de la especificación). Se publica cuántas clases pasan. |
| A-F1-6 Reproducibilidad | Cada receta pasa `auditar.py` en un entorno limpio, con métricas dentro de ±0,005. Los paquetes de vectores pasan la paridad completa (coseno por fila: mínimo ≥ 0,95 y mediana ≥ 0,985) frente a la regeneración del integrador. Los umbrales se fijaron antes de usarlos. Cada receta se ejecuta al menos una vez **en frío**, sin caché local, dentro de sus topes. **2026-12-04: por decisión del propietario (§6.2), la paridad por fila se sustituye por regeneración reproducible y estabilidad funcional entre entornos (≤ 10 % de decisiones cambiadas, ≤ 1 punto de aciertos; tolerancia experimental, no apta por sí sola para producción).** |
| A-F1-8 Separación | Particiones por imagen, registradas antes de usarlas (§2.4): entrenamiento en train, y en validation calibración, desarrollo y piloto de maestros disjuntos. Cero solapes de ImageID entre ellas. |
| A-F1-7 Coste | 0 USD. Ningún trabajo supera los límites de la fase. |

**Si F1 falla A-F1-5 en casi todas las clases, F2 sigue siendo posible**: T1 y T2 pueden entrenarse solo con
las etiquetas humanas de Open Images y con la estructura de vídeo de CORe50. El etiquetado automático se
reserva entonces para F2b.

### 2.3 Suficiencia estadística y validación de privacidad (auditoría del 2026-12-03)

**Piloto de maestros.** Wilson LI ≥ 0,90 exige:

| n | Aciertos necesarios | Errores tolerados |
| ---: | ---: | ---: |
| 50 | 50 (100 %) | 0 |
| 100 | 96 | 4 |
| 150 | 143 | 7 |
| 200 | 189 | 11 |

Con los recortes que pasan los filtros de S2 en Open Images validation:

- **500 imágenes al azar no dan n ≥ 50 en ninguna clase** (20 simulaciones, todas con 0 clases).
- Toda la partición validation solo permite 36 clases con n ≥ 50, 21 con n ≥ 100 y 12 con n ≥ 150.
- Un muestreo dirigido por clase llega a n ≥ 100 en esas 21 clases con unas 1 100 imágenes.

Por eso F1-D4 pasa a ser estratificado, con n = 100 y una instancia por imagen y clase: varias instancias de la
misma imagen no son independientes y Wilson las daría por tales. Para más clases hará falta añadir imágenes de
train con cajas humanas, reservadas fuera del entrenamiento y con sus ids registrados. Es una decisión de F1 que se
documentará antes de ver resultados.

**Privacidad: límites del filtro basado en anotaciones (A5)**

1. Open Images solo dibuja cajas de las etiquetas verificadas en cada imagen. Una persona sin etiqueta verificada no
   tiene caja, y el filtro no la ve.
2. El umbral de 0,1 del área del recorte deja pasar una cara pequeña. En el manifiesto de humo de A3, 5 de los 195
   recortes aceptados tienen solape con personas entre 0 y 0,1 (máximo 0,097).
3. La receta guarda la imagen completa, con las personas que contenga, aunque luego use solo el recorte.
4. Las anotaciones no cubren texto personal legible (documentos, pantallas, tarjetas).

**Validación de F1** (sin reconocimiento facial ni identificación biométrica):

- Caras, cabezas y matrículas: se descarta todo recorte con **cualquier intersección**.
- Se guardan solo los recortes de las imágenes que tengan cajas sensibles, no la imagen completa.
- Segunda opinión con OWLv2, ya registrado en A2: detecta «person», «human hand» y «license plate», sin
  identificar a nadie. Los recortes marcados se descartan, y se mide su recuperación sobre las cajas de persona de
  validation.
- Auditoría visual de una muestra aleatoria estratificada de los recortes aceptados, hecha por el integrador. Para
  que el límite superior de Wilson del residuo (persona, cara, matrícula o texto personal) sea ≤ 0,01 hacen falta
  381 recortes sin hallazgos, 563 con uno o 726 con dos. Con ≤ 0,02, hacen falta 189 recortes sin hallazgos.

### 2.4 Qué enseña F0 (medido) y qué cambia en F1

**C3, reproducido.** Lo hizo el integrador en su propio entorno (Xeon con AVX-512 VNNI, ORT 1.24.4, Python 3.12),
regenerando A0 desde los fotogramas verificados:

- El paquete de vectores en lote 16 salió **idéntico byte a byte** al de codex (`8a762983…`). Antigravity, en
  una CPU AVX2 sin VNNI, obtuvo vectores distintos (|Δ componente| hasta 0,77). La variación depende del camino de
  instrucciones int8, no del azar.
- Con el mismo paquete, el entrenamiento da los mismos SHA-256 de cabeza JSON (`8604a891…`), ONNX (`fb5f00d9…`),
  política (`e0583946…`) y el mismo `resultado.json` salvo la versión de Python. Lo mismo ocurre con NumPy 2.5.5,
  ORT 1.32 y Python 3.13: **el entrenamiento es determinista; la variación está en el extractor**.
- La prueba de lote 1 también se reproduce exactamente: 9/80 decisiones cambian en desarrollo y la precisión pasa
  de 54,05 % a 59,46 %.

**Métricas de desarrollo de C3**, con las definiciones prerregistradas del evaluador:

| Métrica | Valor | IC 95 % agrupado por instancia (10 instancias) |
| --- | --- | --- |
| Tasa de emisión (sugerencias / recortes) | 74/80 = 92,5 % | — |
| Cobertura correcta (mostradas y correctas / conocidas) | 40/64 = 62,5 % | 46,9–78,1 % |
| Precisión de lo mostrado | 40/74 = 54,1 % | 33,8–72,2 % (Wilson, que trata los fotogramas como independientes: 42,8–64,9 %) |
| Rechazo de desconocidos | 4/16 = 25 % | — |
| AUROC conocido/desconocido | 0,885 | — |
| ECE top-1 | 0,267 | — |
| Vocabulario | 8/121 clases = 6,6 % | — |

Codex llama «cobertura» a la tasa de emisión. En la calibración, incluso dentro de la muestra, la precisión fue 59/62 y
su límite de Wilson 0,867: **con 62 aceptadas ni siquiera se puede certificar 0,90**. El conjunto de calibración era
demasiado pequeño para el objetivo.

**Interpretación (sin atribuirlo todo a la cantidad de datos).** Los factores, por la fuerza de la evidencia:

1. **Una sola instancia física en calibración y otra en desarrollo.** El umbral se fija con un único objeto por
   clase y se transfiere a otro. Con 8 fotogramas casi idénticos por objeto, la incertidumbre real es la de
   10 instancias, no la de 80 observaciones. Es el factor mejor documentado.
2. **El umbral no se transfiere, aunque la ordenación sí.** El AUROC de 0,885 indica que la puntuación aún separa
   conocidos de desconocidos. Lo que falla es el punto de corte: en desarrollo, 12 de 16 desconocidos lo superan.
3. **Calibración mal especificada.** El ECE es 0,17 en la propia calibración. Una sigmoide sobre el top-1 con
   80 ejemplos de una sola instancia no está calibrada ni dentro de la muestra.
4. **Cambio conjunto de sesión e instancia.** Desarrollo cambia a la vez el objeto (instancia 5) y la sesión (s9,
   otro fondo y otra iluminación). C3 no separa ambos efectos.
5. **Prototipos con 3 instancias de ajuste por clase.** La media de 3 objetos es una estimación pobre de la clase:
   peor clase móvil, con 2/8 aciertos.
6. **Sensibilidad q8 al lote y a la CPU.** Es real pero secundaria: cambia 9/80 decisiones y 5 puntos de precisión,
   no explica una caída de 41 puntos.
7. **Insuficiencia de la representación.** No está demostrada. El experimento E6 la acota.

**Experimentos controlados antes de cualquier arquitectura costosa.** Todos en CPU y en segundos o minutos:

| Id | Pregunta | Diseño |
| --- | --- | --- |
| E1 | ¿Sesión o instancia? | Fotogramas de las sesiones 8 y 9 de las instancias de ajuste 1–3: solo cambia la sesión. Frente a la instancia 5 en s9: cambian ambas. Son sesiones no selladas, con datos nuevos de F1-D2 |
| E2 | Transferencia del umbral | Calibración dejando fuera una instancia (validación cruzada por instancia sobre 1–4), frente a la de una sola instancia |
| E3 | Líneas base simples | 1-NN, k-NN, prototipos y regresión logística sobre los mismos vectores, con la misma regla de umbral. Sin redes nuevas |
| E4 | Calibración | Temperatura o isotónica ajustadas por grupos frente a la sigmoide actual; ECE por grupos |
| E5 | Sensibilidad q8 | Siempre se evalúa en lote 1 (`--individual`) y se informa de la estabilidad de decisiones con la paridad completa |
| E6 | Techo de la representación | Sonda lineal con validación dejando fuera una instancia (5 por clase), como diagnóstico. **No sirve para seleccionar** |

**Regla: el desarrollo CORe50 s9 ya está observado.** Sirve para diagnósticos (E1–E6), no para elegir modelo ni
umbral. La estimación que decide sale de datos frescos: el desarrollo de Open Images validation (abajo) y, una sola
vez, S2.

**Separación de datos en F1** (registrada antes de usarla). Open Images validation tiene 41 620 imágenes. Se reparte
por `sha256(ImageID)` en tres partes disjuntas:

- 0–49: calibración de T1;
- 50–74: desarrollo de T1;
- 75–99: piloto de maestros.

**Corrección del 2026-12-04, antes de tener ningún dato de F1:** la clave de reparto pasa a ser
`sha256(AuthorProfileURL)`, o `sha256(ImageID)` si la imagen no tiene autor. Un mismo fotógrafo suele retratar los
mismos objetos y escenarios: separar por imagen dejaría sus fotos a ambos lados del corte (§2.5, diversidad).

El entrenamiento sale de train. S2 es la partición test, sellada. CORe50: ajuste con s1, s2, s4, s5 y s6;
calibración con s8; desarrollo con s9; las sesiones selladas 3, 7, 10 y 11 nunca se usan. Calibrar con varias
instancias por clase es obligatorio: el criterio exige ≥ 100 aceptadas para que Wilson pueda pasar de 0,90.

**R8 · lotes en la app (sin tocar producción).** Hoy el reconocimiento en vivo usa lote 1, la enseñanza lote 2
(original y espejo) y la reindexación lote 8. Propuesta para F2:

1. Medir en el iPhone (S4) cuánto cambia el CLS entre lotes con ORT Web WASM, que no tiene camino VNNI.
2. Si importa, que todo vector que entre en la memoria o se compare con ella se calcule en lote 1. Esto duplica
   las llamadas al enseñar: hay que medir su coste.
3. A medio plazo, una cuantización **estática** (escalas calibradas, QDQ), que no depende del lote. Es un espacio
   nuevo y obliga a migrar la memoria: candidato de T2, no de F1.

**T3.** T1 clasifica recortes que da el usuario o la escena. La detección (T3) sigue siendo un objetivo
estratégico. Depende de GPU gratuita autorizada y de licencias de esqueleto verificadas (§3.3).

### 2.5 Preparación de F1 en profundidad (2026-12-04)

Medido sin red con los metadatos oficiales de Open Images test y en la CPU del integrador. Ninguna cifra de aquí es
del iPhone.

**1. Coste real del procesado de imágenes**

| Imagen JPEG | Decodificar y guardar 2 recortes PNG |
| --- | ---: |
| 1024 × 768, 0,35 MB | 54 ms de CPU |
| 1600 × 1200, 0,86 MB | 128 ms |
| 4000 × 3008, 6,1 MB | 838 ms (más unos 100 ms del dHash sobre la imagen entera) |

- **Tamaño de S2.** El `OriginalSize` de las 3333 imágenes de S2 da una mediana de 0,79 MB, un p90 de 4,3 MB, un
  máximo de 15,6 MB y un total de **5,53 GB**.
  - `OriginalSize` es el archivo de Flickr. La copia del bucket puede ser menor, y el plan anterior suponía
    ≈ 150 KB por imagen. **No está verificado.**
  - Se planifica con el peor caso: 5,5 GB y unos 40 min de CPU para K1. Cabe en un trabajo de 4 h y 20 GB.
- **Riesgo para F1-D1.** Con unas 20 000 imágenes de train y el tamaño medio de los originales (1,66 MB):
  - descarga de unos 33 GB y de 0,7 a 4,7 h de decodificación;
  - eso **supera el límite de un trabajo**;
  - por tanto, F1-D1 se ejecuta en lotes por clases, cada uno con su tope de 20 GB y 4 h aplicado en el código.
  - Antes, una medición con 200 imágenes fija el tamaño real de la copia del bucket.
- **MD5.** `OriginalMD5` y `OriginalSize` describen el archivo de Flickr. Regla fijada antes de ver datos: el MD5
  solo se exige cuando el tamaño descargado es igual a `OriginalSize`; en otro caso se registra como «no
  aplicable». Esta regla sustituye al «descartar si no coincide» pedido en A3.2, que con copias reescaladas
  descartaría todo.

**2. Coste de la segunda opinión de privacidad (D-V)**

- **OWLv2-B/16 a 960².** Son 3600 parches en 12 capas, del orden de 1 TFLOP por imagen. A 100–200 GFLOP/s efectivos
  en CPU salen 5–11 s por imagen (estimación, se mide en las primeras 50). Para 20 000 imágenes serían 28–61 h:
  **no cabe** en F1.
- **Propuesta dentro de la condición 10** (filtrado no biométrico y su validación):
  - **Cobertura total con el detector de producción**, EfficientDet-Lite0 (Apache-2.0, ficha verificada). Clase
    «person» con umbral bajo; un recorte con cualquier intersección se descarta. Cuesta del orden de decenas de ms
    por imagen. Sus pesos ya están en el repositorio (`public/models/detector.tflite`), así que no necesita ningún host
    nuevo. Solo detecta personas: no manos sueltas ni matrículas. Hay que comprobar que su `sha256` coincide con
    la ficha y que el intérprete TFLite cabe en el entorno de antigravity.
  - **OWLv2 sobre una muestra aleatoria** de los recortes aceptados, del tamaño de la auditoría de §2.3 (≥ 381),
    con «person», «human hand» y «license plate». Mide el residuo que dejan las anotaciones y EfficientDet.
  - **Auditoría visual del integrador** sobre la misma muestra.
- **Pendiente de medir:** si EfficientDet-Lite0 cabe en el tiempo de F1-D1. Si no cabe, se mantiene la muestra con
  OWLv2 y la auditoría, y se declara la cobertura real.

**3. Límites de la auditoría hecha por un modelo**

La auditoría visual la hace Claude, que también diseñó el filtro. Eso **no equivale a una revisión humana
independiente**:

- no es independiente del diseño;
- no hay medida de acuerdo entre revisores;
- puede pasar por alto caras pequeñas, reflejos, texto diminuto o fondos con poca luz;
- y sus errores pueden ser sistemáticos, no aleatorios.

Medidas:

- **Ante la duda, se descarta.** Un hallazgo dudoso cuenta como hallazgo en Wilson.
- **El informe la llama «auditoría por modelo»**, nunca «revisión humana».
- **Control humano opcional.** Las hojas de miniaturas quedan en el entorno del evaluador para que el propietario
  revise una submuestra si quiere. Nada se publica.

**4. Disponibilidad por clase**

- Validation da 36 clases con n ≥ 50 y 21 con n ≥ 100 (§2.3).
- Train tiene unas 42 veces más imágenes con cajas (1,74 M frente a 41,6 k), así que la mayoría de las clases con
  cajas en validation tendrán cientos de candidatas en train **antes** de los filtros.
- La cifra que cuenta se mide en F1-D1, antes de descargar imágenes, contando cajas que pasen privacidad, licencia
  y exclusión de S2. A-F1-4 se evalúa con esa medida.

**5. Diversidad de instancias**

Una imagen distinta de Open Images no garantiza un objeto físico distinto. Controles:

| Control | Regla | Dónde |
| --- | --- | --- |
| Autor | Como mucho 3 imágenes por `AuthorProfileURL` y clase en el entrenamiento; se publica el número efectivo de autores por clase | F1-D1 |
| Casi duplicados internos | dHash con Hamming ≤ 6 o coseno ≥ 0,97 dentro de la clase: se conserva uno | F1-D1 y F1-D3 |
| Secuencias | Mismo autor, misma clase y huellas cercanas cuentan como una sola instancia para A-F1-4 | F1-D1 |
| Particiones | Por autor (corrección de §2.4) | F1-D1 y D4 |
| S2 | 2694 autores para 3333 imágenes, con un máximo de 8 por autor. El IC agrupado de T1 v2 usa la imagen; el diagnóstico añade la sensibilidad por autor sin cambiar el criterio | K1 |

Algunas clases de S2 tienen un solo autor: el diagnóstico las marca como no evaluables por separado.

**6. Fugas y separación con lo sellado**

- **Huellas.** Las de S1, S2 y S3 son privadas del evaluador (K5 rediseñado); solo se publica su compromiso.
- **Respuesta a los carriles.** Envían SHA-256, dHash y, si los tienen, vectores, y reciben solo sus ids a excluir.
- **Diagnóstico.** Los diagnósticos de lo sellado llevan `publicable: false` y no salen de `local/`.
- **Rotación en S2.** 514 de 3538 recortes vienen de imágenes con `Rotation` vacía (451 imágenes) o distinta de 0
  (34). Regla fijada antes de evaluar ningún candidato:
  - en K1, el integrador comprueba visualmente si la caja enmarca el objeto en esas imágenes;
  - los recortes que fallen salen de S2 en una v1.2 con su motivo;
  - todo se decide sin mirar ninguna predicción.

**7. Licencias, reproducibilidad y transporte**

- **Licencias.** Cada imagen lleva en el manifiesto su URL de licencia, autor, página de origen y SHA-256. La
  atribución se regenera por receta.
- **Reproducibilidad.**
  - Recetas con dependencias fijadas, SHA-256 de cada CSV de metadatos, semillas publicadas y una ejecución en
    frío obligatoria (lección de A0.1).
  - Los paquetes de vectores se aceptan por paridad completa, no por igualdad de bytes: la cuantización dinámica
    depende de la CPU (§2.4).
- **Transporte.** D1 no permite publicar nada derivado de Open Images. Para F2, codex necesitará los vectores de
  F1-D3. Hay dos vías, a decidir en la propuesta de F2:
  - que codex los regenere por receta con un host de Open Images autorizado: cuesta otra vez la descarga;
  - o que autorices publicar vectores derivados de imágenes CC BY 2.0 con su atribución por imagen.

  Hasta entonces, nada de Open Images sale del entorno de antigravity ni del evaluador.

**8. Compatibilidad con codex**

F1-D3 entrega el mismo formato que el paquete A0, que codex ya consume:

- `vectores.npy`, `entrega.json`, el manifiesto con `resumen_vector` y el espacio `dinov2s-q8-cls-v1` en lote 1;
- además, por fila, `grupo` (autor o instancia física), `particion` y `fuente`, para que codex pueda agrupar sus
  particiones y sus IC sin ver nada sellado.

**9. E1–E6 entre F1 y F2**

| | Qué | Fase | Motivo |
| --- | --- | --- | --- |
| E1 | Sesión frente a instancia | F1 | Solo mide, con los datos nuevos de F1-D2 |
| E5 | Evaluación en lote 1 | F1 | Solo mide, con F1-D3 |
| E2 | Calibración con varias instancias | F2 | Ajusta una calibración |
| E3 | Líneas base 1-NN, k-NN y logística | F2 | Entrena |
| E4 | Calibración por grupos | F2 | Ajusta |
| E6 | Techo de la representación | F2 | Entrena sondas |

Ninguno usa el desarrollo CORe50 s9 ya observado como prueba independiente.

### 2.6 Particiones v2 por autor (prerregistradas el 2026-12-04)

**Motivo.** Antigravity midió, solo con los metadatos de validation (sin imágenes ni modelos), que tras los filtros
quedan 3 014 imágenes aptas. Al 25 %, solo 6 clases llegan a 30 en desarrollo y 1 a 100 en el piloto. Con la v1.1,
A-F1-4 y A-F1-5 eran inalcanzables por construcción.

**Diseño.** Contrato en `coordinacion/contratos/particiones-f1.json`; implementación común en
`fabrica/comun/particiones_f1.py`, cuyo SHA-256 está fijado y comprobado por una prueba.

- Train y validation se reparten por **autor** en cubetas globales:
  - 0–699: entrenamiento, solo train;
  - 700–799: calibración;
  - 800–899: desarrollo;
  - 900–999: piloto de maestros.
- Validation nunca entrena.
- Test (S2) nunca se usa, y los autores de S2 quedan excluidos de todo F1.
- En evaluación solo cuentan cajas humanas `xclick` y una instancia por autor y clase. Así las unidades son
  independientes y Wilson es válido.
- CORe50 conserva su reparto por sesiones.

**Lo que no cambia.** S2, A-F1-4, A-F1-5 y el resto de criterios de §2.2. Si con los metadatos de train no se alcanzan
50 clases, se informa y no se bajan los umbrales.

**Decisiones operativas** de contrato, transporte, privacidad, maestros y auditoría:
`coordinacion/solicitudes/claude-20261204-f1-decisiones-antigravity.md`.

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
    precisión de lo que se muestra debe tener un límite inferior ≥ 0,90. Desde T1 v2 (2026-12-03, antes de
    evaluar nada en S2) es el menor entre el de Wilson y el del bootstrap por imagen.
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
| R8 · Los vectores q8 no son reproducibles bit a bit | La cuantización dinámica hace que el CLS dependa del camino int8 de la CPU (VNNI o no), de ORT y del lote (coseno 0,97–0,99). Entre dos CPU con VNNI fue idéntico byte a byte. Paridad en dos niveles (`paridad_paquete.py`), con la completa en F1. El evaluador vectoriza en lote 1. Estrategia para la app en §2.4. |
| R9 · El filtro de privacidad depende de las anotaciones | Ver §2.3: intersección cero con caras y matrículas, segunda opinión con OWLv2, auditoría con Wilson y almacenamiento solo de recortes. |
| R11 · El desarrollo CORe50 s9 ya se ha observado | Solo diagnósticos. La selección y la estimación final usan el desarrollo de Open Images validation y una consulta de S2. |
| R12 · Recetas que pasan con caché y fallan en frío | A0.1 abortó a los 25 MB tras 205 de 400 fotogramas en frío. Todas sus pruebas pasaban porque ninguna simulaba el directorio central real. A-F1-6 exige una ejecución en frío. |
| R10 · Semántica de S2 | v1.0 contaba 31 subclases de clases conocidas como desconocidas. v1.1 las retira sin reetiquetar. Toda revisión futura se versiona, se justifica sin resultados de modelos y se hace antes de evaluar candidatos. |

## 6. Decisiones del propietario

Son propuestas. Ninguna se considera tomada hasta que la escribas. Se pueden tomar juntas en un solo mensaje cuando
el integrador confirme que A3.2 está integrado (§1).

### D1 · Canal de artefactos entre nubes

- **Qué se autoriza:** que el integrador, y solo él tras auditar, publique en **GitHub Releases** de este repositorio,
  marcadas como preliminares, únicamente archivos públicos, auditados y redistribuibles: cabezas T1 (JSON y ONNX),
  paquetes de vectores derivados de CORe50 (CC BY 4.0, con atribución) e informes. Cada archivo se registra con su
  SHA-256 en `coordinacion/registro`.
- **Qué nunca se publica:** imágenes; datos privados; S1, S2 o S3, ni nada derivado de lo sellado; ObjectNet; datos
  de Open Images (se regeneran por receta, porque su atribución es por imagen); pesos de terceros con licencia que
  no permita redistribuir.
- **Recursos:** unos MB por entrega (cabeza < 100 KB; vectores de 40 000 × 384 en float32 ≈ 61 MB). Sin coste
  previsto.
- **El repositorio es público** (comprobado el 2026-12-04). Cada archivo de una release es descargable por
  cualquiera sin autenticarse, y una vez publicado puede quedar copiado aunque luego se borre. Por eso la lista de
  lo que nunca se publica es estricta, y cada archivo lleva su licencia y su atribución (CORe50, CC BY 4.0;
  DINOv2, Apache-2.0). Todo lo que hay en git (código, planes, estados y solicitudes) también es público.
- **Resultado esperado:** la paridad completa y la reproducción de artefactos entre nubes, sin reentrenar.
- **Parada:** cualquier archivo con imágenes, datos sellados o licencia dudosa se retira y se audita la cadena.

### D2 · Hosts de red para F1

| Entorno | Hosts | Para qué |
| --- | --- | --- |
| antigravity | `bias.csr.unibo.it`, `storage.googleapis.com` (metadatos de Open Images), `open-images-dataset.s3.amazonaws.com` (imágenes de train y validation), `huggingface.co` y su CDN de LFS (pesos de OWLv2 y SigLIP2) | F1-D1, D2 y D4 |
| claude (evaluador) | los anteriores, más `objectnet.dev` | F1-K1 (S2), K4 (S3) y la verificación de recetas |
| codex | sin cambios en F1 | — |

- **Recursos:** ≤ 20 GB por trabajo; el total previsto en F1 es de unos 5 GB.
- **Parada:** cualquier petición a un host fuera de la lista, o una redirección a otro host, aborta el trabajo
  (A3.2 lo exige en el código).
- Florence-2 queda fuera de F1: necesita `trust_remote_code`.

### D-P · Rediseño del piloto de maestros (F1-D4)

- **Qué se autoriza:** OWLv2 y SigLIP2-B, en CPU, sobre la parte «piloto» de Open Images validation (§2.4), con
  muestreo estratificado por clase de n = 100 y una instancia por imagen y clase.
- **Recursos:** unas 1 100–2 000 imágenes (≈ 0,4 GB) y 2–4 h de CPU (estimado; se mide en las primeras 50 imágenes).
- **Resultado esperado:** cuántas clases alcanzan un límite inferior de Wilson ≥ 0,90. Con la estadística medida en
  F0, como mucho unas 21 clases llegan a n = 100 solo con validation.
- **Parada:** si el ritmo medido extrapola más de 4 h, se reducen clases, nunca el n. Ninguna etiqueta automática
  entra en el entrenamiento sin pasar A-F1-5.

### D-V · Validación adicional de privacidad

- **Qué se autoriza:**
  - la segunda opinión con OWLv2 («person», «human hand», «license plate»): solo detección para descartar, sin
    reconocimiento facial, sin identificar a nadie y sin vectores de cara;
  - la auditoría visual del integrador sobre una muestra aleatoria estratificada de los recortes aceptados.
- **Recursos:** la segunda opinión va incluida en el tiempo de F1-D1; la auditoría, minutos.
- **Resultado esperado:** límite superior de Wilson del residuo ≤ 0,01. Hacen falta 381 recortes sin hallazgos,
  563 con uno o 726 con dos.
- **Parada:** un hallazgo de cara o matrícula legible detiene F1-D1 hasta corregirlo y repetir la auditoría con una
  muestra nueva.
- **A considerar:** la auditoría la hace un modelo (Claude). Si quieres un control humano, basta con revisar tú una
  submuestra de las mismas hojas de miniaturas.

### D3 · GPU en F2

No por ahora: T1 y T2 caben en CPU. Se replantea para T3.

### D4 · Autorizar F1

- **Qué se autoriza:** los trabajos F1-D1 a D4 y F1-K1 a K5 de §2.1, con los límites de `presupuesto.json` para F1:
  4 h de CPU y 20 GB por trabajo, sin GPU y 0 USD. Además, D2, D-P y D-V.
- **Qué no se autoriza:** entrenar candidatos (F2), consultar S2 para nada que no sea F1-K1 y F1-K2, ni tocar `main`,
  producción, Supabase o Cloudflare.
- **Cambio que implica:** F1-K1 adelanta a F1 la descarga de las imágenes de S2, solo en el entorno del evaluador,
  para la deduplicación y la referencia. El protocolo decía F3, y se actualizará al registrar la autorización.
- **Recursos totales estimados:** unas 5–7 h de CPU y unos 5 GB.
- **Resultado esperado:** informe A-F1-1 a A-F1-8.
- **Parada:** «Para F1», un incumplimiento de A-F1-2 o A-F1-7, o un host no autorizado.
- **Frase sugerida:** «Autorizo F1 con el plan del 2026-12-03, D1, D2, D-P y D-V».

### 6.1 Registro de la autorización condicionada de F1 (2026-12-04)

El propietario autorizó F1 **de forma condicionada**: plan del 2026-12-03, con D1, D2, D-P y D-V. Las 13 condiciones
están registradas literalmente en `coordinacion/presupuesto.json` (`fases.F1.autorizacion_condicionada`).

**Estado: activada el 2026-12-04.**

- Condiciones 1 y 2: A3.2 se auditó e integró (merge `0b76cb5`) y F0-cierre está integrado. La auditoría está en
  `coordinacion/solicitudes/claude-20261204-a3-2-a0-2-integrados.md`.
- Condición 3: la verificación de compatibilidad de abajo, sin cambios desde su registro.
- Condiciones 4–13: siguen en vigor en `presupuesto.json` y en el código (`red_segura.py`, la receta A3.2 y el
  validador).

**Verificación de compatibilidad con las reglas vigentes (condición 3).** La autorización es compatible:

- Gasto y cómputo: 0 USD, sin GPU, y 4 h de CPU y 20 GB por trabajo. Coinciden con `presupuesto.json` para F1.
- Producción: no toca `main`, producción, Supabase ni Cloudflare.
- Fases: no autoriza F2–F4.
- Mistral: no lo usa.
- Privacidad: D-V excluye lo biométrico, igual que A5.
- S2: el adelanto de su preparación a F1 queda en el evaluador.

Se aplican cuatro precisiones conservadoras:

- **D2, CDN de Hugging Face.** El plan dice «huggingface.co y su CDN de LFS», sin nombrar el host. Por la
  condición 8, ese CDN no se usa hasta que el propietario nombre su host exacto. Si los pesos de OWLv2 o SigLIP2 lo
  necesitan, F1-D4 se para en ese punto y se pregunta; no se buscan rutas alternativas.
- **Licencias de los maestros.** Antes de descargar un modelo, el integrador vuelve a comprobar su licencia en la
  ficha primaria y en `coordinacion/registro/maestros`.
- **ObjectNet (F1-K4).** Su licencia prohíbe redistribuir y entrenar. Solo se usa en el evaluador, y nada se
  publica en D1.
- **Auditoría de privacidad (D-V).** La hace un modelo y no equivale a una revisión humana independiente
  (§2.3, limitaciones). Cualquier caso dudoso se descarta.

**Activación.** Solo cuando `hitos.json` marque A3.2 y F0-cierre como `integrada`. Entonces el integrador:

1. pone `autorizada = true`, la referencia de esta autorización y `fase_actual = F1`;
2. lo deja escrito en `coordinacion/estado/claude.md`;
3. empieza por F1-K1, K3 y K4, que no dependen de otros carriles.

`validar.mjs` rechaza en CI cualquier activación anterior.

### 6.2 Decisiones del propietario sobre A-F1-4 y A-F1-6 (2026-12-04)

Las opciones se presentaron en `coordinacion/solicitudes/claude-20261204-f1-aceptacion-y-propuesta-f2.md`.

**Decisión 1. A-F1-4: opción 1.**

- El criterio original no cambia, pero se registra como **no cumplido**: hacían falta 50 clases con ≥ 200 de
  entrenamiento y ≥ 30 de desarrollo, y hay **36**. El dato procede de dos recuentos independientes idénticos:
  `fabrica/evaluacion/disponibilidad-v2.json` y antigravity `4b43237`.
- Los umbrales no se modifican de forma retrospectiva.
- El primer T1 experimental se limita a las 36 clases que cumplen.
- La reducción vale **solo para esa primera generación de T1**. No es un límite permanente de AXIOM ni una renuncia
  a ampliar el conocimiento visual con Open Images, LVIS, COCO u otras fuentes autorizadas.

**Decisión 2. A-F1-6: opción 2.**

La paridad por fila entre archivos de vectores no transportables se sustituye por un protocolo de regeneración
reproducible y estabilidad funcional.

Se mantienen como requisitos:

1. exactitud de los datos;
2. integridad criptográfica de manifiestos y artefactos;
3. determinismo dentro de cada entorno;
4. preprocesado y extractor idénticos;
5. inferencia individual en lote 1;
6. comparación funcional independiente entre entornos;
7. medición de la estabilidad sobre datos nuevos.

La tolerancia experimental se acepta **provisionalmente** y se fija antes de usarla. Con la misma cabeza y el mismo
paquete, entre dos regeneraciones en entornos distintos:

- cambia como máximo el **10 %** de las decisiones;
- los aciertos difieren como máximo en **1 punto porcentual**.

**No es una aprobación automática para producción.**

**Justificación.**

- `dinov2s-q8` produce vectores distintos según la ruta de la CPU (AVX2 frente a VNNI). Entre el carril y el
  evaluador, solo 39 de 1440 vectores coinciden al redondeo.
- La paridad por fila exige tener los dos archivos. Publicar vectores derivados de imágenes CC BY tiene una
  redistribuibilidad dudosa, así que **no se publican**.

**Limitaciones científicas.**

- La estabilidad funcional depende de la cabeza y de las clases. No acota el error de vectores concretos, y un
  desplazamiento sistemático pequeño podría pasar la tolerancia.
- La medida de referencia está en el entorno del evaluador: en el panel CORe50, con C3, cambian 26 de 1438
  decisiones entre lote 1 y lote 8. No está medida entre dos entornos con CPU distinta hasta que se regenere en un
  segundo entorno.
- El 10 % es una tolerancia experimental, no derivada de un modelo de error. Se revisará con la primera medición real
  entre entornos.
- La comparación sobre datos nuevos excluye los fotogramas ya usados en C3: E5 los marca por separado.

### 6.3 Resolución estructural de A-F1-2 (mandato del 2026-12-04, opciones 1 + 2)

El propietario autorizó en el mandato maestro (§10) las opciones 1 + 2 de
`claude-20261204-k3-paquete-t1-36.md` §8. Se prerregistra aquí, **antes de descargar OWLv2 y antes de ver ningún
resultado**. Nada de esta sección se ajusta después.

**1. Vocabulario.** Zapato y guitarra salen del primer T1. Quedan **29 clases**. Las dos siguen en la taxonomía y
en el manifiesto de la fábrica, y vuelven cuando haya un filtro o una fuente que las cubra. Población resultante
(paquete `b4756bd` sin los 40 ids de K5): **11 525 filas** de **10 493 imágenes**, con 7970 de entrenamiento, 2079 de
calibración y 1476 de desarrollo.

**2. Filtro OWLv2 (antigravity, hito F1-P1).**

- **Modelo.** `google/owlv2-base-patch16-ensemble`, revisión `cfd3195b…`, `model.safetensors` con SHA-256
  `e1e130b9…`. Se descarga solo por `huggingface.co` y `us.gcp.cdn.hf.co`. Se carga con `local_files_only` y torch
  CPU, con versiones fijadas y hashes. Un host distinto detiene la descarga.
- **Consultas fijas:** «a photo of a person», «a human face», «a human head», «a human leg», «a human foot», «a human
  arm», «a human torso». No se añaden ni se quitan después. Las manos no se consultan: A5 no las veta.
- **Paso 0. Coste.** 50 imágenes del paquete, en el orden de `random.Random(20261209)`. Se mide el tiempo de CPU
  por imagen con 960 px de entrada.
  - El filtrado completo debe caber en **un solo trabajo de ≤ 4 h de CPU**, con un 25 % de margen.
  - Si a 960 px no cabe, se baja la entrada a la mayor de {768, 640, 480} que quepa, con la interpolación de
    posiciones de transformers. La resolución queda fijada antes del paso 1.
  - Si ni a 480 px cabe, se para y se informa. **No se trocea para eludir el límite.**
- **Paso 1. Sensibilidad, antes de tocar el paquete.**
  - **Referencia.** 1000 imágenes de Open Images V7 **validation** con al menos una caja oficial humana (Person,
    Man, Woman, Boy, Girl, Human face, Human head, Human body, Human leg, Human foot, Human arm). Se excluyen las
    imágenes del paquete y los autores de S2. Se eligen con `random.Random(20261209)` sobre los ids ordenados.
    Mitad A: las 500 primeras; mitad B: las 500 siguientes.
  - **Unidad.** Caja oficial humana con ambos lados ≥ 16 px en la imagen original.
  - **Cubierta.** Una caja queda cubierta si una detección de cualquier consulta, con una puntuación ≥ t, cubre al
    menos el 50 % de su área.
  - **Umbral t.** Uno solo para todas las consultas. Se elige **en A**: el mayor de {0,05, 0,075, 0,10, 0,15, 0,20,
    0,25, 0,30} con *recall* ≥ 0,97 en caras y cabezas y ≥ 0,95 en el resto. Si ninguno llega, t = 0,05.
  - **Aceptación, solo en B y una vez:**
    - caras y cabezas: *recall* ≥ 0,95 y límite inferior de Wilson al 95 % ≥ 0,92;
    - resto de partes y personas: *recall* ≥ 0,92 y límite inferior ≥ 0,88.
  - Se publican A y B por consulta y por tamaño, más el *recall* de la unión con EfficientDet y con las cajas
    oficiales.
- **Paso 2. Aplicación, solo si pasa el paso 1.** Sobre la imagen original completa de cada fila de la población,
  con t fijado. **Se descarta un recorte** si:
  - una detección de cara o cabeza lo toca, por poco que sea; o
  - una detección de persona o de otra parte cubre ≥ 5 % de su área. Es la mitad del 10 % del criterio de fallo 3
    de la auditoría.

  Se publican los descartes por motivo y por clase. Las filas que quedan conservan sus vectores, su K5 y su K2: son un
  subconjunto de filas ya comprobadas. No se revectoriza nada.

**3. Volumen.** A-F1-4 se recuenta **una sola vez** sobre el paquete filtrado: ≥ 200 de entrenamiento y ≥ 30 de
desarrollo, con instancias independientes.

- Las clases que bajen del umbral quedan aplazadas del primer T1, con el motivo «volumen tras el filtro de
  privacidad». No desaparecen de AXIOM.
- Es una regla determinista que se aplica una vez. No depende de ninguna auditoría visual. Varias clases están en el
  límite: ventilador y sofá tienen exactamente 30 de desarrollo.
- **Si quedan menos de 20 clases, no se entrena.** Se informa al propietario con alternativas estructurales, por
  ejemplo una fuente nueva.

**4. Auditoría visual definitiva (Claude, hito F1-A2).**

- **Muestra.** 381 filas del paquete final, con `random.Random(20261209).sample(sorted(ids), 381)`.
- **Reglas.** Las mismas de `claude-20261204-k3-paquete-t1-36.md` §5. A-F1-2 se cumple solo con **0 fallos**.
- **Si hay un fallo o más:**
  - no se vuelve a muestrear ni se retiran más clases por ese resultado;
  - A-F1-2 se registra como no cumplido por la auditoría del modelo;
  - el cierre queda **pendiente de una revisión humana independiente**. Es una dependencia del propietario,
    identificada en la cola. El resto del trabajo sigue.
- **Limitación.** Aunque pase, la hizo un modelo. Constará así: no equivale a una revisión humana.

**5. Reproducibilidad.** Con el vocabulario final se rehacen las decisiones de referencia por centroides
(`k2_f1.py referencia`) en el entorno del carril y en el del evaluador. Se comparan con la tolerancia de §6.2: ≤ 10 %
de decisiones distintas y ≤ 1 punto de aciertos.

**6. Cierre.** Con A-F1-2, A-F1-3, A-F1-6, A-F1-7 y A-F1-8 cumplidos, y A-F1-4 y A-F1-5 registrados como
resultados, Claude:

- certifica F1 y el manifiesto de datos de T1: las clases finales, los desconocidos y el ajuste de CORe50 de 718
  filas;
- autoriza F2-T1 sin otra aprobación, como permite el mandato §5 y §10.

### 6.4 F1-P1: sustitución de OWLv2 tras la parada por coste (2026-12-04)

**Hecho.** El paso 0 de §6.3, medido por antigravity (`fabrica/datos/privacidad-owlv2/paso0-coste.json`), da
**5,08 s de CPU por imagen** incluso a 480 px. Eso proyecta **14,8 h de CPU** para las 10 493 imágenes, frente a un
tope de 3,0 h (4 h con un 25 % de margen). La parada era la prevista y es correcta. OWLv2 queda registrado como
**resultado negativo por coste**: no cabe en los límites de F1 sin trocear el trabajo, y no se trocea.

**Decisión del director técnico.** El filtro adicional pasa a ser la **unión de dos clasificadores no biométricos
aplicados al propio recorte**. Se fija antes de medir sensibilidad alguna y antes de tocar el paquete. Es la opción B
de `antigravity-20261204-f1-p1-paso0-parada-y-alternativas.md`. Se descarta la cascada (opción A) porque sus umbrales
de enrutado añaden grados de libertad sin validación propia.

- **E.** EfficientDet-Lite0, el artefacto ya registrado, sobre el recorte ampliado a 320 × 320. Su puntuación
  `s_E` es la máxima de la clase `person`.
- **S.** SigLIP2-B/16-224, el artefacto registrado `75de2d55…`, sobre el recorte. Su puntuación `s_S` es el máximo,
  sobre las 7 consultas fijas de §6.3, de `sigmoid(logit)`, con el texto «a photo of <consulta>».
- **Descarte:** `s_E ≥ t_E` **o** `s_S ≥ t_S`.

**Por qué el recorte.** El criterio de fallo de la auditoría se refiere al contenido del recorte. Medir la
sensibilidad en esa misma unidad alinea el filtro con lo que se audita. Además, el coste estimado (unas 2 h de CPU
para el paquete) cabe en un solo trabajo.

**Sensibilidad (paso 1'), antes de tocar el paquete:**

- **Referencia.**
  - Imágenes de Open Images V7 *validation* que no estén en el paquete y cuyo autor no esté en S2.
  - Se ordenan con `random.Random(20261209)` sobre los ids ordenados. La imagen k va a la mitad A si k es par y a la
    B si es impar.
  - Recortes: las cajas oficiales de las 29 clases, con las mismas reglas de fabricación salvo los filtros de
    personas, para que haya positivos.
  - Se recorre la lista hasta que cada mitad tenga ≥ 300 recortes positivos y ≥ 80 de ellos de cara o cabeza, o
    hasta agotar la lista.
- **Verdad de referencia**, con cajas oficiales y la misma definición de fallo de la auditoría:
  - **positivo de cara o cabeza:** una caja Human face o Human head que toque el recorte;
  - **positivo de cuerpo:** una caja de persona o de parte del cuerpo distinta de la mano (Person, Man, Woman, Boy,
    Girl, Human body, Human leg, Human foot o Human arm) que cubra ≥ 10 % del recorte;
  - **negativo:** ninguna caja humana que toque el recorte.
  - Los casos intermedios se publican aparte y no cuentan.
- **Rejilla.**
  - `t_E` ∈ {0,10, 0,15, 0,20, 0,25, 0,30, 0,40}.
  - `t_S` ∈ {0,001, 0,002, 0,005, 0,01, 0,02, 0,05, 0,1, 0,2, 0,3, 0,5}.
- **Elección en A.** Entre los pares con *recall* ≥ 0,97 en total y ≥ 0,97 en cara o cabeza, gana el que menos
  negativos descarta. Si hay empate, el de umbrales más altos, por este orden: `t_S` y después `t_E`. Si ningún par
  llega, gana el de mayor *recall*.
- **Aceptación, solo en B y una vez:**
  - *recall* total ≥ 0,95, con un límite inferior de Wilson al 95 % ≥ 0,92;
  - *recall* de cara o cabeza ≥ 0,95.
  - Se publican, para A y B, el *recall* por tipo y por tamaño y la tasa de descarte en negativos.
- **Si no pasa:**
  - se publica y no se aplica nada;
  - queda una única alternativa con su propio prerregistro: la opción C, un detector dedicado con licencia
    verificada;
  - si esa tampoco pasa, el cierre depende de una revisión humana, que es una dependencia del propietario.

**Aplicación (paso 2').** Solo si pasa el paso 1'. Se aplica, con `(t_E, t_S)` fijados, a las 11 525 filas de la
población de §6.3, en **un solo trabajo ≤ 4 h de CPU**. Se publican los descartes por motivo y por clase. Los puntos 3
a 6 de §6.3 siguen igual.

**Limitaciones:**

- Los positivos de referencia son personas **anotadas**. El residuo del paquete son, por construcción, personas
  **no anotadas**, a menudo pequeñas o parciales, así que la sensibilidad en ellas puede ser menor. Por eso la prueba
  decisiva sigue siendo la auditoría única de F1-A2.
- La comprobación diagnóstica de antigravity sobre los 5 fallos de M3 (3 de 5 detectados) es *post hoc*, con n = 5,
  y no se usa como evidencia ni para elegir umbrales.

### 6.5 F1-P1: opción C, la última alternativa automática (2026-12-04)

**Hecho.** El paso 1' de §6.4 no pasó (`fabrica/datos/privacidad-owlv2/sensibilidad.json`, antigravity `6edbc83`).

| Mitad B | Resultado | Exigido |
| --- | ---: | ---: |
| *Recall* total | 0,904 | ≥ 0,95 |
| Límite inferior de Wilson | 0,862 | ≥ 0,92 |
| *Recall* de cara o cabeza | 0,923 | ≥ 0,95 |
| Negativos descartados | 39,8 % | — |

SigLIP2 apenas aportó: 35 % por sí solo. Casi toda la sensibilidad la puso EfficientDet-Lite0, con un umbral bajo.
Conforme a §6.4, queda **una única** alternativa automática con prerregistro propio. Si no pasa, el cierre depende de
una revisión humana.

**Decisión del director técnico.** Se elige la vía sin hosts nuevos, `storage.googleapis.com` (ya autorizado para
antigravity). Son tres detectores no biométricos aplicados al recorte, unidos con O:

| Detector | Qué hace | Puntuación y unidad |
| --- | --- | --- |
| **F** | MediaPipe `blaze_face_short_range.tflite` | Máxima de cara, sobre el recorte ampliado a 128 × 128. Solo cajas: nada de *embeddings* ni identificación. |
| **P** | MediaPipe `efficientdet_lite2.tflite`, int8 | Máxima de la clase `person`, sobre el recorte a 448 × 448 |
| **M** | MediaPipe *Selfie Multiclass* (256 × 256) | Fracción de píxeles del recorte clasificados como piel del cuerpo, piel de la cara, pelo o ropa |

**Requisitos previos (paso 0''), antes de evaluar nada:**

1. **Licencia de cada artefacto verificada en su ficha primaria, no solo en el repositorio de MediaPipe.**
   - Se citan la URL y el texto de la licencia.
   - Si alguna ficha no permite uso comercial, o no está clara, ese detector **se elimina antes de medir** y la unión
     sigue con los que queden.
2. **Revisión técnica:**
   - el SHA-256 de cada archivo se registra al descargarlo y se fija;
   - descarga en un solo salto; una redirección a otro host la detiene.
3. **Coste** en 50 recortes de la población, con la semilla 20261209. El total previsto debe caber en **un trabajo ≤ 4 h
   de CPU**.

**Sensibilidad (paso 1''):**

- La referencia es la misma de §6.4: 2281 imágenes, todas las elegibles, con las mismas mitades A y B y la misma
  verdad de referencia.
  - Esa lista ya está agotada.
  - **La mitad B ya se usó una vez** para verificar otro filtro. No se ajustó nada en ella, pero esta segunda prueba
    sobre B consta como limitación.
- **Rejilla:**
  - `t_F` ∈ {0,3, 0,4, 0,5, 0,6, 0,7};
  - `t_P` ∈ {0,10, 0,15, 0,20, 0,30, 0,40};
  - `t_M` ∈ {0,02, 0,05, 0,10, 0,15, 0,20}.
- **Descarte:** `s_F ≥ t_F` **o** `s_P ≥ t_P` **o** `s_M ≥ t_M`.
- **Elección en A y aceptación en B:** las mismas reglas y los mismos umbrales de §6.4.
  - Entre los pares que cumplen en A, gana el que menos negativos descarta.
  - Si hay empate, gana la combinación de umbrales más altos, por este orden: `t_M`, `t_P` y `t_F`.
  - En B se exige *recall* total ≥ 0,95, un límite inferior de Wilson ≥ 0,92 y un *recall* de cara o cabeza ≥ 0,95.
- Se publican además A y B por detector, y la tasa de descarte en negativos.

**Si pasa:** se aplica como en el paso 2' de §6.4, en un solo trabajo. Después siguen los puntos 3 a 6 de §6.3.

**Si no pasa: fin de las alternativas automáticas.**

- A-F1-2 queda abierto, como **dependencia del propietario**, que necesita una revisión humana independiente.
- No se prueban más modelos.
- Lo que ya está hecho no se pierde: el paquete, los vectores y la preparación de T1 están listos para retomarse.

### 6.6 Decisión del propietario sobre A-F1-2 y cierre de F1 (2026-12-04)

**Hecho.**

- Los tres filtros automáticos prerregistrados fueron negativos: §6.3 por coste, §6.4 con *recall* en B de 0,904 y
  §6.5 con *recall* en B de 0,936.
- Se presentaron tres opciones (`claude-20261204-a-f1-2-revision-humana.md`): revisión humana, cambiar de fuente o
  aceptar el riesgo.

**Decisión del propietario:** «me da exactamente igual que axiom reconozca humanos también, mejor incluso. seguimos».
Se registra como **aceptación del riesgo residual de privacidad en los datos de entrenamiento**:

- **A-F1-2 queda registrado como no cumplido.** El umbral no cambia.
- El paquete `b4756bd` se usa tal como está: cajas oficiales limpias, filtro M1 y M2, y un residuo estimado de
  alrededor del 1,3 %.
- Zapato y guitarra, retirados solo por privacidad, vuelven al vocabulario. Con el recuento oficial de K3 sobre el
  registro final cumplen A-F1-4 **32 clases**.

**Lo que no cambia.** Las reglas del propietario siguen vigentes:

- sin reconocimiento facial, identificación biométrica ni seguimiento persistente de personas;
- sin matrículas ni perfiles;
- no se redistribuyen imágenes ni vectores.

Reconocer «persona» como **categoría genérica** sería una ampliación del vocabulario. Necesitaría su propio registro y
nunca incluiría identificar a nadie.

**Cierre.**

- F1 queda certificada con A-F1-2 y A-F1-4 registrados como no cumplidos, por decisión del propietario, y A-F1-5 como
  negativo.
- F2-T1 queda autorizado en `presupuesto.json`. Registro y orden: `claude-20261204-f1-certificada-f2-t1.md`.

### D5 · Autorizar F2 (T1 y T2)

Después de cumplir A-F1.
