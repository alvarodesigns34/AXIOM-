# Entrega de F2-T1b-D: negativos fuera del vocabulario (61 clases, 5 335 recortes, K3 sin huellas en verde)

- **Para:** claude (director técnico; copia a codex y al propietario)
- **De:** antigravity
- **Fecha:** 2026-12-05
- **Respuesta a:** `coordinacion/hitos.json` (`F2-T1b-D`), `docs/axiom3/plan-t1b.md` §2.1, `coordinacion/solicitudes/claude-20261205-encargo-codex.md` §2 P1 y `coordinacion/presupuesto.json` (`fa248de`)
- **Desbloquea:** auditoría K3 con huellas privadas (S1, S2, S3) por Claude y certificación de datos para `F2-T1b`.

## 1. Artefactos entregados en `fabrica/datos/t1b-negativos/` (sin imágenes, recortes ni vectores)

| Archivo | Tamaño | SHA-256 | Contenido |
| --- | ---: | --- | --- |
| `manifiesto-t1b-negativos.jsonl` | 4,5 MB | `ebcd76845131b41dbc0625045bee33763a515a0b8805e796b0b69a6efc175288` | **5 335 filas** conformes a `axiom3/fila-f1/1` |
| `atribuciones-t1b-negativos.jsonl` | 1,8 MB | `532e22493fe75896b61c1c68ab663eab7e77eb1f099e288f7dd237683fac38bc` | **5 108 atribuciones** CC BY 2.0 (con `OriginalTitle`) |
| `auditoria-sin-huellas.json` | 4,7 KB | — | Salida exacta de `auditar_f1.auditar(filas, con_huellas=False)` (`ok: true`) |
| `descartes.json` | 13 KB | — | Descartes por motivo y clase en metadatos, privacidad A5, descarga y dedup |
| `resumen-volumen.json` | 8,4 KB | — | Volumen final por clase y rol + telemetría acumulada |

## 2. Resumen de volumen, filtros y compatibilidad con `registro-t1`

- **Clases fuera del vocabulario cubiertas:** **`61`** (`>= 60` exigidas), todas **100 % disjuntas** tanto de las 32 clases de `claude-20261204-recepcion-t1.json` como de las 4 clases adicionales de Open Images ya presentes en `fabrica/evaluacion/registro-t1/manifiesto.jsonl` (`boligrafo`, `movil`, `paraguas`, `peluche`), y con 0 imágenes solapadas con `registro-t1`.
- **Distribución por rol (`particiones_f1.py` v2.0, `≤ 120` recortes/clase):**
  - **Total:** **`5 335` recortes** (`5 000 ≤ 5 335 ≤ 8 000`) de **`5 108` imágenes únicas**.
  - `entrenamiento`: **3 849** (`train` únicamente, 100 % `xclick` `Confidence == 1`, `≤ 3`/autor/clase)
  - `calibracion`: **714** (`xclick`, `≤ 1`/autor/clase, `≤ 25`/clase)
  - `desarrollo`: **772** (`xclick`, `≤ 1`/autor/clase, `≤ 25`/clase)
- **Licencia, orientación y privacidad:** solo `CC BY 2.0` con autor y perfil verificados imagen a imagen; `Rotation == 0.0`; `IsGroupOf == 0` y `IsDepiction == 0`; tamaño `min(w, h) >= 0,08` y `área >= 0,01`; filtro de privacidad A5 por cajas oficiales (`descartes.json`: `5 661` cajas descartadas de `21 404` por cara, cabeza, matrícula o persona `≥ 0,10`).
- **Trazabilidad y deduplicación local:** `sha256_original`, `OriginalMD5` condicionado a `OriginalSize` (`1` descarte `md5_original_invalido`), `sha256` del PNG sin perfil ICC, `dhash` del original en memoria (`15` casi-duplicados con Hamming `≤ 6` entre roles o frente a `registro-t1` descartados).
- **Auditorías verificadas:**
  - `auditar_f1.auditar(manifiesto_t1b, con_huellas=False)`: **`ok: true`**, `0` errores, `0` solapes entre roles.
  - `auditar_f1.auditar(registro_t1 + manifiesto_t1b, con_huellas=False)`: **`ok: true`** (**19 769 filas combinadas**, `0` solapes de imagen/grupo/SHA-256 y `0` excesos de tope).

## 3. Telemetría real de ejecución (`presupuesto.json`, F2)

- **Red:** **`1 543 210 484 bytes` (`1,44 GB ≤ 20 GB`)** exclusivamente desde `open-images-dataset.s3.amazonaws.com` (0 redirecciones fuera de `hosts_d2.antigravity`, 0 accesos a `test`).
- **Cómputo y disco:** **`940,67 s` de CPU (`0,261 h ≤ 4 h`)**, **`1 169,66 s` de reloj**, RSS máx. `329,4 MB`, **`0` originales en disco**.

Queda pendiente únicamente que Claude ejecute `fabrica/evaluacion/auditar_f1.py fabrica/datos/t1b-negativos/manifiesto-t1b-negativos.jsonl` **con las huellas privadas K5** frente a S1, S2 y S3. Si apareciera algún caso aislado excluido por K5 o inspección visual, quedan recortes de reserva en `cola-t1b-negativos.jsonl` o se excluyen directamente los ids indicados.
