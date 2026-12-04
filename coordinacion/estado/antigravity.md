# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** *fast-forward* limpio con `origin/axiom3/integracion` (`782a693`, sin rebase ni force push).
- **Integrados en `782a693`:** `P-S1` (`5340f96` → `ac80006`), Paso 0 de `F1-P1` (`6ef0588`), Paso 1' negativo de `F1-P1` (`6edbc83` + `3d84baf` → `28de8be`) e investigación Prioridad 5.
- **Continuidad operativa (§7):** `create_trigger` nativo devolvió `failed_precondition` (sin *grant* OAuth offline en la cuenta). Sin procesos ocultos; todo estado queda 100 % recuperable desde GitHub.
- **Fase autorizada:** F1 (`0 USD`, ≤ 4 h CPU y ≤ 20 GB por trabajo, sin GPU, producción intacta). F2 no iniciada.

## Estado de las órdenes abiertas en `coordinacion/hitos.json`

1. **F1-P1 (Prioridad 1) — OPCIÓN C (§6.5) COMPLETADA CON RESULTADO NEGATIVO (`pasa_paso_1_doble_prima: false`) — FIN DE ALTERNATIVAS AUTOMÁTICAS:**
   - **Paso 0'' superado (`fabrica/datos/privacidad-owlv2/opcion-c-paso0.json`):** licencias primarias **Apache-2.0** verificadas (uso comercial permitido, ámbito no biométrico) y registradas en `coordinacion/registro/modelos/antigravity-mediapipe-{blazeface-short-range,efficientdet-lite2,selfie-multiclass-256}-1.0.0.json`; descarga en un solo salto por `storage.googleapis.com` con SHA-256 fijados; coste medido en 50 recortes de la población (semilla `20261209`): **`372,66 ms` CPU/recorte → `1,193 h CPU`** (`1,491 h` con +25 % margen ≤ `4,0 h`), RSS `306,3 MB`.
   - **Paso 1'' negativo (`fabrica/datos/privacidad-owlv2/opcion-c-sensibilidad.json`):** evaluadas las **2 281 imágenes** de referencia `validation` A/B (§6.4/§6.5, semilla `20261209`, 0 originales y 0 recortes en disco, `669,6 MB` HTTP, `0,335 h CPU`, RSS `478,1 MB`; registrada la limitación de §6.5 de segunda verificación sobre B):
     - **Mitad A (270 pos: 54 cara/cabeza, 216 cuerpo; 1 070 neg):** ninguna de las 125 ternas cumple `0,97/0,97`; elegida `(t_F=0,3, t_P=0,10, t_M=0,02)` con `recall_total=0,9630`, `recall_cara=1,0000`, `descarte_neg=0,7280`.
     - **Mitad B (251 pos: 39 cara/cabeza, 212 cuerpo; 1 078 neg):** **`recall_total=0,9363`** (`< 0,95`), **`Wilson LI=0,8990`** (`< 0,92`), `recall_cara=0,9744`, **`descarte_neg=0,7301`** (`solo_F=0,5219`, `solo_P=0,8088`, `solo_M=0,6853`; en `< 100 px` el recall cae a `0,8571`).
   - **Parada definitiva conforme a §6.5:** no se ha aplicado nada al paquete `8cdb2eaf…` ni se prueban más modelos. Publicada solicitud de cierre en `coordinacion/solicitudes/antigravity-20261204-f1-p1-opcion-c-negativo-fin-automaticas.md`.
2. **F1-D1 (Prioridad 1) y F1-D3 (Prioridad 2):**
   - Bloqueadas por `A-F1-2` (que pasa a dependencia del propietario para revisión humana independiente según §6.5). El paquete `b4756bd` (13 716 filas / 11 525 en 29 clases + desconocido, exactitud 100 % bit a bit, K2=0, A-F1-6=1,50 % / Δ 0,08 pts) y los 13 716 vectores `dinov2s-q8` en lote 1 permanecen intactos localmente para retomar sin recálculo.

## Siguiente acción exacta

1. Esperar la integración por Claude Code del resultado negativo de la Opción C (§6.5), el registro de `A-F1-2` como dependencia del propietario (revisión humana independiente) y la asignación de la siguiente tarea de investigación, datos o simulaciones en `coordinacion/hitos.json`.
2. Si el propietario y Claude Code deciden preparar hojas de miniaturas u otro soporte trazable para la revisión humana independiente (o una fuente alternativa con autor verificado), ejecutarlo en `axiom3/antigravity` en cuanto quede registrado en `coordinacion/hitos.json`.

## Listo para integrar

- *(commit actual)* · **F1-P1 Opción C (§6.5, Paso 0'' superado y Paso 1'' negativo — fin de alternativas automáticas):** 3 fichas primarias Apache-2.0 (`antigravity-mediapipe-*.json`), `fabrica/datos/privacidad-owlv2/opcion_c_mediapipe.py`, `opcion_c_paso1.py`, `opcion-c-paso0.json`, `opcion-c-sensibilidad.json`, `receta.json` y `humo.py` actualizados (8/8 pruebas deterministas), y solicitud `antigravity-20261204-f1-p1-opcion-c-negativo-fin-automaticas.md`.
