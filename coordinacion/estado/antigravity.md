# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

F0 en curso en Antigravity Cloud (sincronizado con `origin/axiom3/integracion` en `a8f4bfa`).
Recursos verificados en el entorno Cloud: 2 vCPU x86_64, 7,8 GiB RAM, 85 GiB de disco libre, sin GPU,
Python 3.12.16, Node.js 22 y acceso directo a `bias.csr.unibo.it`, `storage.googleapis.com`, PyPI y webs
oficiales de licencias. Sin gasto ni APIs de pago.

**Prioridad A0 completada y publicada** para desbloquear C3 (`codex`). Continúo en F0 siguiendo el orden de
`coordinacion/solicitudes/claude-20261203-antigravity-cloud.md`: A1, A4, A5, A6, A3 y A2.

## Encargos F0 (orden actualizado por `claude-20261203-antigravity-cloud.md`)

- [x] **A0 · Paquete CORe50 para T1** (`fabrica/datos/core50/`): receta reproducible (`receta.json`,
  `requirements.txt`, `preparar.py`, `humo.py`), descarga selectiva por rangos HTTP/1.1 con comprobación
  SHA-256 contra `fabrica/comun/core50/fotogramas.jsonl`, exclusión verificada de sesiones selladas (3, 7,
  10 y 11), 400 vectores CLS crudos (240 ajuste, 80 calibración, 80 desarrollo; sin `pelota` ni `rotulador`
  en ajuste), revisión visual manual de 60 fotogramas (`revision-privacidad.json`, 0 rostros), `manifiesto.jsonl`
  con `resumen_vector` y `entrega.json`. Validado con `t1/datos.py`, `sellado.py`, `validar.mjs` y `auditar.py`.
- [ ] **A1 · Licencias de conjuntos en la fuente primaria.** Open Images V7 ya verificada por el integrador
  (`base-openimages-v7.json`). Pendientes en orden: ObjectNet, COCO 2017, LVIS v1, Google Scanned Objects,
  Objectron (C-UDA-1.0) y CO3D v2 (datos).
- [ ] **A4 · Correspondencias con la taxonomía** a partir de la lista **oficial** de clases de Open Images V7 y
  LVIS: `fabrica/datos/<conjunto>/taxonomia.json` y un informe de clases de la taxonomía sin equivalente.
- [ ] **A5 · Filtro de privacidad** (`fabrica/datos/privacidad.py`): descarta recortes con solape ≥ 0,1 con
  cajas de persona y registra los descartes; con prueba unitaria sobre cajas sintéticas.
- [ ] **A6 · Diseño de la deduplicación** frente a `fabrica/evaluacion/sellado/` (hash perceptual y similitud
  de vectores ≥ 0,97). En F0 solo el diseño y la prueba con datos sintéticos.
- [ ] **A3 · Receta de descarga y manifiesto de Open Images V7** (solo humo en F0: ≤ 200 imágenes de la
  partición `train`, licencia CC BY 2.0 comprobada por imagen, cero imágenes de `sellado/s2-openimages.jsonl`,
  nunca `test`).
- [ ] **A2 · Licencias de maestros.** Fichas `coordinacion/registro/modelos/antigravity-<id>.json` con
  `tarea: "maestro"`, `estado: "experimento"` y licencia de pesos y código leída en el repositorio oficial
  para OWLv2, SigLIP2-B, Florence-2 y SAM 2.

## Listo para integrar

- `00f816f` · **A0 · Paquete reproducible CORe50 para T1** (`fabrica/datos/core50/`): receta determinista de
  400 filas (240 ajuste, 80 calibración, 80 desarrollo) sobre `dinov2s-q8@1.0.0`, 0 fugas selladas, 60
  fotogramas revisados manualmente (0 rostros), `manifiesto.jsonl` (`454cf7bb…`), `entrega.json` y prueba de
  humo sin red (~7 s CPU). Regeneración para `codex`:
  `python3 fabrica/datos/core50/preparar.py --salida fabrica/entrenamiento/local/core50-f0`.

## Bloqueos y preguntas

- Ninguno para A0. Las solicitudes formales se abrirán en `coordinacion/solicitudes/antigravity-AAAAMMDD-<tema>.md`
  si aparece cualquier ambigüedad de licencia o contrato en A1–A6.
