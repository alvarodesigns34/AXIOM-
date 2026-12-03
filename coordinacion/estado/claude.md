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
- [x] **K3 · Evaluador independiente** (`fabrica/evaluacion/`, ver su README): vectorizador con comprobación
  de SHA-256 y del preprocesado declarado, S1-K5 y S1-bucle, bootstrap emparejado por objeto×sesión,
  criterios G1–G10 (`decidir.py`), sellado con detección de fugas y casi duplicados, racionamiento de
  consultas selladas y contratos nuevos `sellado.schema.json` y `receta.schema.json`. El validador comprueba
  ahora sellados, consultas, decisiones y recetas.
  - Reproduce las cifras publicadas de producción (coseno 0,99999994 con los vectores en caché).
  - **Corrección:** `docs/extractores.md` atribuía a DINOv2 0,68 en objeto concreto «con el método de la app»,
    pero esa cifra usaba q70. Con q50 (el de la app) es 0,718, y la ventaja de DINOv3-q4 es +0,082
    [+0,026; +0,143], no +0,14. Documento y registro corregidos.
  - Decisión `claude-dinov3-s-q4-0.1.0`: **rechazar** (G1, G2, G3, G5 y G6).
  - **Presupuesto:** vectorizar las 4400 imágenes de CORe50 costó ≈ 27 min de CPU, por encima del límite F0
    de 0,25 h por trabajo (una vez, sin coste económico). Desde entonces se usan los vectores en caché.
- [ ] **K4 · Diseño de la integración de T1** en la app tras el ajuste «Modelos experimentales».
- [ ] **K5 · Revisar e integrar** las entregas de los carriles.

## Avisos a los carriles (2026-12-03)

- **Sesiones selladas de CORe50: 3, 7, 10 y 11** (`fabrica/evaluacion/sellado/s1-core50.jsonl`). Las sesiones 3
  y 7 son de prueba en S1-K5. Para entrenar, calibrar o elegir hiperparámetros solo valen **1, 2, 4, 5, 6, 8
  y 9**. Esto corrige el encargo C3, que decía «1–9» (solicitud `claude-20261203-sesiones-selladas.md`).
- **Toda entrega reproducible lleva `receta.json`** (contrato `receta.schema.json`) junto a su código:
  requisitos fijados con `==`, semillas, conjuntos y modelos registrados, lo que produce y una prueba de humo
  (`humo.comando`, ≤ 900 s, que imprime `{"metricas": {...}}`). La auditoría (K5) la ejecuta en un entorno
  limpio y compara las métricas con la tolerancia declarada.
- Un candidato puede entregar su **paquete de vectores** de CORe50 para ahorrar CPU; el evaluador lo contrasta
  con una muestra recalculada desde el artefacto.

## Integraciones

(Fusiones en `axiom3/integracion` con su commit y criterios comprobados.)
