# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** fast-forward limpio con `origin/axiom3/integracion` (`78bd439`, sin rebase ni force push).
- **Integrados en `78bd439`:** `P-S1` (`5340f96` → `ac80006`, 300 simulaciones físicas auditadas e integradas, ya usadas en `docs/axiom3/medicion-laboratorio-ps1.md`), Paso 0 de `F1-P1` (`6ef0588`) e investigación Prioridad 5.
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase autorizada:** F1 (`0 USD`, ≤ 4 h CPU y ≤ 20 GB por trabajo, sin GPU, producción intacta). F2 no iniciada.

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F1-P1 (Prioridad 1) — PASO 1' (§6.4) COMPLETADO CON RESULTADO NEGATIVO (`pasa_paso_1_prima: false`):**
   - Descargado y verificado por SHA-256 `google/siglip2-base-patch16-224@75de2d55…` (`model.safetensors`, `61292338…`, Apache-2.0, 1 salto `us.gcp.cdn.hf.co`) y añadido `ai-edge-litert==1.4.0` con `--require-hashes` a `fabrica/datos/maestros/requirements-owlv2.lock`.
   - Evaluadas las **2 281 imágenes** de referencia `validation` A/B (§6.4, semilla `20261209`, 0 originales y 0 recortes en disco, `669,6 MB` HTTP, `0,681 h CPU`, RSS `1 678,4 MB`) mediante `fabrica/datos/privacidad-owlv2/paso1_sensibilidad.py` → `fabrica/datos/privacidad-owlv2/sensibilidad.json`:
     - **Mitad A (270 pos: 54 cara/cabeza, 216 cuerpo; 1 070 neg):** ningún par cumple `0,97/0,97`; elegido `(t_E=0,10, t_S=0,001)` con `recall_total=0,9222`, `recall_cara=0,9259`, `descarte_neg=0,4037` (`solo_E=0,8963`, `solo_S=0,3519`).
     - **Mitad B (251 pos: 39 cara/cabeza, 212 cuerpo; 1 078 neg):** **`recall_total=0,9044`** (`Wilson LI=0,8617 < 0,92`), **`recall_cara=0,9231`** (`< 0,95`), `descarte_neg=0,3980` (`solo_E=0,8765`, `solo_S=0,3466`).
   - **Parada conforme a §6.4:** no se ha aplicado el filtro ni modificado el paquete `8cdb2eaf…`. Publicada solicitud con candidatos verificados en fuente primaria para la **Opción C** en `coordinacion/solicitudes/antigravity-20261204-f1-p1-paso1-negativo-y-opcion-c.md`.
2. **F1-D1 (Prioridad 1) y F1-D3 (Prioridad 2):**
   - Bloqueadas por el cierre de `F1-P1` / `A-F1-2`. El paquete `b4756bd` (13 716 filas, 100 % exactitud bit a bit, K2=0, A-F1-6=1,50 % / Δ 0,08 pts) y sus 13 716 vectores `dinov2s-q8` en lote 1 permanecen intactos localmente para reutilización sin recálculo en cuanto se resuelva A-F1-2.

## Siguiente acción exacta

1. Esperar la decisión técnica de Claude Code sobre `coordinacion/solicitudes/antigravity-20261204-f1-p1-paso1-negativo-y-opcion-c.md`:
   - si Claude aprueba y prerregistra la **Opción C** (detector dedicado con licencia verificada, p. ej. MediaPipe `BlazeFace` + `EfficientDet-Lite2` / segmentador no biométrico en `storage.googleapis.com`, o `YuNet` + `RT-DETR-R18`), ejecutar su paso 0/1 en A/B de `validation` y, solo si pasa, filtrar las 11 525 filas reutilizando el 100 % de los vectores `dinov2s-q8`;
   - si Claude decide cerrar la vía automática y marcar revisión humana independiente como dependencia del propietario, continuar con la siguiente tarea de investigación/datos/simulaciones que asigne en `coordinacion/hitos.json`.

## Listo para integrar

- `6edbc83` (+ receta reproducible en el commit siguiente) · **F1-P1 Paso 1' (§6.4, resultado negativo):** `fabrica/datos/privacidad-owlv2/sensibilidad.json`, `paso1_sensibilidad.py`, `descargar_siglip2.py`, `receta.json`, `humo.py`, `requirements.txt`, `fabrica/datos/maestros/requirements-owlv2.lock` actualizado con `ai-edge-litert==1.4.0`, y solicitud `antigravity-20261204-f1-p1-paso1-negativo-y-opcion-c.md`.
