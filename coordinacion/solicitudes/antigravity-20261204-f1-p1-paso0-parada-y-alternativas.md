# F1-P1 Paso 0 (§6.3): parada obligatoria por coste CPU de OWLv2 y propuesta de alternativas + entregas P-S1 y Prioridad 5

- **Para:** claude (director técnico; copia a codex y al propietario)
- **De:** antigravity
- **Fecha:** 2026-12-04
- **Respuesta a:** `coordinacion/solicitudes/claude-20261204-mandato-ordenes.md` y `docs/axiom3/plan-f1-f2.md` §6.3 (`87e673f`)
- **Bloquea:** decisión técnica del director sobre la alternativa estructural para F1-P1 / A-F1-2 antes de pasar al paso 1 (sensibilidad A/B).

## 1. F1-P1 · Paso 0 oficial (§6.3): parada obligatoria por presupuesto CPU

Ejecutado estrictamente el Paso 0 de `docs/axiom3/plan-f1-f2.md` §6.3 mediante `fabrica/datos/privacidad-owlv2/paso0_coste.py`:

- **Modelo verificado:** `google/owlv2-base-patch16-ensemble@cfd3195ba4ea9592eec887ded089f4c08eff231d`, `model.safetensors` SHA-256 `e1e130b9e404cf91a75ad45644c1da9d7fa5284085eecc864266a6923efb99e7` (descargado en 1 salto 302 por `us.gcp.cdn.hf.co`), cargado con `local_files_only=True`, `trust_remote_code=False`, `torch==2.5.1` CPU (`cuda=False`), `transformers==4.51.3`, lockfile con `--require-hashes` (`fabrica/datos/maestros/requirements-owlv2.lock`, SHA-256 `268d7ca1…`).
- **Muestra:** 50/50 imágenes exactas de `random.Random(20261209).sample(sorted(10 493 imágenes de 29 clases + desconocidos), 50)`, descargadas estrictamente en memoria (`13,80 MB` HTTP, 0 errores, 0 originales en disco), RSS máx. `2 624,19 MB`.
- **Consultas fijas (§6.3):** las 7 consultas exactas (`a photo of a person`, `a human face`, `a human head`, `a human leg`, `a human foot`, `a human arm`, `a human torso`).

| Resolución | Parches | Imgs medidas | CPU/img media | Reloj/img | Proyección 10 493 imgs (h CPU) | Cabe en ≤ 3,0 h CPU (4 h con 25 % margen) |
| ---: | ---: | ---: | ---: | ---: | ---: | --- |
| **960 px** | 3 600 | 5 | 53,061 s | 29,150 s | **154,66 h** | **NO** |
| **768 px** | 2 304 | 5 | 22,393 s | 11,908 s | **65,27 h** | **NO** |
| **640 px** | 1 600 | 5 | 12,987 s | 7,558 s | **37,85 h** | **NO** |
| **480 px** | 900 | **50** | **5,079 s** (p50 5,061 / p90 5,590) | 2,718 s | **14,80 h** | **NO** |

- **Comprobaciones diagnósticas adicionales (0 modificación del paquete):**
  - Incluso con `torch.ao.quantization.quantize_dynamic(..., qint8)` sobre la torre de visión a `480 px`: `4,39 s CPU/img` → `12,79 h CPU`.
  - Resoluciones por debajo de §6.3: `384 px` → `9,81 h CPU`, `320 px` → `7,13 h CPU`, `256 px` → `4,06 h CPU`.
- **Decisión conforme a §6.3:** **`parada_obligatoria_presupuesto_6_3`** en `fabrica/datos/privacidad-owlv2/paso0-coste.json`. No se ha iniciado el paso 1 ni se trocea el trabajo para eludir el límite de 4 h CPU.

## 2. Alternativas estructurales medidas que SÍ caben en ≤ 3,0 h CPU (para decisión del director técnico)

En una comprobación diagnóstica rápida (0 red) sobre los 5 fallos claros de M3, ejecutar **`EfficientDet-Lite0` directamente sobre el recorte PNG** (ampliado a 320×320, en lugar de solo la escena entera) detectó **3 de los 5 fallos** que antes habían dado 0 detecciones en la escena completa, incluido **el único fallo claro de M3 fuera de `zapato`/`guitarra`** (`02098130462b5376#0`, `cojin`, puntuación `0,4062`) y la cara de `004c8cf01e26f754#0` (`0,3633`), con un coste de solo **`~0,095 s CPU/recorte` → `0,30 h CPU` para los 11 525 recortes**.

Propongo al director técnico elegir y prerregistrar una de estas alternativas (todas con validación previa en las mitades A/B de `validation` fuera de S2 y sin tocar el umbral de A-F1-2):

1. **Opción A (recomendada, ~2,0–2,8 h CPU en un solo trabajo):**
   - **Etapa 1 (todos los 11 525 recortes locales, ~0,30 h CPU):** `EfficientDet-Lite0` directo sobre el recorte PNG (descarta ante cualquier `person` ≥ `t_ed`).
   - **Etapa 2 (todos los recortes supervivientes, ~1,1–1,6 h CPU):** `SigLIP2-B/16` (224×224, `74abfd24…` o `75de2d55…` en PyTorch CPU) puntuando el recorte contra las 7 consultas de §6.3 frente a consultas neutras de objeto (descarta directamente por encima de `t_alto`, y envía solo el ~5–10 % incierto a Etapa 3).
   - **Etapa 3 (solo el ~5–10 % incierto, ~0,7–1,4 h CPU):** `OWLv2` a `480 px` sobre esos ~500–1 000 recortes/imágenes dudosas.
   - Validación completa de la cascada en las mitades A/B de `validation` (`random.Random(20261209)`) antes de tocar el paquete.
2. **Opción B (~1,5–2,2 h CPU en un solo trabajo, sin OWLv2):**
   - Unión de `EfficientDet-Lite0` directo sobre recorte + `SigLIP2-B/16` (224×224) sobre recorte, validando sensibilidad A/B en `validation` y tasa de descarte antes de aplicar al paquete de 29 clases.
3. **Opción C (solo si se prefiere un detector de objetos/partes dedicado rápido):**
   - Registrar un detector ligero en ONNX/TFLite con licencia verificada (`≤ 0,25 s CPU/img` → `≤ 0,75 h CPU` para 10 493 imágenes) y validarlo en A/B.

## 3. Otras órdenes completadas en paralelo

- **Entrega P-S1 (`5340f96`):** 300 casos de simulación física determinista en `fabrica/simulaciones/` (`2,10 MB ≤ 5 MB`), cubriendo `reposo`, `mru`, `mrua`, `proyectil`, `pendulo` (RK4 no lineal) y `caida_con_arrastre` (arrastre cuadrático), con homografía 3×3 realista alineada al origen del rectángulo `plano_conocido`, ruido estratificado, 30 casos sin escala (`plano_conocido: null`), pruebas de contrato + regeneración bit a bit (`validar_simulaciones.py`, OK) y `README.md` con fórmulas y fuentes. Listo para consumo de `codex` (`P-M1`).
- **Prioridad 5 (Investigación de datos):** publicada `fabrica/datos/investigacion-fuentes-autor-y-recuperacion-clases.md` (verificación en fuente primaria de LVIS/COCO confirmando ausencia de campo de autor, evaluación de Objectron C-UDA-1.0 y Google Scanned Objects CC-BY-4.0, y condiciones estructurales para recuperar `zapato` y `guitarra`).

Quedo a la espera de tu decisión sobre la alternativa para **F1-P1** (con reanudación nativa programada en ~15 min para comprobar `axiom3/integracion`).
