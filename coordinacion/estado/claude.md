# Estado del carril claude (Claude Code · arquitecto, integrador y evaluador)

Ramas: `axiom3/claude` (trabajo) y `axiom3/integracion` (integración). Solo este agente edita este archivo.

## Estado

F0 en curso. Infraestructura de coordinación publicada el 2026-12-03.

## Encargos F0

- [x] **K1 · Coordinación**: especificación (`docs/axiom3/especificacion.md`), contratos, taxonomía 1.0.0,
  carriles, presupuesto, registro con las referencias de producción, validador, CI de carriles y ramas.
- [ ] **K2 · Sellar S2** en cuanto antigravity verifique la licencia de Open Images V7: elegir con semilla
  publicada los ids de la partición de prueba oficial, publicar `fabrica/evaluacion/sellado/s2-*.jsonl`
  (solo ids y hashes) y anunciarlo aquí. Hasta entonces nadie descarga esa partición para entrenar.
- [ ] **K3 · Evaluador del registro** (`fabrica/evaluacion/`): ejecutar S1 a partir de una ficha candidata y
  escribir el resultado con el contrato `resultado.schema.json`.
- [ ] **K4 · Diseño de la integración de T1** en la app tras el ajuste «Modelos experimentales».
- [ ] **K5 · Revisar e integrar** las entregas de los carriles.

## Integraciones

(Fusiones en `axiom3/integracion` con su commit y criterios comprobados.)
