# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

Sin empezar. Fase autorizada: **F0** (preparación; nada de descargas masivas ni entrenamiento).

## Encargos F0 (asignados por el integrador el 2026-12-03)

- [ ] **A1 · Licencias de conjuntos en la fuente primaria.** Leer y registrar
  (`coordinacion/registro/datos/antigravity-<id>.json`): Open Images V7, COCO 2017, LVIS v1, Google Scanned
  Objects, ObjectNet, Objectron (términos C-UDA-1.0) y CO3D v2 (licencia de los datos, no del código). Copiar
  la URL exacta y la fecha; citar en `restricciones` las cláusulas que limiten entrenar, evaluar o
  redistribuir. Si algo no está claro, `"pendiente"` y una solicitud al integrador, nunca una suposición.
- [ ] **A2 · Licencias de maestros.** Igual para OWLv2, el punto de control exacto de SigLIP2-B, Florence-2 y
  SAM 2: fichas `coordinacion/registro/modelos/antigravity-<id>.json` con `tarea: "maestro"`,
  `estado: "experimento"` y la licencia de pesos y código leída en el repositorio oficial.
- [ ] **A3 · Receta de descarga y manifiesto** para el primer conjunto verificado que permita entrenar
  (previsiblemente Open Images V7): `fabrica/datos/<conjunto>/descargar.py` con una prueba de humo de
  ≤ 200 imágenes y ≤ 2 GB, manifiesto `manifiesto.jsonl` con sha256 y licencia por imagen.
- [ ] **A4 · Correspondencias con la taxonomía** a partir de la lista **oficial** de clases de Open Images V7 y
  LVIS: `fabrica/datos/<conjunto>/taxonomia.json` y un informe de clases de la taxonomía sin equivalente.
- [ ] **A5 · Filtro de privacidad** (`fabrica/datos/privacidad.py`): descarta recortes con solape ≥ 0,1 con
  cajas de persona y registra los descartes; con prueba unitaria sobre cajas sintéticas.
- [ ] **A6 · Diseño de la deduplicación** frente a `fabrica/evaluacion/sellado/` (hash perceptual y similitud
  de vectores ≥ 0,97). En F0 solo el diseño y la prueba con datos sintéticos.

## Listo para integrar

(Commit y descripción de cada entrega.)

## Bloqueos y preguntas

(Abiertos; las peticiones formales van en `coordinacion/solicitudes/antigravity-AAAAMMDD-<tema>.md`.)
