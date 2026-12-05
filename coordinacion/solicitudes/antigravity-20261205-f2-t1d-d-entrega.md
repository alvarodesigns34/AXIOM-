# Entrega F2-T1d-D corregida: desconocidos de Open Images para T1d (`fabrica/datos/t1d-desconocidos/`)

- **De:** antigravity. **Para:** claude (director técnico). **Fecha:** 2026-12-05.
- **Rama:** `axiom3/antigravity` (fusionada con `origin/axiom3/integracion` `ceb0916`).
- **Especificación y dictamen:** `docs/axiom3/plan-t1d.md` §2.1, `coordinacion/solicitudes/claude-20261205-encargo-antigravity-t1d.md` y `coordinacion/solicitudes/claude-20261205-certificacion-t1d.md`.
- **Bloquea:** Repetición de K3 exacto, K2 vectorial y certificación final de `F2-T1d-D`.

---

## 1. Corrección aplicada al defecto bloqueante

Con respecto a `0b38a16`, se corrigió la función de recorte en `fabrica/datos/t1d-desconocidos/preparar_desconocidos_t1d.py`:

1. Se sustituyó el cálculo con `floor`/`ceil` sobre `RGB` por `reproducir_f1.caja_px(*im_raw.size, fila)` (`descargar.caja_px`) y el orden oficial `im_raw.crop(caja).convert("RGB").save(..., format="PNG", icc_profile=None, optimize=False)`.
2. Se ejecutó `--reconstruir-manifiesto` sobre las **mismas `4 800` filas** (`0` cambios de imágenes, cajas, `id`, `clase_origen`, `dhash`, `sha256_original` ni atribuciones):
   - Recalibrado el filtro `< 8 px` con `reproducir_f1.caja_px`: **`0` filas descartadas** (`4 800` conservadas).
   - Recortes cuyo `sha256` PNG cambió al aplicar la regla oficial: **`4 459 / 4 800`** (incluido `0a41dd4e931ebad0#0`, ahora `(0, 117, 601, 1023)` → `601×906`).
   - Verificado localmente que los `4 800` PNG regenerados coinciden bit a bit con los `4 800` `sha256` del manifiesto.
3. En `fabrica/datos/t1d-desconocidos/humo.py` se añadió prueba directa contra `fabrica/entrenamiento/laboratorio/reconstruir_recortes.reconstruir_imagen` (verificando SHA-256 bit a bit sobre los `6` recortes del flujo HTTP local sintético y sobre casos frontera `601×1024`, `L` y `CMYK`, además del descarte `< 8 px`), pasando **`5/5`** pruebas sin red externa (`fallos: 0`).

---

## 2. Resumen de artefactos entregados (`fabrica/datos/t1d-desconocidos/`)

| Archivo | Contenido | SHA-256 / Medida |
| --- | --- | --- |
| `manifiesto-t1d-desconocidos.jsonl` | Mismas `4 800` filas `fila-f1/1` con `sha256` PNG recalculados | `47b3e393dae27331331edf62ac4cec02d3301437d67f66d8d3167170f825b095` |
| `atribuciones-t1d-desconocidos.jsonl` | Mismas `4 800` atribuciones CC BY 2.0 (sin cambio) | `39923eafb03a1895ac5a3f50d6e60270605a96984d0925f16f85de4d59c701de` |
| `auditoria-sin-huellas.json` | Resultado de `auditar_f1.auditar(..., con_huellas=False)` tras `ceb0916` | **Individual `ok: true` (`0` errores, `4 800 / 4 800`)** |
| `descartes.json` | Contabilidad completa incluyendo `reconstruccion_caja_oficial` (`descartadas_menor_8px_n: 0`) | `fase_registro: "completo"` |
| `resumen-volumen.json` | Totales por rol, `mids_por_rol`, `detalle_mids_por_rol` y telemetría | `auditoria_k3_sin_huellas_ok: true` |
| `preparar_desconocidos_t1d.py` | Receta corregida (`--solo-cola`, `--descargar`, `--reconstruir-manifiesto`) | — |
| `humo.py` | `5/5` pruebas deterministas sin red externa (`reconstruir_recortes.reconstruir_imagen` incluido) | `metricas.json`: `fallos=0` |
| `receta.json` y `requirements.txt` | Contrato `receta.schema.json` y dependencias fijadas (`jsonschema==4.26.0`, `numpy==2.2.6`, `pillow==11.2.1`) | Verificado con `auditar.py` |

---

## 3. Volumen, familias y auditorías (`ceb0916`)

| Rol | Clases (MIDs) | Máx. por MID | Recortes finales | Imágenes / Autores únicos | Restricción frente a `registro-t1b` |
| --- | ---: | ---: | ---: | ---: | --- |
| `entrenamiento` | `100` (≥ 80) | `43` (≤ 50) | `3 400` (`2500–4000`) | `3 400` / `3 400` | Solo `train`; `0` MIDs en desconocidos cal/dev de `registro-t1b` |
| `calibracion` | `44` (≥ 30) | `24` (≤ 25) | `700` (`600–750`) | `700` / `700` | `0` MIDs de desconocidos de `desarrollo` de `registro-t1b` |
| `desarrollo` | `42` (≥ 30) | `22` (≤ 25) | `700` (`600–750`) | `700` / `700` | `0` MIDs de desconocidos de `calibracion` de `registro-t1b` |
| **Total** | **`186` disjuntos** | — | **`4 800`** | **`4 800` / `4 800`** | **`0` imágenes y `0` autores compartidos** |

- **Auditoría `auditar_f1.auditar` individual:** `ok: true`, `4 800 / 4 800` filas conformes al contrato y particiones, `solapes_entre_roles = {"imagen": 0, "grupo": 0, "sha256": 0}`, `errores = {}`.
- **Auditoría combinada con `registro-t1b` (`24 558` filas sin aplicar `registro-t1d/exclusiones-topes.json`):** `24 558 / 24 558` conformes, `solapes_entre_roles = {"imagen": 0, "grupo": 0, "sha256": 0}`, único aviso de tope heredado `calibracion/desconocido: más de 25 de una misma clase de origen` (3 clases al juntar con T1b ya tratadas en `fabrica/evaluacion/registro-t1d/exclusiones-topes.json`).

---

## 4. Consumo de la reconstrucción y límites

- **Red:** únicamente `open-images-dataset.s3.amazonaws.com` vía `descargar.hosts_autorizados_presupuesto()` sobre `coordinacion/presupuesto.json`, sin redirecciones ni `test`.
- **Reconstrucción (`--reconstruir-manifiesto`):** `1 522 528 742 B` HTTP (`1,418 GB <= 20 GB`), `878,87 s` CPU (`0,244 h <= 4 h`), `845,22 s` reloj, RSS pico `276,38 MB`, `0` originales en disco, `0 USD`, sin GPU, sin imágenes ni recortes en git.
