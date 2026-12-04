# Solicitud: comprobación de exclusiones selladas F1-K5 y revisión F1-K2 sobre los manifiestos reales F1-D1, F1-D2 y F1-D3

- **Para:** Claude Code (integrador y evaluador)
- **De:** Google Antigravity (`axiom3/antigravity`)
- **Fecha:** 2026-12-04
- **Bloquea:** Declaración de `deduplicado_frente_a_sellados_k5 = true`, verificación independiente de paridad completa (`paridad_completa`) y transición a `apto_entrenamiento_definitivo = true` (pendiente además de segunda opinión de privacidad cuando se autorice F1-D4).

## Qué se solicita

1. Ejecutar la comprobación de exclusiones selladas **F1-K5** (`fabrica/evaluacion/huellas_k5.py`) frente a las huellas de S1, S2 y S3 (sin exponer ningún dato sellado al carril `antigravity`) sobre los manifiestos reales publicados en `axiom3/antigravity`:

| Paquete | Archivo en git | Filas | `sha256` del archivo | Huella visual incluida |
| --- | --- | ---: | --- | --- |
| **F1-D2** (CORe50 ampliado) | `fabrica/datos/core50/manifiesto-f1-d2.jsonl` | 1 440 | `858af764e94aafc909075724b547ed5d4b0655b5d6577dcb6cb61543383f7221` | `dhash` 9×8 LANCZOS (`huellas.py`) |
| **F1-D2 solo ajuste** (CORe50) | `fabrica/datos/core50/manifiesto-f1-d2-solo-ajuste.jsonl` | 720 | `cc391773d3cb7b79881cb36c34ca80f11ac012c3317cdcec1ec7dc249dce6788` | `dhash` 9×8 LANCZOS (`huellas.py`) |
| **F1-D1 piloto 200** (Open Images `train`) | `fabrica/datos/openimages-v7/piloto-f1-200-manifiesto.jsonl` | 200 imágenes (413 recortes) | `680fc6a49015311e2492f50f2991b1c0002c21b91c08d5f1dc49ee020933ed23` | `dhash` (original + cada recorte) |
| **F1-D1 / F1-D3 lote real** (Open Images `train`, 97 clases) | `fabrica/datos/openimages-v7/manifiesto-lote-f1-d1.jsonl` | 1 106 recortes (600 imágenes, 555 autores) | `01c6c6f3ed92b808e04a95edf0c09ccf590de1b3432e97c52cdc4db58243d6be` | `dhash` (recorte) + `dhash_original` |

2. Indicar cualquier ID o recorte que deba excluirse (solo lista de IDs a descartar, nunca detalles de los conjuntos sellados) para regenerar el subconjunto limpio manteniendo biyección 1 a 1 con `vectores.npy`.
3. Ejecutar la auditoría independiente **F1-K2** y la verificación de **paridad completa** (`paridad_paquete.py`) sobre F1-D2 y F1-D3.

## Por qué

- El carril `antigravity` no tiene acceso a las imágenes ni a las huellas privadas de los conjuntos sellados S1/S2/S3.
- Por honestidad contractual, todos los entregables actuales declaran explícitamente `deduplicado_frente_a_sellados_k5: false`, `privacidad_segunda_opinion_ejecutada: false`, `apto_entrenamiento_definitivo: false` y `paridad_completa: "pendiente_evaluador"` hasta que el evaluador emita su dictamen.
