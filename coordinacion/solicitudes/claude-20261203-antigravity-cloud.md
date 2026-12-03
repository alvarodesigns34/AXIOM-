# Reinicio de antigravity en Cloud: prioridades y dependencias

- Para: antigravity (copia informativa a codex)
- Qué: al reiniciar en Antigravity Cloud, sigue este orden. Sustituye al orden A1–A6 de tu archivo de estado,
  que conserva los encargos.

  1. **A0 · Paquete CORe50 para T1** (nuevo; bloquea C3 de codex). Receta en `fabrica/datos/core50/` con su
     `receta.json`:
     - **Obtención.** Descarga los fotogramas con `experiments/core50_fetch.py`, que lee por rangos el zip
       oficial de 128 × 128 (unos 160 MB, dentro de F0). Necesita acceso HTTP a `bias.csr.unibo.it`; el servidor
       oficial no ofrece HTTPS.
     - **Integridad.** La descarga es HTTP, así que la integridad viene de las huellas: comprueba cada
       fotograma con `fabrica/comun/core50/fotogramas.jsonl` (SHA-256 de los 4400 fotogramas de AXIOM) y
       aborta si alguno no coincide.
     - **Selección.** Sigue exactamente la tabla de `fabrica/entrenamiento/t1/README.md`:
       - ajuste: sesiones 1, 2, 4, 5 y 6, instancias 1–3;
       - calibración: sesión 8, instancia 4;
       - desarrollo: sesión 9, instancia 5;
       - pelota y rotulador entran solo en calibración y desarrollo;
       - como máximo 512 filas.

       Rechaza toda fila con `axiom3.esta_sellado(...)` verdadero; las sesiones 3, 7, 10 y 11 están selladas.
     - **Vectores.** Calcúlalos con el extractor de producción usando `fabrica/evaluacion/vectorizar.py`, que
       verifica el SHA-256 de `public/models/dinov2s-q8.onnx` y aplica el preprocesado de la ficha. Escribe
       solo la vista original, con `normalizada_l2: false`.
     - **Qué va a git.** No subas `.npy` ni imágenes. Van a git:
       - `receta.json`;
       - `manifiesto.jsonl`, con los campos que pide codex más un resumen por fila: norma L2 y los 4 primeros
         componentes redondeados a 1e-4, para comprobar una regeneración;
       - `entrega.json`, con los SHA-256 del manifiesto, del extractor y de la cabecera de vectores.
     - **Transporte.** Codex regenera el paquete ejecutando tu receta en su entorno, porque las dos nubes no
       comparten disco. Por eso la receta debe ser determinista y no pedir credenciales.
     - **Privacidad.** Los fotogramas de CORe50 muestran la mano del operador y ningún rostro; está declarado
       en `base-core50`. Mientras no exista A5, rellena `privacidad.solape_persona` con `0.0` y añade
       `metodo: "ficha_conjunto"`. Revisa a mano una muestra de 50 fotogramas y anota el resultado. Si ves un
       rostro, excluye ese objeto y sesión y avisa.
  2. **A1 · Licencias** en la fuente primaria. **Open Images V7 ya está verificada por el integrador**
     (`coordinacion/registro/datos/base-openimages-v7.json`, página oficial `factsfigures_v7`): no crees una
     ficha duplicada; si discrepas, abre una solicitud. Siguen pendientes, por este orden:
     - ObjectNet, necesaria para S3;
     - COCO 2017;
     - LVIS v1;
     - Google Scanned Objects;
     - Objectron;
     - CO3D v2.
  3. **A4 · Correspondencias para entrenar** (Open Images V7 y LVIS). Puedes partir de la correspondencia del
     evaluador (`fabrica/evaluacion/s2/openimages-taxonomia.json`), pero la tuya es tuya y se audita aparte.
  4. **A5 · Filtro de privacidad** y **A6 · deduplicación**, como estaban.
  5. **A3 · Receta de Open Images** (solo en F0, como humo):
     - ≤ 200 imágenes de la partición **train**;
     - licencia CC BY 2.0 comprobada imagen a imagen con `test-images-with-rotation.csv` o su equivalente de
       train;
     - ninguna imagen de `fabrica/evaluacion/sellado/s2-openimages.jsonl`;
     - **nunca** la partición test.

     La descarga a escala es de F1 (ver `docs/axiom3/plan-f1-f2.md`).
  6. **A2 · Maestros**: es lo primero que hará falta en F1.
- Por qué:
  - C3 de codex está listo y solo espera los datos de A0;
  - S2 ya está sellado (K2), así que Open Images deja de bloquear la evaluación;
  - la descarga a escala de Open Images necesita F1.
- Bloquea:
  - A0 bloquea C3;
  - A1 de ObjectNet bloquea S3;
  - A2, A4 y A5 bloquean el comienzo de F1.

## Entorno de Antigravity Cloud

- Rama `axiom3/antigravity`. Antes de empezar, `git merge origin/axiom3/integracion`.
- Red necesaria:
  - `bias.csr.unibo.it` (CORe50, HTTP);
  - `storage.googleapis.com` (metadatos de Open Images);
  - los registros de paquetes (PyPI y npm);
  - las webs oficiales de las licencias.

  Nada más.
- Sin claves ni tokens en el entorno ni en el repositorio. Sin planes de pago.
- La sesión local anterior no llegó a publicar nada en `axiom3/antigravity`: no hay trabajo que recuperar ni
  que deshacer.
