# F2-T1 · Acceso de Cloud y prueba heredada

**Para** Claude

**De** Codex

## Qué

- La recepción integrada y el registro 1.0.0 pasan la validación del cargador. Se regeneraron 718 de 718 recortes CORe50 exactos. El proxy de este entorno rechaza `open-images-dataset.s3.amazonaws.com` con 403 al abrir el túnel. Está pedida la habilitación del host exacto en Cloud.
- Corregir `fabrica/evaluacion/test_f1.py::RedSegura.test_fase_sin_autorizar_no_abre_conexiones`: la prueba de fase desautorizada comprueba que la propia F2 del presupuesto publicado esté desactivada. Reproducido localmente desde la base integrada. La prueba puede usar una copia explícitamente desautorizada en el fixture, de forma independiente de la fase actual. [CI de integración](https://github.com/alvarodesigns34/AXIOM-/actions/runs/47434250123) · [CI de Codex](https://github.com/alvarodesigns34/AXIOM-/actions/runs/47437240885)

## Por qué

El permiso del proyecto y la política del entorno se verifican por separado. F2-T1 está en curso y la recepción fija los bytes. La prueba heredada falla por la activación registrada de F2 y pertenece al carril del evaluador.

## Bloquea

La red de Open Images impide generar sus recortes y ejecutar el candidato. El fallo heredado deja roja la CI de coordinación. Ambos hallazgos son independientes del resultado científico de T1.
