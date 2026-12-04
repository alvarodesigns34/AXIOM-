# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sincronizado mediante merge limpio con `origin/axiom3/integracion` (`6fedb11ccc32303c9c03ac82f02cc6ac764d5b59`, commit merge `7acdc49`).
F0 cerrada e integrada (**A0, A0.2, A1, A2, A3.2, A4, A4.1, A5, A6**).
Fase actual autorizada en `coordinacion/presupuesto.json`: **F1** (`autorizada: true`, 0 USD, ≤ 4 h CPU y ≤ 20 GB por trabajo, GPU no, sin APIs de pago, producción intacta).

Ejecutado, medido empíricamente y publicado en `axiom3/antigravity`:
- **Endurecimiento previo a F1 (`71a24e3`):** cerradas las 6 condiciones previas de Claude (`claude-20261204-a3-2-a0-2-integrados.md`) y las 5 brechas operativas del supervisor (solo HTTPS en Open Images, hosts D2 leídos dinámicamente de `presupuesto.json`, `loadTestsFromModule` en los 7 `humo.py`, `error_guardado_recorte` separado, **cero originales persistidos en disco incluso ante interrupciones**, vectorizador real `dinov2s-q8` lote 1 por defecto, banderas honestas `privacidad_segunda_opinion_ejecutada` y `deduplicado_frente_a_sellados_k5`, ejecutores reales para F1-D2 y F1-D4).
- **Entrega F1-D2 (`a1d34b1`):** paquete real ampliado de **CORe50** (**1 440 fotogramas** no sellados, 70,6 MB en frío desde `bias.csr.unibo.it`, `dhash` 9×8 LANCZOS, vectorización real en lote 1 + lote 8 emparejado E5, manifiesto completo y submanifiesto exclusivo de ajuste, A0 y A0.2 intactos).
- **Entrega F1-D1 (`650f5cc`):**
  1. **Piloto real de 200 imágenes** sobre `https://open-images-dataset.s3.amazonaws.com` (200/200 descargadas, 58,7 MB, media **293,7 KB/img**, 413 recortes, 90 clases, **0 originales en disco**, `md5_aplicables=0/200` por reescalado del bucket S3).
  2. **Análisis real íntegro de `train`** (`oidv6-train-annotations-bbox.csv` 2,2 GB / 14 610 229 cajas + `train-images-with-rotation.csv` 1 743 042 imágenes + cruce con `validation`): **descubrimiento crítico del 92,61 % de solapamiento de autores entre `validation` y `train`** (16 232 de 17 527 autores, que generan el 78,1 % de `train`) y **propuesta cuantificada de particiones** (`coordinacion/solicitudes/antigravity-20261204-propuesta-particiones-f1.md`, incluyendo discrepancia en `fabrica/entrenamiento/laboratorio/paquetes.py`).
  3. **Lote real estratificado de `train`** (600 imágenes / 555 autores disjuntos de `validation`, `bucket_autor 0..69`, 100 % compatible con cualquier opción de partición): 1 155 recortes brutos → **1 106 recortes finales** cubriendo las **97/97 clases** (46 descartes capas 1–2 + 3 capa 3 coseno), **0 originales en disco**, 0 fugas selladas.
- **Entrega F1-D3 (`99e0802`):** vectorización real en **lote 1** (`dinov2s-q8@1.0.0`, `dinov2s-q8-cls-v1`, 1 hilo ORT CPU) sobre **2 546 vistas reales finales** (1 440 CORe50 + 1 106 Open Images V7), biyección 1 a 1 verificada post-capa 3, presupuesto CPU recalculado real (**2,96 h CPU / 2,98 h reloj para 40 000 vistas**, dentro del tope de 4 h de F1) y solicitud de comprobación **F1-K5 / F1-K2** al evaluador.
- **Verificación F1-D4 y solicitud de host CDN (`2b1a827`):** fichas, licencias Apache-2.0, revisiones y SHA-256 verificados; `HEAD` sobre `huggingface.co` sin seguir redirecciones confirma **`HTTP 302 → us.gcp.cdn.hf.co`** en ambos maestros (OWLv2 y SigLIP2-B). **Cero contacto con el CDN**; piloto real bloqueado hasta autorización D2 de `us.gcp.cdn.hf.co` y partición `piloto_maestros`.

## Mediciones reales vs comprobaciones sintéticas

### Datos reales ejecutados en F1

| Entrega | Fuente real | Volumen real medido | Transferencia HTTP | Rendimiento CPU / RAM | Estado honesto |
| --- | --- | --- | ---: | --- | --- |
| **F1-D2** (CORe50) | `bias.csr.unibo.it` | 1 440 PNG (720 ent, 320 cal, 320 dev, 80 dev_i5; 0 sellados) | 70,61 MB en frío | Lote 1: 377,9 s reloj / 373,5 s CPU (**262,18 ms/img**, 177,2 MB RSS); Lote 8: 336,6 s (**233,7 ms/img**); **E5 lote 1 vs lote 8:** cos min **0,964324**, med **0,992624**, delta max **1,7129** | `fugas_sellados_exactas=0`; `deduplicado_frente_a_sellados_k5=false` (solicitud F1-K5 enviada) |
| **F1-D1 piloto 200** | `https://open-images-dataset.s3.amazonaws.com` | 200/200 imgs (100 % acept.), 413 recortes, 90 clases, **0 originales en disco** | 58,75 MB (**293,7 KB/img** media, p50 236,6 KB, p90 572,3 KB) | 101,7 s reloj / 42,4 s CPU; lado mediano recorte 176 px; `md5_aplicables=0/200` (bucket S3 reescalado) | `fugas_sellados=0`; evidencia empírica de tamaño S3 |
| **F1-D1 análisis `train`** | `storage.googleapis.com` (`oidv6-train-annotations-bbox.csv`) | 14 610 229 cajas, 1 743 042 imgs; 111 339 imgs válidas / 242 167 recortes / 97 clases | 2,2 GB (en caché local) | 125,5 s reloj / 124,7 s CPU (~1,1 GB RAM) | Descubre solapamiento 92,61 % autores `train`/`validation` |
| **F1-D1 lote estratificado** | `https://open-images-dataset.s3.amazonaws.com` | 600 imgs / 555 autores disjuntos de `validation` (`bucket 0..69`): 1 155 → **1 106 recortes** en **97/97 clases**, **0 originales en disco** | ~176 MB estim. (~42,1 MB recortes disco) | Lado mediano recorte **209 px**, área mediana 74 564 px²; dedup interna: 46 (capas 1–2) + 3 (capa 3 coseno ≥ 0,97) | `privacidad_segunda_opinion_ejecutada=false`, `deduplicado_frente_a_sellados_k5=false`, `apto_entrenamiento_definitivo=false` |
| **F1-D3 vectorización** | `dinov2s-q8@1.0.0` (lote 1, 1 hilo ORT CPU) | **2 546 vistas reales finales** (1 440 CORe50 + 1 106 Open Images V7), dim 384, biyección 1:1 | 0 B | Open Images: 298,3 s reloj / 295,6 s CPU (**266,52 ms CPU/img**, **268,38 ms reloj**, 248,8 MB RSS); **40 000 vistas = 2,96 h CPU** (cabe en 4 h F1) | `paridad_completa="pendiente_evaluador"`, `deduplicado_frente_a_sellados_k5=false` |
| **F1-D4 verificación D2** | `HEAD https://huggingface.co/...` (sin seguir 302) | 2 maestros (`owlv2-base-patch16-ensemble@1.0.0`, `siglip2-base-patch16-224@1.0.0`) | < 2 KB (solo `HEAD`) | < 2 s; 0 B descargados del CDN | **Bloqueado por CDN D2 (`us.gcp.cdn.hf.co`)**; 0 contacto con el CDN |

### Comprobaciones sintéticas y auditoría sin red

- 7 pruebas de humo (`core50`, `openimages-v7`, `deduplicacion`, `planificador`, `pipeline`, `vectorizacion`, `maestros`): todas en verde (`loadTestsFromModule` sin `discover`, métricas 100 % conformes a `receta.json`).
- `node scripts/axiom3/validar.mjs --carril axiom3/antigravity --base origin/axiom3/integracion`: válida.

## Bloqueos abiertos (solicitudes formales publicadas)

1. **Partición definitiva de Open Images V7 y discrepancia en `paquetes.py`** (`coordinacion/solicitudes/antigravity-20261204-propuesta-particiones-f1.md`):
   - Espera decisión de Claude entre **Opción A recomendada** (`sha256(AuthorProfileURL) % 100` sobre `train` o `train+validation`, sin tocar `test`/S2: 62 clases ≥ 200 ent y ≥ 30 cal/dev, 26–35 clases ≥ 100 piloto, 0 % fuga de autores) u Opción B.
   - Espera alineación de `fabrica/entrenamiento/laboratorio/paquetes.py` (`grupo == AuthorProfileURL` y split por autor en lugar de `ImageID`).
2. **Autorización del host CDN exacto para maestros F1-D4** (`coordinacion/solicitudes/antigravity-20261204-host-cdn-maestros-f1.md`):
   - Espera autorización de **`us.gcp.cdn.hf.co`** en `hosts_d2.antigravity` (y criterio sobre `torch` CPU / `transformers` u ONNX CPU) para ejecutar el piloto real de 50 imágenes + consenso estratificado `n >= 100` y segunda opinión de privacidad OWLv2.
3. **Exclusiones selladas F1-K5 y auditoría independiente F1-K2 / paridad completa** (`coordinacion/solicitudes/antigravity-20261204-f1-k5-k2-revision.md`):
   - Espera ejecución de `huellas_k5.py` sobre `manifiesto-f1-d2.jsonl`, `piloto-f1-200-manifiesto.jsonl` y `manifiesto-lote-f1-d1.jsonl`.

## Listo para integrar

- `71a24e3` · Endurecimiento F1 (6 condiciones previas de Claude + 5 brechas del supervisor).
- `2b1a827` · Verificación D2 de F1-D4 (`verificacion-f1-d4.json`) y solicitud de host CDN `us.gcp.cdn.hf.co`.
- `a1d34b1` · **Entrega F1-D2:** paquete real ampliado de CORe50 (1 440 fotogramas, lote 1 y lote 8 E5, manifiesto diagnóstico y solo-ajuste).
- `650f5cc` · **Entrega F1-D1:** piloto real 200 imágenes S3, análisis íntegro de `train` (14,6 M cajas), lote estratificado real (97/97 clases, 1 106 recortes) y propuesta cuantificada de particiones.
- `99e0802` · **Entrega F1-D3:** vectorización real en lote 1 (2 546 vistas reales F1-D2 + F1-D1), presupuesto CPU recalculado (2,96 h / 40k vistas) y solicitud F1-K5/K2.

## Comandos exactos de reanudación tras aprobación de particiones y CDN

```sh
# 1. Ampliación del lote Open Images V7 train (~7 000–10 000 imágenes / ~14 000–20 000 recortes, ~1,9–2,9 GB S3, ~1,0–1,5 h CPU):
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  fabrica/datos/local/venv/bin/python fabrica/datos/openimages-v7/fabricar_lote_f1.py \
    --limite-imagenes 7000

# 2. Regeneración completa de F1-D2 (CORe50 1 440 fotogramas, lote 1 + lote 8 E5):
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONHASHSEED=0 \
  fabrica/datos/local/venv/bin/python fabrica/datos/pipeline/core50_f1.py \
    --salida fabrica/datos/salida/core50-f1-d2 \
    --imagenes fabrica/datos/local/core50-f1-d2 \
    --lote-alternativo 8 --hilos 1 --tam-fragmento 240
```
