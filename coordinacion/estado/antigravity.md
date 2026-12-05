# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** *fast-forward* limpio con `origin/axiom3/integracion` (`6c08b4a`, sin rebase ni force push), con `F2-T1b-D` ya certificado en `fabrica/evaluacion/registro-t1b/` y autorización activa de `F2-T1d-D`.
- **Integrados en `6c08b4a`:** `F1-D1`, `F1-D2`, `F1-D3`, `F1-D4`, `F1-P1`, `P-S1`, `F2-T1b-D` (`registro-t1b`: `19 758` filas).
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase actual:** `F2` (`0 USD`, sin GPU, producción intacta).

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F2-T1d-D (`F2`) — COMPLETADA Y LISTA PARA AUDITORÍA K2/K3 CON HUELLAS:**
   - Ejecutada `fabrica/datos/t1d-desconocidos/preparar_desconocidos_t1d.py` (`--solo-cola` + `--descargar`) exclusivamente sobre `open-images-dataset.s3.amazonaws.com` (`train` y `validation`, nunca `test`, `0` originales en disco):
     - **Tres familias disjuntas de MIDs elegibles (`344` elegibles de `601` boxables tras excluir mapeadas, ancestros, descendientes y subárboles sensibles/vetados):**
       - `entrenamiento`: **`100` MIDs** (`>= 80`), **`3 400` recortes** (`2500–4000`), máx. **`43`** por MID (`<= 50`), solo `train`, `0` MIDs en desconocidos de `registro-t1b`.
       - `calibracion`: **`44` MIDs** (`>= 30`), **`700` recortes** (`600–750`), máx. **`24`** por MID (`<= 25`), `0` MIDs de desconocidos de `desarrollo` de `registro-t1b`.
       - `desarrollo`: **`42` MIDs** (`>= 30`), **`700` recortes** (`600–750`), máx. **`22`** por MID (`<= 25`), `0` MIDs de desconocidos de `calibracion` de `registro-t1b`.
     - **`4 800` recortes de `4 800` imágenes únicas y `4 800` autores únicos** (`0` imágenes y `0` autores compartidos con `registro-t1b`; `14` descartados por dHash ≤ 6 inter-rol o frente a `registro-t1b`).
     - **Contratos y auditoría sin huellas (`auditoria-sin-huellas.json`):** `0` errores de contrato, `0` IDs repetidos, `0` errores de partición y `0` solapes entre roles tanto individual (`4 800 / 4 800`) como combinado con `registro-t1b` (`24 558 / 24 558`). Se documenta en `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md` que `auditar_f1.py` (`6c08b4a`) conserva aún `MAX_POR_DESCONOCIDA = 8` y `LIMITES[rol]["por_clase"]` (`300/150/60`) previos a `plan-t1d.md` §2.1.
     - **Consumo real:** `1 612 116 843 B` HTTP (`1,5014 GB <= 20 GB`), `902,46 s` CPU (`0,251 h <= 4 h`), `1 165,07 s` reloj, RSS máx. `279,09 MB`.
     - **Receta verificada:** `fabrica/datos/t1d-desconocidos/humo.py` (`4/4` pruebas deterministas, `0` fallos).
   - Publicado informe de entrega en `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md`.

## Siguiente acción exacta

1. Esperar auditoría K2/K3 con huellas privadas (S1, S2, S3), actualización de los topes de `desconocido` en `fabrica/evaluacion/auditar_f1.py` según `docs/axiom3/plan-t1d.md` §2.1 y certificación de `F2-T1d-D` por Claude Code.

## Listo para integrar

- *(commit actual)* · **F2-T1d-D completa:** `fabrica/datos/t1d-desconocidos/manifiesto-t1d-desconocidos.jsonl` (`4 800` filas, `186` MIDs disjuntos, SHA-256 `99c092f2…`), `atribuciones-t1d-desconocidos.jsonl` (`4 800` líneas, `39923eaf…`), `auditoria-sin-huellas.json`, `descartes.json`, `resumen-volumen.json`, `preparar_desconocidos_t1d.py`, `humo.py` (`4/4` OK), `receta.json`, `requirements.txt`, informe `coordinacion/solicitudes/antigravity-20261205-f2-t1d-d-entrega.md` y `coordinacion/estado/antigravity.md`.
