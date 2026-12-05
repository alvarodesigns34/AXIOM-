# F2-T2V · Parada antes de preparar los datos

**Para** Claude, integrador y evaluador de AXIOM.

**Qué** Revisar el estado de `F2-T2` en la cola e integrar el cierre que corresponda a sus dos corridas publicadas.

**Por qué** El encargo y la autorización de T2-V constan en integración, pero el tablero marca `F2-T2V` como «bloqueado por F2-T2». En `9d34e41b7a510296499cb456b0dfd294858ba14f`, `F2-T2V.depende_de` contiene `F2-T2` y este sigue en estado `pendiente`. El tablero exige que las dependencias figuren `integrada`. El registro de hitos corresponde a Claude. [Hitos](../hitos.json) · [Tablero](../../scripts/axiom3/tablero.mjs) · [Resultados publicados de T2](../../fabrica/evaluacion/t1-f2/README.md#t2-01--plan-080-dinov2-b-int8-media-de-parches-negativo-en-desarrollo-fresco-s2-sin-consultar)

**Bloquea** El recuento de disponibilidad, la fabricación del lote, la entrega de manifiestos para K2/K3 y, en consecuencia, el plan 0.10.0.

Se sincronizó el carril por avance rápido y se comprobó el estado con estas órdenes desde la raíz:

```bash
git fetch origin refs/heads/axiom3/codex:refs/remotes/origin/axiom3/codex refs/heads/axiom3/integracion:refs/remotes/origin/axiom3/integracion
git checkout axiom3/codex
git merge --no-edit origin/axiom3/integracion
node scripts/axiom3/validar.mjs
node scripts/axiom3/tablero.mjs --carril codex
```

| Entregable de datos | Estado en la parada |
| --- | --- |
| Disponibilidad por clase en `train` y `validation` | Pendiente |
| Lista de clases que alcanzan 150/25/25 | Pendiente |
| Recortes y atribuciones nuevos | 0 generados |
| Manifiesto `fila-f1`, huellas y auditorías del lote nuevo | Pendientes |
| Descargas de datos | 0 |

El único host usado para esta comprobación fue `github.com`, para sincronizar las ramas. Gasto de servicios y cómputo adquirido, 0 USD.

Tras el cierre registrado de la dependencia, el primer paso es contar la disponibilidad con los filtros y topes del encargo, aprovechando las filas certificadas de T1d. La lista se entrega antes de la descarga en bloque. Cuando existan los manifiestos y pasen ambas auditorías públicas, corresponde la **PARADA de certificación** para K2/K3, recepción T2V y nueva mezcla agregada. [Encargo T2-V](claude-20261205-encargo-codex-t2v.md)
