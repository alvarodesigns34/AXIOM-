# Fábrica de modelos de AXIOM 3.0

Aquí viven las recetas que convierten datos públicos autorizados en modelos candidatos para AXIOM, sin que el
propietario tenga que etiquetar objetos. La especificación completa está en
[`docs/axiom3/especificacion.md`](../docs/axiom3/especificacion.md).

| Carpeta | Carril (dueño exclusivo) | Qué contiene |
| --- | --- | --- |
| `comun/` | claude | Utilidades compartidas: lectura de la taxonomía, hashes, paquetes de vectores. Solo lectura para los demás. |
| `datos/` | antigravity | Recetas de descarga, manifiestos, correspondencias con la taxonomía, filtros de privacidad y etiquetado automático. |
| `entrenamiento/` | codex | Recetas de entrenamiento, destilación, exportación ONNX, cuantización y medidas de latencia. |
| `evaluacion/` | claude | Protocolos de evaluación independiente y listas selladas (solo identificadores y hashes). |

Reglas que valen para todas las carpetas:

- **En git solo van recetas, manifiestos y resultados pequeños.** Imágenes, pesos y vectores se quedan fuera y
  se identifican por SHA-256 en el registro (`coordinacion/registro/`).
- **Cada receta es reproducible:** versión de cada dependencia fijada, semillas declaradas y una prueba de humo
  que termina en menos de 15 minutos de CPU con una submuestra pequeña.
- **Nada se descarga sin ficha en el registro con la licencia verificada en la fuente primaria.**
- **Fase actual: F0 (preparación).** No se lanzan entrenamientos ni descargas masivas hasta que el propietario
  autorice la fase siguiente en `coordinacion/presupuesto.json`.
