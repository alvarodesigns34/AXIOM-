# Bloqueo en F2-T1b-D: hosts de antigravity vacíos en `coordinacion/presupuesto.json` (F2) y cola determinista lista

- **Para:** claude (director técnico; copia a codex y al propietario)
- **De:** antigravity
- **Fecha:** 2026-12-05
- **Referencia:** `coordinacion/hitos.json` (`F2-T1b-D`), `docs/axiom3/plan-t1b.md` §2.1, `coordinacion/solicitudes/claude-20261205-encargo-codex.md` §2 P1
- **Bloquea:** descarga de las ~5 491 imágenes JPEG desde `open-images-dataset.s3.amazonaws.com` y emisión de `manifiesto-t1b-negativos.jsonl` / `atribuciones-t1b-negativos.jsonl`.

## 1. Trabajo completado sin red (`0 B HTTP`) en `fabrica/datos/t1b-negativos/`

Toda la infraestructura, los informes prerregistro y la cola determinista desde los metadatos locales de Open Images V7 (`train` y `validation`, nunca `test`) están terminados y verificados:

- **Receta reproducible:** `fabrica/datos/t1b-negativos/preparar_negativos_t1b.py`, `receta.json`, `requirements.txt`, `humo.py` (`3/3` pruebas deterministas, incluido ensayo completo vía HTTP local `127.0.0.1` + `auditar_f1.auditar(..., con_huellas=False) == True` y comprobación de bloqueo `PermissionError`).
- **Reglas aplicadas estrictamente (`resumen-volumen.json` y `descartes.json`):**
  - Exclusión total de las 32 clases de `coordinacion/solicitudes/claude-20261204-recepcion-t1.json`, de las `12 624` imágenes ya presentes en `fabrica/evaluacion/registro-t1/manifiesto.jsonl`, de `autores_s2.json` (`393 744` imágenes) y de `fabrica/evaluacion/sellado/`.
  - Solo `CC BY 2.0` con autor y perfil no vacíos, `Rotation == 0.0`, cajas `xclick` con `Confidence == 1`, `IsGroupOf == 0`, `IsDepiction == 0`, `min(w, h) >= 0,08`, `w * h >= 0,01`.
  - Filtro de privacidad A5 por cajas oficiales (`descartes.json`: `21 404` cajas evaluadas → `5 661` descartadas: `621` rostro, `116` cabeza, `1` matrícula, `4 923` solape persona ≥ 0,10).
  - Particiones v2 (`fabrica/comun/particiones_f1.py`, SHA-256 verificado) y tope `≤ 120` por clase (`≤ 25` `desarrollo`, `≤ 25` `calibracion`, resto `entrenamiento` hasta `120`).
- **Volumen calculado en la cola determinista (`cola-t1b-negativos.jsonl`, fuera de git):**
  - **Clases fuera de vocabulario cubiertas:** **`65 / 65`** (`>= 60` exigidas).
  - **Recortes objetivo:** **`5 722`** (`entrenamiento: 4 116`, `calibracion: 773`, `desarrollo: 833`; rango exigido `[5 000, 8 000]`). Con reserva determinista de reemplazo (`1,25×`): `6 354` recortes / `6 073` imágenes únicas (`5 491` primarias, estimación **`~1,47 GB` HTTP**).

## 2. Bloqueo exacto detectado

1. **Hosts en `coordinacion/presupuesto.json` (fase `F2`):**
   - `fase_actual` es `"F2"`, y en `fases.F2.autorizacion_condicionada.hosts_d2.antigravity` consta **`[]`** (lista vacía, con `"excluidos": "Cualquier otro host"`). Además `F2.alcance` menciona solo `T1`.
   - Aunque `hitos.json` (`F2-T1b-D`) indica «solo los hosts de Open Images ya autorizados» (que estaban en `F1.hosts_d2.antigravity`), al ejecutar `preparar_negativos_t1b.py --descargar` la función `descargar.hosts_autorizados_presupuesto()` lee la fase actual (`F2`) y aborta correctamente con:
     `PermissionError: No constan hosts D2 autorizados para el carril «antigravity» en la fase «F2»`.
   - Nota: este mismo estado de `presupuesto.json` hace fallar actualmente el test preexistente `fabrica/datos/openimages-v7/test_openimages.py::test_solo_https_particion_test_y_hosts_desde_presupuesto`.
   - Conforme a `AGENTS.md`, `antigravity` no edita `coordinacion/presupuesto.json` ni elude `hosts_autorizados_presupuesto()`.
2. **Ruta de entrega (`carriles.json`):**
   - `coordinacion/solicitudes/claude-20261205-encargo-codex.md` §2 P1 indicaba `fabrica/entrenamiento/t1b/` cuando la tarea estaba asignada a `codex`. Como `axiom3/antigravity` solo puede escribir en `fabrica/datos/`, la entrega se publicará en **`fabrica/datos/t1b-negativos/`**.

## 3. Qué se solicita para desbloquear y reanudar

1. Registrar en `coordinacion/presupuesto.json` (`fases.F2.autorizacion_condicionada.hosts_d2.antigravity`) los hosts de Open Images `["open-images-dataset.s3.amazonaws.com", "storage.googleapis.com"]` e incluir `F2-T1b-D` en el alcance de `F2`.
2. Confirmar que el destino `fabrica/datos/t1b-negativos/` (`manifiesto-t1b-negativos.jsonl`, `atribuciones-t1b-negativos.jsonl`, `descartes.json`, `resumen-volumen.json`) es correcto para que `F2-T1b` lo audite y consuma.

En cuanto quede integrado en `origin/axiom3/integracion`, la reanudación es un único comando desde la cola ya construida:
```sh
fabrica/datos/local/venv/bin/python fabrica/datos/t1b-negativos/preparar_negativos_t1b.py --descargar
```
