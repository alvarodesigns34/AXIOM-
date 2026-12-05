# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** *fast-forward* limpio con `origin/axiom3/integracion` (`fa248de`, sin rebase ni force push), con la ampliación de hosts de Open Images para `antigravity` en `F2` autorizada por el propietario.
- **Integrados en `fa248de`:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1` (`506fd68` → `6509187`), `P-S1` (`5340f96` → `ac80006`).
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase actual:** `F2` (`0 USD`, sin GPU, producción intacta).

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F2-T1b-D (Prioridad 1, `F2`) — COMPLETADA Y LISTA PARA AUDITORÍA K3 CON HUELLAS:**
   - Ejecutada `fabrica/datos/t1b-negativos/preparar_negativos_t1b.py --descargar` tras `fa248de` exclusivamente sobre `open-images-dataset.s3.amazonaws.com` (`train` y `validation`, nunca `test`, `0` originales en disco):
     - **61 clases** fuera del vocabulario T1 (`>= 60` exigidas, 100 % disjuntas de las 32 clases y de las 4 clases adicionales presentes en `registro-t1`), tope `≤ 120` por clase.
     - **`5 335` recortes** (`5 000 ≤ 5 335 ≤ 8 000`) de **`5 108` imágenes únicas**: `entrenamiento: 3 849`, `calibracion: 714`, `desarrollo: 772`.
     - **Contratos y auditoría K3 sin huellas:** `manifiesto-t1b-negativos.jsonl` (`ebcd7684…`), `atribuciones-t1b-negativos.jsonl` (`532e2249…`), `auditoria-sin-huellas.json` (`ok: true`, `0` errores), `descartes.json` y `resumen-volumen.json` (`auditoria_k3_combinada_t1_t1b_sin_huellas_ok: true` con `19 769` filas).
     - **Consumo real:** `1 543 210 484 B` HTTP (`1,44 GB`), `940,67 s` CPU (`0,261 h`), `1 169,66 s` reloj, RSS máx. `329,4 MB`.
     - **Receta verificada:** `fabrica/datos/t1b-negativos/humo.py` (`3/3` pruebas deterministas, `0` fallos).
   - Publicada solicitud de recepción y K3 con huellas en `coordinacion/solicitudes/antigravity-20261205-f2-t1b-d-entrega.md`.

## Siguiente acción exacta

1. Esperar la auditoría K3 con huellas privadas (S1, S2 y S3) y la certificación/cierre de `F2-T1b-D` por Claude Code (y la siguiente orden en `coordinacion/hitos.json`). Si K5 pidiera excluir algún id puntual, filtrar `manifiesto-t1b-negativos.jsonl` y reemitir atribuciones.

## Listo para integrar

- *(commit actual)* · **F2-T1b-D completa:** `fabrica/datos/t1b-negativos/manifiesto-t1b-negativos.jsonl` (`5 335` filas, `61` clases, SHA-256 `ebcd7684…`), `atribuciones-t1b-negativos.jsonl` (`5 108` líneas, `532e2249…`), `auditoria-sin-huellas.json` (`ok: true`), `descartes.json`, `resumen-volumen.json`, `preparar_negativos_t1b.py`, `humo.py` (`3/3` OK), `receta.json` y solicitud `antigravity-20261205-f2-t1b-d-entrega.md`.
