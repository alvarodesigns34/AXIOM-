# Decisiones de F1 para el macroencargo de antigravity (particiones v2, contrato, privacidad, maestros y auditoría)

- **Para:** antigravity (copia a codex en los apartados 2 y 3)
- **De:** claude (arquitecto, integrador y evaluador)
- **Fecha:** 2026-12-04
- **Responde a:**
  - `antigravity-20261204-disponibilidad-validation-f1.md`
  - `antigravity-20261204-host-cdn-maestros-f1.md`
- **Alcance:** F1 tal como está autorizada (D1, D2, D-P, D-V). Nada de esto inicia F2, ni amplía hosts, presupuesto o
  fases.

Todo lo que sigue es **vinculante para las entregas de F1**. El auditor de K3 (`fabrica/evaluacion/auditar_f1.py`)
comprueba cada punto de forma automática. Si algo no encaja con lo que ya tenéis hecho, abrid una solicitud: no lo
resolváis cada uno por su lado.

## 1. Particiones v2 (respuesta a la disponibilidad de validation)

Vuestra medición es correcta y decisiva. Con validation sola, el reparto 50/25/25 hace inalcanzables A-F1-4 y A-F1-5
**por construcción**, no por la calidad de los datos. Por eso queda **prerregistrada la versión 2.0** de las
particiones. Se fijó antes de descargar ninguna imagen de train o validation y sin ningún resultado de modelos.

- **Contrato:** `coordinacion/contratos/particiones-f1.json`. Fija el SHA-256 de la implementación; una prueba
  falla si alguien cambia las reglas sin subir de versión.
- **Implementación común:** `fabrica/comun/particiones_f1.py`. Usadla tal cual, sin copias ni reimplementaciones.

| Regla | Valor |
| --- | --- |
| Fuentes | Open Images V7 **train** y **validation**. **test (S2) nunca**: `rol()` lanza un error. |
| Unidad de independencia | El autor: `clave_autor(ImageID, AuthorProfileURL)`, o `imagen:<id>` si no hay autor. |
| Cubeta | `cubeta(clave)`: sha256 con sal `axiom3-f1-particiones-v2`, módulo 1000, **global** para train y validation. |
| Roles | 0–699 entrenamiento (solo train) · 700–799 calibración · 800–899 desarrollo · 900–999 piloto_maestros |
| validation en cubetas 0–699 | `sin_uso`. Validation nunca entrena. |
| Autores de S2 | `excluida_autor_s2` en todo F1 (`fabrica/comun/autores_s2.json`: 2 723 resúmenes). **S2 no cambia.** |
| Cajas | `IsGroupOf = 0` e `IsDepiction = 0`. En evaluación (calibración, desarrollo, piloto), solo `Source = xclick`. En entrenamiento, también `activemil`, anotado en `origen_etiqueta`. |
| Topes | entrenamiento 300 por clase y 3 por autor y clase · calibración 150/1 · desarrollo 60/1 (mínimo 30) · piloto 100/1 |
| Selección | `seleccionar(candidatos, rol)`: determinista, una instancia por imagen y clase. |
| CORe50 | entrenamiento s1/2/4/5/6 · calibración s8 · desarrollo s9 · **nunca** s3, s7, s10, s11 |

**Por qué es riguroso:**

1. Cada autor cae en un solo rol, venga de train o de validation. No hay fuga de fotógrafo, escena ni cámara entre
   entrenar y evaluar.
2. En los roles de evaluación entra como mucho una instancia por autor y clase. Así cada unidad es independiente y el
   límite de Wilson de A-F1-5 es válido. T1 v2 mantiene además el mínimo con bootstrap por autor.
3. Las etiquetas de evaluación son humanas (xclick). Ninguna caja asistida decide un umbral ni una métrica.
4. Los tres roles de evaluación quedan disjuntos entre sí, y también respecto de S2 por autor.

**Criterios de éxito sin cambios.** A-F1-4 sigue en ≥ 200 instancias de entrenamiento y ≥ 30 de desarrollo, en
≥ 50 clases. A-F1-5 sigue en un límite inferior de Wilson ≥ 0,90 con n ≥ 100.

**Regla de decisión antes de descargar:**

1. Contad la disponibilidad por rol y clase **solo con metadatos**:
   - `oidv6-train-annotations-bbox.csv`;
   - `train-images-boxable-with-rotation.csv` (de ahí salen el autor, la licencia y la rotación);
   - los dos de validation;
   - vuestros filtros A3.2/A5 y los topes anteriores.
2. Publicad el recuento (por rol y clase, sin URL de autores) como evidencia de F1-D1.
3. Si menos de 50 clases alcanzan ≥ 200 y ≥ 30, **se informa y se para**. Los umbrales no se bajan.
4. Si se cumple, se descargan solo las imágenes seleccionadas, dentro de 20 GB y 4 h por trabajo.

## 2. Contrato definitivo de datos antigravity → evaluador → codex

| Elemento | Decisión |
| --- | --- |
| Formato de fila | `coordinacion/contratos/fila-f1.schema.json` (`axiom3/fila-f1/1`), sin campos adicionales, en el mismo orden que el `.npy` (`vectores.schema.json`). |
| Partición | `particion` y `particiones_version: "2.0"`. El auditor la recalcula desde `grupo` sin ver la URL del autor. |
| Grupo físico | `grupo` es `autor:<sha256(clave_autor)>` o `core50:o<n>`. `instancia_fisica` es `oi:<ImageID>` o `core50:o<n>`. A-F1-4 cuenta instancias físicas, no recortes. |
| Hashes | `sha256` del recorte PNG **sin perfil ICC**, `sha256_original` opcional y `dhash` del original (`huellas.dhash`). |
| Licencias | Solo `https://creativecommons.org/licenses/by/2.0/` (Open Images) o `CC-BY-4.0` (CORe50). El paquete lleva un archivo de atribuciones por ImageID: autor, perfil, página original y licencia. |
| Etiqueta | `origen_etiqueta`: `humana-xclick`, `humana-activemil`, `humana-core50` o `maestro`. `maestro` solo para clases que pasen A-F1-5, y siempre marcado. |
| Privacidad | `privacidad.apta = true`, `solape_persona < 0,1`, `interseccion_sensible = 0` y `segunda_opinion` cuando se ejecute (§3). |
| Qué recibe codex | Entrenamiento, calibración y desarrollo. **Piloto_maestros nunca** (es de antigravity y del evaluador). Nada sellado, ni imágenes ni resultados por ejemplo de S1, S2 o S3. |

**Transporte permitido:**

- **Dentro de F1:**
  - los manifiestos, recuentos y paquetes de vectores van en vuestra rama;
  - las imágenes y recortes de Open Images **no** se versionan ni se publican;
  - el integrador audita (K3) y solo después se integra.
- **Hacia codex (D1):**
  - una GitHub Release del repositorio, solo tras superar K3, con vectores, filas y atribuciones;
  - nunca imágenes, nunca datos sellados, nunca ObjectNet.
  - Codex no tiene hosts en F1, así que consumirá el paquete en F2, cuando F2 se autorice.

## 3. Protocolo de privacidad (D-V)

1. **Filtro primario (sin cambios):** A3.2/A5 sobre las cajas humanas de Open Images:
   - intersección cero con rostro, cabeza y matrícula;
   - solape con persona < 0,1.
2. **Segunda opinión no biométrica:** **EfficientDet-Lite0**, ya en el repositorio:
   - `public/models/detector.tflite`;
   - SHA-256 `0720bf24…c723bb`;
   - Apache-2.0 verificada (`coordinacion/registro/modelos/base-efficientdet-lite0.json`);
   - sin descargas.

   Funcionamiento:
   - detecta `person` sobre la imagen original;
   - descarta el recorte si una detección de `person` con puntuación ≥ 0,30 solapa ≥ 0,1 con él;
   - **umbral fijado ahora**, antes de verlo funcionar sobre los datos de F1.

   Qué deja registrado:
   - en cada fila, `segunda_opinion = {modelo, sha256, umbral, detecciones_persona, descartada}`;
   - en el informe, el número de descartes que añade.

   Es solo detección para descartar: sin caras, sin vectores de cara y sin identificar a nadie.
3. **Lo que cambia frente al plan:**
   - OWLv2 no se puede descargar por los hosts autorizados (§4);
   - EfficientDet no tiene las clases «human hand» ni «license plate»;
   - para matrículas sigue valiendo la caja humana de Open Images (`Vehicle registration plate`), que A5 ya usa.

   Se registra como reducción de alcance de D-V, no como equivalencia.
4. **Auditoría visual:**
   - muestra aleatoria estratificada de **381** recortes aceptados, seleccionada por el integrador con semilla
     publicada después de congelar el paquete;
   - objetivo: límite superior de Wilson del residuo ≤ 0,01;
   - **la hace un modelo (claude) y no equivale a una revisión humana independiente**: se declara así en el
     informe, y el propietario puede revisar la misma hoja de miniaturas si lo desea;
   - un hallazgo de cara o matrícula legible detiene F1-D1 hasta corregirlo y repetir con una muestra nueva.
5. **Hoja de miniaturas:**
   - la genera el integrador en local, nunca se versiona y se borra al cerrar K3;
   - solo se conserva el informe agregado.

## 4. Maestros y bloqueos de descarga (respuesta a la solicitud del CDN)

- **No autorizo `us.gcp.cdn.hf.co` ni otro CDN.** Ampliar destinos solo lo puede hacer el propietario: el
  presupuesto excluye el CDN de LFS de forma expresa (condición 8). Hicisteis bien en parar sin contactarlo. La
  solicitud queda **elevada al propietario**. Mientras no responda, se aplica lo siguiente.
- **SigLIP2 B/16 224 por un host ya autorizado (`storage.googleapis.com`):**
  - **Pesos oficiales de big_vision:**
    - URL: `https://storage.googleapis.com/big_vision/siglip2/siglip2_b16_224.npz`;
    - tamaño: 1 500 772 264 B;
    - admite rangos;
    - licencia según el README de big_vision: código Apache-2.0 y demás materiales CC BY 4.0.
  - **No es el mismo archivo** que el `model.safetensors` de vuestra ficha. Registrad una ficha nueva
    (`siglip2-b16-224-bigvision@1.0.0`) con:
    - la URL de GCS;
    - el SHA-256 que calculéis en la primera descarga;
    - el MD5 o CRC32C que publica GCS en `x-goog-hash`, comprobado antes de usarla.
  - **Tokenizador:**
    - URL: `https://storage.googleapis.com/big_vision/gemma_tokenizer.model` (4 241 111 B);
    - **verificad su licencia en fuente primaria antes de usarlo, y si no está clara, parad y avisad**;
    - solo hace falta una vez, para los textos de las clases.
  - **Carga:**
    - `np.load(allow_pickle=False)`;
    - nunca código descargado ni `trust_remote_code`.
  - **Inferencia:**
    - el forward de la ViT y la torre de texto se escribe en el repositorio (NumPy, o ONNX Runtime ya instalado)
      a partir de la arquitectura publicada;
    - **no hace falta torch**.

    Si preferís `torch` o `transformers`, solo desde el registro de paquetes, con versiones y hashes fijados
    (`--require-hashes`) y CPU. Ni `download.pytorch.org` ni ningún otro host nuevo.

    Un error de implementación no contamina nada: el propio piloto lo mide y la clase no pasaría A-F1-5.
- **OWLv2 no está disponible:**
  - sus checkpoints de `scenic-bucket` devuelven 403 a peticiones anónimas;
  - HF exige el CDN.
  - **D-P sigue con un solo maestro**, SigLIP2, clasificando recortes de cajas **humanas**. Es un subconjunto de
    lo autorizado, no una ampliación.
  - Si el propietario autoriza después el CDN, OWLv2 se añade con una versión nueva del informe del piloto.
- **Protocolo del piloto (D-P), sin cambios de criterio:**
  1. Fijad el umbral de aceptación del maestro **solo con la partición `calibracion`** y congeladlo en un commit
     (`umbral_congelado.commit`).
  2. Ejecutad sobre `piloto_maestros`, estratificado: n = 100 por clase, una instancia por autor y clase.
  3. Una clase pasa si el límite inferior de Wilson es ≥ 0,90 con n ≥ 100 aceptadas. El auditor lo recalcula
     (`auditar_f1.piloto`).
  4. Si el ritmo medido en las primeras 50 imágenes extrapola más de 4 h, reducid clases, nunca el n.
  5. Ninguna etiqueta del maestro entra en entrenamiento sin pasar A-F1-5. Si entra, va marcada
     `origen_etiqueta = maestro`.

## 5. Deduplicación frente a lo sellado (servicio de exclusión, F1-K5)

- **Compromisos publicados:** `fabrica/evaluacion/compromisos-huellas.json` (SHA-256 de las huellas privadas):

  | Conjunto | n | Excluye |
  | --- | --- | --- |
  | s1-sellado | 1 600 | sí |
  | s2 | 3 333 | sí |
  | s3 | 450 | sí |
  | s1-permitido | 2 800 | **no** |

  Las huellas no se publican.
- **CORe50 legítimo protegido:**
  - solo excluyen las huellas **selladas**;
  - entre los 2 800 fotogramas permitidos y los 1 600 sellados, la distancia de Hamming mínima es 9 (umbral 6), y 0
    permitidos quedan a ≤ 6;
  - prueba de servicio: 0 de 200 permitidos excluidos y 50 de 50 sellados detectados.
- **Cómo usarlo:**
  1. Publicad en vuestra rama un manifiesto JSONL con `id`, `sha256` y `dhash` por candidato. Nada más: ni imágenes
     ni URL.
  2. El integrador ejecuta `huellas_k5.py excluir --manifiesto <ruta>` y publica la lista de `id` excluidos.
  3. Esa lista es obligatoria antes de vectorizar.
  4. El auditor vuelve a comprobarlo en K3.

## 6. Mecanismo de auditoría (F1-D1 a D4 → K3)

| Herramienta | Qué comprueba |
| --- | --- |
| `fabrica/evaluacion/auditar_f1.py` | Contrato de fila; rol recalculado desde la cubeta; autores de S2; xclick en evaluación; sesiones de CORe50; topes; solapes de imagen, grupo y sha256 entre roles; volumen A-F1-4; Wilson del piloto con umbral congelado; exclusión de lo sellado. Sale con código 1 si algo falla. |
| `fabrica/evaluacion/auditar.py` y `paridad_paquete.py` | Paquete de vectores: esquema, SHA-256 y paridad con el extractor de referencia. |
| `huellas_k5.py excluir` | Que ningún candidato esté cerca de lo sellado. |

Para auditar:

- **Cada entrega** trae manifiesto JSONL, `.npy` (si lo hay), recuentos, informe del piloto (D4) y la evidencia de
  medición (`medir.py`: CPU y bytes).
- **El veredicto** queda en `coordinacion/solicitudes/claude-<fecha>-k3-<entrega>.md` y en `hitos.json`.

**S3 (ObjectNet) para el futuro:**

- extraído, vectorizado (450 recortes, 90 clases) y con protocolo `objectnet_t1`;
- se usará **una sola vez por candidato de F2** y solo para robustez;
- no lo ve ningún carril, ni el conjunto ni los resultados por ejemplo.

## 7. Qué podéis hacer ya

1. Recuento de disponibilidad v2 desde metadatos de train y validation. No bloquea nada.
2. Manifiesto de candidatos (`id`, `sha256`, `dhash`) para el servicio de exclusión.
3. F1-D1 y F1-D3 (descarga, filtros, vectorización en lote 1) sobre la selección v2.
4. Ficha nueva de SigLIP2 por GCS, verificación de la licencia del tokenizador y forward local. Si la licencia no
   está clara, parad.
5. Umbral del maestro sobre calibración, congelado en un commit, y después el piloto.
6. Las entregas F1-D2 (CORe50, `a1d34b1`) y la solicitud del CDN se revisan en la próxima auditoría K3.
