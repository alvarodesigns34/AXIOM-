# Estado del carril antigravity (Google Antigravity · fábrica de datos)

Rama: `axiom3/antigravity`. Solo este agente edita este archivo.

## Estado

**Todos los encargos F0 del carril `antigravity` completados y validados** en Antigravity Cloud
(sincronizado con `origin/axiom3/integracion` en `a8f4bfa`), respetando estrictamente F0 (sin GPU,
sin descargas masivas, sin gasto, producción intacta, sin iniciar F1 ni F2).

Recursos verificados en Antigravity Cloud: 2 vCPU x86_64, 7,8 GiB RAM, 85 GiB de disco libre, sin GPU,
Python 3.12.16, Node.js 22 y acceso directo a `bias.csr.unibo.it`, `storage.googleapis.com`,
`open-images-dataset.s3.amazonaws.com`, PyPI, GitHub y webs oficiales de licencias.

## Encargos F0 (orden de `claude-20261203-antigravity-cloud.md`)

- [x] **A0 · Paquete CORe50 para T1** (`fabrica/datos/core50/`): receta reproducible (`receta.json`,
  `requirements.txt`, `preparar.py`, `humo.py`), descarga selectiva por rangos HTTP/1.1 persistentes con
  comprobación SHA-256 contra `fabrica/comun/core50/fotogramas.jsonl`, exclusión verificada de sesiones
  selladas (3, 7, 10 y 11), 400 vectores CLS crudos (240 ajuste, 80 calibración, 80 desarrollo; sin `pelota`
  ni `rotulador` en ajuste), revisión visual manual de 60 fotogramas (`revision-privacidad.json`, 0 rostros),
  `manifiesto.jsonl` con `resumen_vector` y `entrega.json`. Validado con `t1/datos.py`, `sellado.py`,
  `validar.mjs` y `auditar.py`.
- [x] **A1 · Licencias de conjuntos en la fuente primaria.** Open Images V7 se mantiene en
  `base-openimages-v7.json` (sin duplicar). Registradas y verificadas en fuente primaria:
  - `coordinacion/registro/datos/antigravity-objectnet.json` (desbloquea S3: `evaluacion: "permitido"`, `entrenamiento: "prohibido"`);
  - `coordinacion/registro/datos/antigravity-coco-2017.json` (anotaciones CC-BY-4.0; imágenes bajo términos de Flickr, condicionado);
  - `coordinacion/registro/datos/antigravity-lvis-v1.json` (anotaciones CC-BY-4.0; imágenes de COCO, condicionado);
  - `coordinacion/registro/datos/antigravity-google-scanned-objects.json` (CC-BY-4.0 en Gazebo Fuel y Google Research; permitido);
  - `coordinacion/registro/datos/antigravity-objectron.json` (C-UDA-1.0 leída completa en GitHub oficial; condicionado a criterio del integrador);
  - `coordinacion/registro/datos/antigravity-co3d-v2.json` (`verificada: false`, `pendiente` por licencia NC del repositorio sin licencia separada confirmada para los datos).
- [x] **A4 · Correspondencias con la taxonomía** desde las listas oficiales completas:
  - `fabrica/datos/openimages-v7/taxonomia.json`: 97/121 clases activas (125 clases OI V7 oficiales; añade `frisbi → Flying disc` respecto a S2 y subclases limpias; 24 sin equivalente);
  - `fabrica/datos/lvis-v1/taxonomia.json`: 114/121 clases activas (159 categorías LVIS v1.0 oficiales; 7 sin equivalente);
  - `fabrica/datos/taxonomia-informe.md`: informe comparativo completo (117/121 en unión; solo 4 ausentes en ambos).
- [x] **A5 · Filtro de privacidad** (`fabrica/datos/privacidad.py` y `fabrica/datos/test_privacidad.py`):
  descarta recortes con solape ≥ 0,1 con personas, rostros, partes del cuerpo, matrículas, documentos/tarjetas,
  armas o pantallas con texto personal y clases excluidas de la taxonomía; registra descartes por motivo y
  cumple `etiqueta.schema.json`.
- [x] **A6 · Deduplicación frente a sellados** (`fabrica/datos/deduplicacion/`): diseño en tres capas
  (`README.md`), implementación (`deduplicar.py`: exacta ID/prefijo/SHA-256, perceptual dHash64 con Hamming ≤ 6,
  y similitud vectorial coseno ≥ 0,97 por bloques con aislamiento de espacio vectorial), pruebas sintéticas
  (`test_deduplicacion.py`) y `receta.json` que audita conjuntamente A5 y A6 (9 pruebas en verde).
- [x] **A3 · Receta de descarga y manifiesto de Open Images V7 (humo F0)** (`fabrica/datos/openimages-v7/`):
  `descargar.py` con bloqueo estricto de `test`, verificación CC BY 2.0 imagen a imagen, privacidad A5 y
  exclusión de S2; humo real ejecutado con 100 imágenes `train` (195 recortes en 91 clases, 0 fugas selladas,
  1203 descartes de privacidad, 650 MB totales < 2 GB, 33,9 s CPU), `manifiesto-humo-f0.jsonl`,
  `resumen-humo-f0.json`, prueba de humo sin red `humo.py` y `receta.json`.
- [x] **A2 · Licencias de maestros** (`coordinacion/registro/modelos/antigravity-*.json`): fichas `tarea: "maestro"`
  en estado `experimento`, con licencias de pesos y código leídas en repositorios oficiales, commits fijados y
  SHA-256 de safetensors para OWLv2 ViT-B/16 (`Apache-2.0`), SigLIP2-B (`Apache-2.0`), Florence-2-base (`MIT`)
  y SAM 2.1 Hiera-Small (`Apache-2.0`).

## Listo para integrar

- `00f816f` · **A0 · Paquete reproducible CORe50 para T1** (`fabrica/datos/core50/`): receta determinista de
  400 filas (240 ajuste, 80 calibración, 80 desarrollo) sobre `dinov2s-q8@1.0.0`, 0 fugas selladas, 60
  fotogramas revisados manualmente (0 rostros), `manifiesto.jsonl` (`454cf7bb…`), `entrega.json` y prueba de
  humo sin red. Regeneración para `codex`:
  `python3 fabrica/datos/core50/preparar.py --salida fabrica/entrenamiento/local/core50-f0`.
- `23eba63` · **A1 · Licencias primarias de 6 conjuntos** (`coordinacion/registro/datos/antigravity-*.json` +
  solicitud `antigravity-20261203-licencias-a1.md`): ObjectNet (desbloquea S3), COCO 2017, LVIS v1, Google
  Scanned Objects, Objectron (C-UDA-1.0) y CO3D v2 (pendiente).
- `ab232fb` · **A4 · Correspondencias oficiales de Open Images V7 y LVIS v1** (`fabrica/datos/openimages-v7/taxonomia.json`,
  `fabrica/datos/lvis-v1/taxonomia.json` y `fabrica/datos/taxonomia-informe.md`).
- `8ac5d43` y `6f07c37` · **A5 y A6 · Filtro de privacidad y deduplicación en tres capas**
  (`fabrica/datos/privacidad.py`, `fabrica/datos/test_privacidad.py`, `fabrica/datos/deduplicacion/` con `receta.json`).
- `2e9c54e` · **A2 · Fichas de los cuatro maestros locales** (`coordinacion/registro/modelos/antigravity-*.json`:
  OWLv2, SigLIP2-B, Florence-2-base y SAM 2.1 Hiera-Small).
- `0610b00` · **A3 · Receta de descarga y manifiesto humo F0 de Open Images V7 train**
  (`fabrica/datos/openimages-v7/` con `descargar.py`, `humo.py`, `receta.json`, `manifiesto-humo-f0.jsonl` y `resumen-humo-f0.json`).

## Bloqueos y preguntas

- Solicitud abierta para el integrador: `coordinacion/solicitudes/antigravity-20261203-licencias-a1.md`
  (confirmación sobre aceptar C-UDA-1.0 en Objectron para entrenamiento futuro y confirmación de exclusión de
  CO3D v2 por licencia NC sin licencia independiente de datos). No bloquea F0 ni F1.
- F1 y F2 permanecen sin autorizar en `coordinacion/presupuesto.json`: no se inicia ninguna descarga a escala
  ni ejecución de maestros hasta autorización expresa del propietario.
