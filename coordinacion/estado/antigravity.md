# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sincronizado con `origin/axiom3/integracion` (`d28e597`, merge limpio sin rebase ni force push).
Todas las correcciones solicitadas tras la auditoría independiente de Claude (**A0.1**, **A3.1**, **A4.1**
y endurecimiento de **A5**) están completadas, probadas y publicadas en `axiom3/antigravity`.

Fase autorizada: **F0** (0 USD, ≤ 15 min CPU, ≤ 2 GB por trabajo, sin GPU, sin APIs de pago, sin descargar ni
ejecutar maestros, sin contactar S3 en F0, producción intacta). **No se ha iniciado F1 ni F2.**

## Encargos F0 y correcciones post-auditoría

- [x] **A0 (integrado `340900b`) + A0.1 · Portabilidad y endurecimiento de CORe50** (`2c06aa1`, `fabrica/datos/core50/`):
  - **Datos reales:** regenerados `manifiesto.jsonl` (`5fbe3cef…`) y `entrega.json` (`cabecera_sha256: 8fd11e21…`)
    en **lote 1** (una inferencia por imagen, como `src/perception/live.ts` y `vectorizar.py --individual`) sobre
    los 400 PNG verificados contra `fotogramas.jsonl` (106,34 s CPU en `Intel Xeon @ 2.30GHz` AVX2 sin AVX-512
    VNNI, ORT 1.24.4, Python 3.12.16). Validados con `paridad_paquete.py` (`ok: true`, `datos_identicos: true`)
    y con `t1/datos.cargar_paquete` y `separar` de `codex`. Se conserva trazabilidad completa de A0 (lote 16,
    `00f816f` / `340900b`) en `referencia-a0-lote16.json` y `entrega.json#version_anterior_a0`.
  - **Paridad en dos niveles:** `preparar.py` usa `fabrica/evaluacion/paridad_paquete.comparar()` (datos exactos y
    envolvente numérica q8 entre CPUs).
  - **Certificaciones derivadas de evidencias:** `privacidad_revisada` derivada de `revision-privacidad.json`
    (muestra ≥ 50, IDs en selección, 0 hallazgos, SHA-256 registrado) y `deduplicado_frente_a_sellados` derivada
    de `sellado.fugas` + contraste SHA-256/ID (`metodo: "sha256_e_id_exactos"`).
  - **Endurecimiento HTTP + humo portable (pruebas sintéticas sin red):** cliente `_ClienteHttpPersistente` falla
    sin reintentos ante HTTP `200` a `Range`, falta de `Content-Length`, exceso de rango o tope total de 25 MB;
    `humo.py` sustituye `norma_l2_sintetica_0` por dimensión 384, finitud/no nulidad, repetibilidad coseno ≥ 0,999
    en lote 1 y 7 pruebas de regresión en `test_core50.py` (servidor local `127.0.0.1`).
- [x] **A1 · Licencias de conjuntos en la fuente primaria** (integrado `eb8c166`): ObjectNet (solo S3), COCO 2017
  (condicionado), LVIS v1 (condicionado), Google Scanned Objects (CC-BY-4.0), **Objectron (mantenido `condicionado`)**
  y **CO3D v2 (mantenido `pendiente` / excluido)**.
- [x] **A2 · Fichas de los cuatro maestros locales** (integrado `bd5d073`): OWLv2, SigLIP2-B, Florence-2-base y
  SAM 2.1 Hiera-Small con licencias y SHA-256 LFS verificados. Ningún peso descargado ni ejecutado en F0.
- [x] **A4.1 · Correspondencias semánticas y recuentos exactos** (`90b5f77`):
  - **Open Images V7** (`fabrica/datos/openimages-v7/taxonomia.json`): **97/121** clases activas, **125** clases
    OI oficiales asignadas (sin cambios en `clases` respecto a A4, por lo que **S2 v1.1 sigue alineado**; comunicado
    en `coordinacion/solicitudes/antigravity-20261203-a4-1-s2-coherencia.md`). `excluidos_subarboles` renombrado a
    `subarboles_vetados_salvo_mapeo_explicito` con descripción exacta y 8 excepciones declaradas.
  - **LVIS v1.0** (`fabrica/datos/lvis-v1/taxonomia.json`): retirado `peine ← hairbrush` (`peine` pasa a
    `sin_equivalente`) y retirados los casos dudosos `crock_pot` (`olla`), `pillow` (`cojin`) y `knife` genérico
    (`cuchillo_cocina`). Recuento exacto verificado por pruebas (`fabrica/datos/test_taxonomia.py`, 3/3 en verde):
    **113/121** clases activas y **159 categorías únicas** (partiendo de las 163 de A4 menos las 4 retiradas;
    corregido el error del informe de estado previo). Informe actualizado en `fabrica/datos/taxonomia-informe.md`.
- [x] **A5 (integrado `bd5d073`) + Endurecimiento de privacidad para F1** (`bd2a00e`):
  - Reglas deterministas en `fabrica/datos/privacidad.py`: **intersección cero (`> 0`)** para `rostro`, `cabeza` y
    `matricula`; umbral `>= 0,1` para `persona`, `cuerpo_humano` y resto de cajas sensibles.
  - Diseño del segundo filtro local con OWLv2 para F1 (`fabrica/datos/PRIVACIDAD-F1.md` + interfaz sin pesos
    `evaluar_segunda_opinion`, veto estricto a biometría/reconocimiento facial, `medir_recuperacion_personas` y
    `limite_superior_wilson` según `plan-f1-f2.md` §2.3). **OWLv2 no se descarga ni se ejecuta en F0.**
  - Pruebas sintéticas y de regresión en `fabrica/datos/test_privacidad.py` (9 pruebas) + `test_deduplicacion.py`
    (3 pruebas) = 12/12 en verde vía `fabrica/datos/deduplicacion/receta.json`.
- [x] **A6 · Deduplicación en tres capas** (integrado `bd5d073`): capas exacta, dHash64 y coseno ≥ 0,97 probadas
  sobre datos sintéticos. Las capas 2 y 3 frente a S1/S2 quedan para F1 con las huellas del integrador (F1-K5/F1-K2).
- [x] **A3.1 · Seguridad, límites efectivos y minimización en Open Images V7** (`a435616`, `fabrica/datos/openimages-v7/`):
  - Lectura por rangos HTTP con `206` obligatorio y `Content-Length <= rango` tanto para el prefijo de cajas (16 MB)
    como para el CSV de imágenes (tope 64 MB en F0 con parada temprana; se documenta el hallazgo empírico de que
    `train-images-boxable-with-rotation.csv` no sigue orden alfabético por `ImageID`).
  - Topes de transferencia: 20 MB/imagen, 250 MB totales en F0 (`PresupuestoBytes`), verificación `Content-Type: image/*`,
    y captura resiliente de `ConnectionResetError` / `http.client.IncompleteRead` contabilizada en
    `imagenes_no_disponibles` y `errores_descarga_por_tipo` (R5).
  - Motivos separados para `License` ausente, `Author` ausente y `cajas_coordenadas_invalidas`.
  - Minimización estricta: imágenes con cualquier caja sensible guardan solo recortes aceptados (`solo_recortes`),
    nunca la imagen completa en disco, aplicando intersección cero A5 para caras, cabezas y matrículas.
  - **Sin S3 en F0:** eliminado el manifiesto antiguo descargado desde S3; `HOSTS_AUTORIZADOS_F0 = {"storage.googleapis.com"}`;
    S3 queda bloqueado por defecto hasta la decisión D2 en F1.
  - **Verificación en F0 (100 % sintética sin red externa):** `test_openimages.py` (servidor local `127.0.0.1`) +
    `test_taxonomia.py` ejecutados por `humo.py` (8/8 pruebas en verde).

## Listo para integrar

- `2c06aa1` · **A0.1 · Portabilidad numérica, lote 1, certificaciones con evidencia y endurecimiento HTTP en CORe50**
  (`fabrica/datos/core50/`). Conserva trazabilidad de A0 (`referencia-a0-lote16.json`).
- `bd2a00e` · **A5 · Endurecimiento determinista de privacidad (intersección cero en caras/cabezas/matrículas) y diseño de segunda opinión OWLv2 para F1** (`fabrica/datos/privacidad.py`, `test_privacidad.py`, `PRIVACIDAD-F1.md`, `deduplicacion/receta.json`).
- `90b5f77` · **A4.1 · Correcciones semánticas en LVIS (113/121 clases, 159 categorías únicas), descripción exacta en Open Images V7 y pruebas de regresión** (`fabrica/datos/openimages-v7/taxonomia.json`, `lvis-v1/taxonomia.json`, `taxonomia-informe.md`, `test_taxonomia.py`, solicitud `antigravity-20261203-a4-1-s2-coherencia.md`).
- `a435616` · **A3.1 · Receta endurecida de Open Images V7 sin S3, con rangos 206, topes de bytes, minimización a recortes y pruebas sin red externa** (`fabrica/datos/openimages-v7/`).

## Bloqueos y pendientes hacia F1

- **C3 de `codex`:** pendiente de los resultados reales de desarrollo con CORe50 y su reproducción por el integrador
  (requisito de `plan-f1-f2.md` §1).
- **Decisiones del propietario (D1, D2 y D4 en `plan-f1-f2.md` §6):**
  - D2: autorización del host oficial de imágenes de Open Images para descargar imágenes reales en F1 (actualmente
    bloqueado en F0 por `HOSTS_AUTORIZADOS_F0`).
  - D4: autorización expresa de F1 en `coordinacion/presupuesto.json` antes de descargar a escala o ejecutar OWLv2/SigLIP2-B.
- **LVIS / COCO (licencias Flickr):** si se usan en F2, filtrar únicamente ids 4, 5, 7 y 8 y consultar al integrador
  antes de usar CC BY-SA (id 5), según `claude-20261203-correcciones-a3-a4-a5.md`.
