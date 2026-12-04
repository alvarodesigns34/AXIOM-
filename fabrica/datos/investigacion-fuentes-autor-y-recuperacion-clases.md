# Estudio de fuentes con autor por imagen y condiciones de recuperación de clases (Prioridad 5)

- **Responsable:** antigravity (`axiom3/antigravity`)
- **Fecha:** 2026-12-04
- **Alcance:** estudio exclusivo de metadatos y fuentes primarias (0 imágenes descargadas, 0 USD).
- **Objetivo:** identificar fuentes candidatas para ampliar el vocabulario de T1 más allá de las 29 clases iniciales respetando independencia por autor/instancia física y licencias comerciales verificadas, y definir las condiciones técnicas para recuperar `zapato` y `guitarra`.

## 1. Verificación de metadatos de autor y licencia en fuentes primarias

| Fuente | Licencia primaria verificada | ¿Autor o instancia física por imagen? | Apta para ampliar T1 | Limitación clave |
| --- | --- | --- | --- | --- |
| **Open Images V7** (`storage.googleapis.com/openimages/web/factsfigures_v7.html`) | Anotaciones CC-BY-4.0; imágenes filtrables a **CC-BY-2.0** (`License`). | **Sí:** `Author`, `AuthorProfileURL` y `ImageID` en `*-images-with-rotation.csv`. | **Sí (fuente actual)** | Ya explotada al máximo con `xclick` + `<= 1`/autor en desarrollo para 36 clases; muchas clases cotidianas tienen baja cobertura en `validation`/`train` CC-BY-2.0. |
| **COCO 2017** (`cocodataset.org/dataset/termsofuse.htm`, ficha `antigravity-coco-2017.json`) | Anotaciones CC-BY-4.0; imágenes Flickr con 8 licencias mezcladas (requiere filtrar solo licencias sin NC/ND/SA, p. ej. `license == 4`, Attribution 2.0). | **No trae campo de autor.** Esquema oficial: `image{id, width, height, license, flickr_url, coco_url, date_captured}` (sin `author` ni `AuthorProfileURL`). | **Solo entrenamiento si se audita licencia y dedup K5/K2; NO sirve por sí sola para splits por autor sin resolver autor vía Flickr.** | Sin autor en metadatos no se puede garantizar 0 % de fuga de autores entre roles ni frente a S2 (salvo si se usa exclusivamente en `entrenamiento` tras K5/K2 contra S2 y manteniendo `calibracion`/`desarrollo` en Open Images). |
| **LVIS v1.0** (`lvisdataset.org/?p=/dataset`, ficha `antigravity-lvis-v1.json`) | Anotaciones CC-BY-4.0; mismas imágenes Flickr de COCO (mismos términos). | **No trae campo de autor.** Fuente primaria textual: `image{id, width, height, license, flickr_url, coco_url, date_captured, not_exhaustive_category_ids, neg_category_ids}`. | **Misma restricción que COCO 2017** (112 clases mapeadas en `fabrica/datos/lvis-v1/taxonomia.json`). | Mismo bloqueo de autor + mezcla de licencias Flickr NC/ND/SA; además las particiones LVIS v1 `val` contienen imágenes de COCO `train2017`. |
| **Objectron** (`github.com/google-research-datasets/Objectron`, ficha `antigravity-objectron.json`) | **C-UDA-1.0** (uso comercial de modelos entrenados permitido expresamente en §5.5: *"Artificial intelligence models trained on Data are Results"*). | **Sí (por vídeo/secuencia = instancia física):** cada secuencia corresponde a un objeto físico filmado aislado. | **Sí (candidata prioritaria para 8 clases, incluida `zapato`!).** | Cubre 8 clases de nuestra taxonomía (`libro`, `botella`, `camara`, `caja`, `silla`, `taza`, `portatil`, **`zapato`**; `bike` excluida). Requiere verificar host oficial GCS (`storage.googleapis.com/objectron`, host `storage.googleapis.com` ya autorizado en `presupuesto.json` si Claude autoriza el conjunto en un futuro hito). |
| **Google Scanned Objects** (Gazebo Fuel `GoogleResearch`, ficha `antigravity-google-scanned-objects.json`) | **CC-BY-4.0** (atribución a Google Research; uso comercial permitido). | **Sí (por objeto físico escaneado 3D):** ~1 030 objetos físicos reales distintos. | **Solo complemento de entrenamiento (renders sintéticos 3D), nunca evaluación real.** | Dominio sintético (requiere renderizado con iluminación/fondos variados); **0 % riesgo de privacidad** y cientos de zapatos, cajas, tazas y peluches aislados. |
| **Wikimedia Commons (Structured Data / API)** (`commons.wikimedia.org/wiki/Commons:Licensing`) | Filtrable por licencia explícita (`CC-BY-4.0`, `CC-BY-2.0`, `CC0`) por archivo. | **Sí:** cada archivo expone usuario/autor (`Artist` / `User`) y licencia explícita en metadatos. | **Potencial a medio plazo para clases raras**, pero exige filtro estricto de privacidad + cajas humanas o verificadas y nueva autorización de host D2. | Sin cajas anotadas de serie; requiere protocolo de anotación/verificación y autorización de host `upload.wikimedia.org`. |
| **CO3D v2** (`facebookresearch/co3d`, ficha `antigravity-co3d-v2.json`) | **CC-BY-NC-4.0** (no comercial). | Secuencias por objeto físico. | **Excluida** por cláusula NC (regla §3.4 de `AGENTS.md`). | Excluida salvo cambio expreso de política del propietario. |

## 2. Conclusión práctica sobre COCO / LVIS

1. **Verificación negativa sobre autor:** ni COCO 2017 ni LVIS v1.0 incluyen identificador de autor en sus JSON oficiales (`image` solo incluye `id`, `license`, `flickr_url`, `coco_url`, `date_captured`).
2. **Posible aprovechamiento acotado (si el director técnico lo aprueba más adelante):**
   - Filtrar estrictamente `license == 4` (CC-BY-2.0, sin NC, ND ni SA) y excluir toda imagen que aparezca en Open Images / S2 (tanto por ID de Flickr extraído de `flickr_url` como por K5 dHash y K2 vectorial).
   - Usar COCO/LVIS **exclusivamente para reforzar `entrenamiento`** de las 61 clases hoy escasas (nunca para `calibracion` ni `desarrollo`, donde la independencia por autor para Wilson exige autor conocido), pasando el mismo filtro estructural de privacidad antes de incorporar ningún recorte.

## 3. Condiciones estructurales para recuperar `zapato` y `guitarra`

En M3 (`8fcdc24`), `zapato` (3/15 fallos claros + 1 dudoso) y `guitarra` (1 cara visible + 2 dudosos torso/brazo) fallaron A-F1-2 porque en Open Images V7 se fotografían habitualmente **puestos o tocados por personas**, mientras `EfficientDet-Lite0` sobre la imagen completa no detectó piernas/brazos/personas recortadas en primer plano.

Para reincorporar ambas clases sin rebajar A-F1-2 ni repetir rondas arbitrarias:

1. **Recuperación de `zapato` (vía más directa y limpia):**
   - Incorporar **Objectron (`shoe`)** (C-UDA-1.0, objetos físicos aislados sobre suelo/mesa sin piernas ni personas, agrupables por `sequence_id` como `instancia_fisica`) para `entrenamiento`, `calibracion` y `desarrollo` (tras auditoría K5/K2 y verificación visual de privacidad).
   - Complementar opcionalmente `entrenamiento` con renders de **Google Scanned Objects** (CC-BY-4.0, decenas de zapatos aislados sin persona).
   - En Open Images V7, solo reintroducir recortes de `zapato` si superan un filtro de privacidad validado con recall ≥ 0,95 sobre `Human leg` y `Human foot` **sobre el propio recorte** (no solo sobre la escena completa).
2. **Recuperación de `guitarra`:**
   - Objectron no incluye `guitarra`. Sus dos vías viables son:
     a) **Filtro de privacidad sobre el recorte directo** (no solo la escena entera) que detecte cara, cabeza, torso y brazos con sensibilidad validada en `validation` (`Human face`, `Human head`, `Person`, `Human arm`), reteniendo únicamente guitarras apoyadas en soporte, pared, funda o tienda sin persona;
     b) **Fuente con objetos aislados y licencia comercial + autor** (p. ej. Wikimedia Commons filtrada a CC-BY/CC0 de guitarras en soporte/exposición, o captura controlada de catálogo libre con licencia verificada), tras autorización de host D2 y protocolo prerregistrado.
