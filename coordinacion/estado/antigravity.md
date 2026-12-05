# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** *fast-forward* limpio con `origin/axiom3/integracion` (`ceb0916`, sin rebase ni force push), incorporando la actualización de topes de desconocidos en `fabrica/evaluacion/auditar_f1.py` y el dictamen `coordinacion/solicitudes/claude-20261205-certificacion-t1d.md`.
- **Integrados:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1`, `P-S1`, `F2-T1b-D`.
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase actual:** `F2` (`0 USD`, sin GPU, producción intacta).

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F2-T1d-D (`F2`) — DEFECTO BLOQUEANTE CORREGIDO, REPRODUCIBILIDAD VERIFICADA Y LISTO PARA K3 EXACTO / K2:**
   - Corregido `fabrica/datos/t1d-desconocidos/preparar_desconocidos_t1d.py` para usar `reproducir_f1.caja_px` y el orden oficial `im_raw.crop(caja).convert("RGB").save(..., format="PNG", icc_profile=None, optimize=False)` en lugar de `floor`/`ceil`.
   - Ejecutado `--reconstruir-manifiesto` sobre las mismas `4 800` filas (`0` originales en disco, únicamente `open-images-dataset.s3.amazonaws.com`):
     - **`4 800` recortes conservados** (`0` descartes por `< 8 px` con `reproducir_f1.caja_px`), **`4 459` `sha256` actualizados** (incluyendo `0a41dd4e931ebad0#0` en `(0, 117, 601, 1023)` → `601×906`).
     - Mismas imágenes, cajas, `id`, `dhash`, `sha256_original`, familias (`100 / 44 / 42` MIDs disjuntos; `3 400 / 700 / 700` recortes) y atribuciones (`39923eaf…`).
     - **`auditar_f1.auditar` individual en verde (`ok: true`, `0` errores)**; `0` imágenes y `0` autores compartidos con `registro-t1b`.
     - **Consumo reconstrucción:** `1 522 528 742 B` HTTP (`1,418 GB <= 20 GB`), `878,87 s` CPU (`0,244 h <= 4 h`), `845,22 s` reloj, RSS máx. `276,38 MB`.
   - `fabrica/datos/t1d-desconocidos/humo.py` ampliado con verificación bit a bit usando `fabrica/entrenamiento/laboratorio/reconstruir_recortes.reconstruir_imagen` (`5/5` pruebas, `0` fallos).
   - Actualizado `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md`.

## Siguiente acción exacta

1. Esperar repetición de K3 exacto, K2 vectorial y certificación final de `F2-T1d-D` por Claude Code.

## Listo para integrar

- *(commit actual)* · **F2-T1d-D corregida con `reproducir_f1.caja_px`:** `fabrica/datos/t1d-desconocidos/manifiesto-t1d-desconocidos.jsonl` (`4 800` filas, SHA-256 `47b3e393…`), `atribuciones-t1d-desconocidos.jsonl` (`39923eaf…`), `auditoria-sin-huellas.json` (individual `ok: true`), `descartes.json`, `resumen-volumen.json`, `preparar_desconocidos_t1d.py`, `humo.py` (`5/5` OK incluyendo `reconstruir_recortes.reconstruir_imagen`), `receta.json`, `requirements.txt`, `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md` y `coordinacion/estado/antigravity.md`.
