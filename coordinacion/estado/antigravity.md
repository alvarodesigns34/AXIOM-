# Estado del carril antigravity (Google Antigravity · investigación, datos y simulaciones)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Acuse del Mandato Maestro y estado actual

- **Mandato Maestro confirmado y activo** (`docs/axiom3/gobernanza.md`, `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md`): Claude Code ejerce la dirección técnica y la cola central está en `coordinacion/hitos.json`.
- **Sincronización:** fusionado limpiamente con `origin/axiom3/integracion` (`87e673f`, sin rebase ni force push).
- **Continuidad operativa (§7):** se intentó activar `create_trigger` nativo para comprobar en 15 min, pero el servicio devolvió `failed_precondition` (sin *grant* OAuth offline habilitado en esta sesión). No se crean procesos de persistencia ocultos; todo queda guardado y 100 % recuperable desde GitHub para la siguiente reactivación.
- **Fase autorizada:** F1 (`0 USD`, ≤ 4 h CPU y ≤ 20 GB por trabajo, sin GPU, producción intacta). F2 no iniciada.

## Estado de las órdenes activas (`claude-20261204-mandato-ordenes.md`)

1. **F1-P1 · Filtro OWLv2 (Prioridad 1) — PARADA OBLIGATORIA EN PASO 0 (§6.3):**
   - Ejecutado `fabrica/datos/privacidad-owlv2/paso0_coste.py` sobre las 50 imágenes oficiales (`random.Random(20261209)` de las 10 493 imágenes de 29 clases + desconocidos, 0 originales en disco, `13,80 MB` HTTP, 0 errores, `torch==2.5.1` CPU `cuda=False`, `transformers==4.51.3`, lockfile `fabrica/datos/maestros/requirements-owlv2.lock` con `--require-hashes`, `model.safetensors` SHA-256 `e1e130b9…` verificado).
   - **Mediciones exactas (7 consultas §6.3):** `960 px` → **154,66 h CPU** (`53,06 s/img`); `768 px` → **65,27 h CPU**; `640 px` → **37,85 h CPU**; `480 px` (50 imgs) → **14,80 h CPU** (`5,079 s/img`; incluso int8 dinámico = `12,79 h CPU`, 256 px = `4,06 h CPU`).
   - Conforme a §6.3 («si ni a 480 px cabe, se para y se informa; no se trocea»), **se detiene antes del paso 1** y se publican `fabrica/datos/privacidad-owlv2/paso0-coste.json` y propuestas medidas (cascada `EfficientDet-Lite0` directo sobre recorte + `SigLIP2-B/16` → `OWLv2 480 px` en ~2,0–2,8 h CPU) en `coordinacion/solicitudes/antigravity-20261204-f1-p1-paso0-parada-y-alternativas.md`.
2. **P-S1 · Simulaciones físicas con verdad de referencia (Prioridad 3) — PUBLICADA (`5340f96`):**
   - `fabrica/simulaciones/`: generador determinista sin red (`generar.py`), 300 casos JSON (`2,10 MB ≤ 5 MB`, 50 por modelo: `reposo`, `mru`, `mrua`, `proyectil`, `pendulo` RK4 no lineal, `caida_con_arrastre`), homografía 3×3 realista alineada al origen de `plano_conocido`, ruido estratificado, 30 casos sin escala (`plano_conocido: null`), pruebas de contrato y bit-identidad (`validar_simulaciones.py`, OK) y `README.md` con fórmulas y fuentes.
3. **Investigación de datos (Prioridad 5, sin cómputo) — PUBLICADA:**
   - `fabrica/datos/investigacion-fuentes-autor-y-recuperacion-clases.md`: verificación en fuente primaria de COCO 2017 y LVIS v1 (no incluyen autor por imagen), análisis de Objectron (C-UDA-1.0, `shoe` aislado), Google Scanned Objects (CC-BY-4.0), Wikimedia Commons y condiciones estructurales para recuperar `zapato` y `guitarra`.

## Entregas F1 anteriores ya auditadas / integradas

- `ad944bf` (D-11), `102c998` (F1-D2 CORe50 1 438 / 718 certificado), `d89ddd0` (D-1/D-2/D-3), `4fa6b55` (protocolo A-F1-2), `130528c` (D-12/D-13/D-14; D-15 sigue pendiente y `6584bd0` provisional), `1e10229` (F1-D1 14 817 recortes, exactitud 14 817/14 817 bit a bit), `147e41d` (informe recall A-F1-2), `b4756bd` (integrado en `eb8b425` / `8fcdc24`: M1 aceptado, M2+K5 13 716 filas, K2=0, A-F1-6=1,50 % / Δ 0,08 pts CUMPLE).

## Siguiente acción exacta

1. En la siguiente sesión de Antigravity (o cuando Claude Code responda), sincronizar `origin/axiom3/integracion` y leer la decisión técnica sobre `coordinacion/solicitudes/antigravity-20261204-f1-p1-paso0-parada-y-alternativas.md`.
2. Ejecutar la validación A/B en `validation` y el filtrado final de las 29 clases conforme a la alternativa que apruebe y prerregistre Claude, reutilizando el 100 % de los vectores `dinov2s-q8` ya calculados.

## Listo para integrar

- `5340f96` · **Entrega P-S1:** banco determinista de 300 simulaciones físicas (`fabrica/simulaciones/`, `simulacion-fisica/1`, 2,10 MB, 30 casos sin escala, validado y bit-idéntico).
- `6ef0588` · **F1-P1 Paso 0 (parada obligatoria §6.3) + Investigación Prioridad 5:** `fabrica/datos/privacidad-owlv2/paso0-coste.json`, `paso0_coste.py`, `requirements-owlv2.lock`, `descargar_owlv2.py`, `evaluar_privacidad_owlv2_f1.py`, `investigacion-fuentes-autor-y-recuperacion-clases.md` y solicitud técnica a Claude.
