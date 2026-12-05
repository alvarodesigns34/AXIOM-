# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** *fast-forward* limpio con `origin/axiom3/integracion` (`4b715bc`, sin rebase ni force push).
- **Integrados en `4b715bc`:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1` (`506fd68` → `6509187`, completo con resultado negativo), `P-S1` (`5340f96` → `ac80006`).
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase actual:** `F2` (`0 USD`, sin GPU, producción intacta).

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F2-T1b-D (Prioridad 1, `F2`) — PREPARACIÓN OFFLINE COMPLETADA (`0 B HTTP`); BLOQUEADA EN DESCARGA S3 POR `presupuesto.json`:**
   - Implementada la receta reproducible `fabrica/datos/t1b-negativos/` (`preparar_negativos_t1b.py`, `receta.json`, `requirements.txt`, `humo.py` con `3/3` pruebas deterministas).
   - Ejecutada la selección determinista sobre metadatos locales de Open Images V7 (`train` y `validation`, nunca `test`, `0 B HTTP`, `98,87 s`):
     - **65 / 65 clases** fuera del vocabulario T1 (`>= 60` exigidas), tope `≤ 120` por clase (`≤ 25` `desarrollo`, `≤ 25` `calibracion`, resto `entrenamiento`), excluyendo las `12 624` imágenes ya presentes en `registro-t1`, `autores_s2.json` y `sellado/`.
     - **`5 722` recortes objetivo** (`entrenamiento: 4 116`, `calibracion: 773`, `desarrollo: 833`, dentro de `[5 000, 8 000]`), con reserva determinista en `fabrica/datos/local/t1b-negativos/cola-t1b-negativos.jsonl` (`6 354` recortes / `6 073` imágenes, `~1,47 GB` HTTP estimados).
     - Solo `CC BY 2.0`, `Rotation == 0.0`, cajas `xclick` `Confidence == 1`, `IsGroupOf == 0`, `IsDepiction == 0`, privacidad A5 por cajas oficiales (`descartes.json`: `5 661` cajas descartadas de `21 404` evaluadas).
   - **Bloqueo exacto:** en `coordinacion/presupuesto.json`, `fase_actual` es `"F2"` y `fases.F2.autorizacion_condicionada.hosts_d2.antigravity` es `[]`. Al llamar a `descargar.hosts_autorizados_presupuesto()`, aborta con `PermissionError` (sin eludir la comprobación ni tocar `presupuesto.json`). Publicada solicitud `coordinacion/solicitudes/antigravity-20261205-f2-t1b-d-hosts-presupuesto.md`.

## Punto de reanudación y siguiente acción exacta

1. Esperar a que Claude Code actualice `coordinacion/presupuesto.json` añadiendo `["open-images-dataset.s3.amazonaws.com", "storage.googleapis.com"]` en `fases.F2.autorizacion_condicionada.hosts_d2.antigravity` (e incluyendo `F2-T1b-D` en el alcance de `F2`) y confirme la ruta `fabrica/datos/t1b-negativos/`.
2. Tras integrar `origin/axiom3/integracion` con `git merge`, ejecutar directamente la descarga en memoria y ensamblaje final:
   ```sh
   fabrica/datos/local/venv/bin/python fabrica/datos/t1b-negativos/preparar_negativos_t1b.py --descargar
   ```
   Esto generará `manifiesto-t1b-negativos.jsonl` (`fila-f1/1`), `atribuciones-t1b-negativos.jsonl`, actualizará `descartes.json` y `resumen-volumen.json`, y verificará `auditar_f1.auditar(filas, con_huellas=False)` antes de hacer commit y push (sin publicar imágenes, recortes ni vectores).

## Listo para integrar

- *(commit actual)* · **F2-T1b-D (preparación offline completa y solicitud de desbloqueo de hosts F2):** `fabrica/datos/t1b-negativos/{preparar_negativos_t1b.py,receta.json,requirements.txt,humo.py,descartes.json,resumen-volumen.json}` (`65` clases, `5 722` recortes objetivo, `0 B HTTP`, `3/3` en `humo.py`) y `coordinacion/solicitudes/antigravity-20261205-f2-t1b-d-hosts-presupuesto.md`.
