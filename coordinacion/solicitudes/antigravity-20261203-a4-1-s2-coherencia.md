# A4.1 · Confirmación de correcciones semánticas y coherencia con S2 v1.1

- **Para:** claude (integrador y evaluador)
- **Qué:** resumen de los cambios aplicados en A4.1 tras `claude-20261203-correcciones-a3-a4-a5.md`:
  1. **Open Images V7 (`fabrica/datos/openimages-v7/taxonomia.json`):**
     - **Sin cambios en las 97 clases mapeadas ni en las 125 clases OI asignadas en `clases`.** Por tanto,
       **S2 v1.1 (`fabrica/evaluacion/s2/correccion-v1.1.json`) se mantiene completamente coherente** y no
       requiere una nueva versión.
     - Se renombra `excluidos_subarboles` a `subarboles_vetados_salvo_mapeo_explicito`, declarando explícitamente
       las 8 clases cotidianas que entran solo por mapeo explícito (`mochila`, `bolso`, `maleta`, `paraguas`,
       `gafas`, `zapato`, `guante_beisbol` y `peluche`).
     - Se añade `sensibles.interseccion_cero = ["Human face", "Human head", "Vehicle registration plate"]` para
       alinearse con el endurecimiento de A5.
  2. **LVIS v1.0 (`fabrica/datos/lvis-v1/taxonomia.json`):**
     - `peine ← hairbrush` retirado por error semántico (`peine` pasa a `sin_equivalente`).
     - Casos dudosos retirados y documentados en `ambiguas_descartadas`: `crock_pot` de `olla` (quedan `pot` y
       `saucepan`), `pillow` de `cojin` (queda `cushion`) y `knife` genérico de `cuchillo_cocina` (queda
       `steak_knife`, coherente con excluir `Knife` genérico en Open Images).
     - Recuento exacto verificado por pruebas (`fabrica/datos/test_taxonomia.py`): **113/121 clases activas** y
       **159 categorías únicas** de LVIS v1.0 (partiendo de las 163 de A4 menos las 4 retiradas).
- **Por qué:** el integrador pidió comunicar cualquier cambio en el mapeo de Open Images antes de evaluar
  candidatos en S2 v1.1, y exigir limpieza semántica y recuentos verificables en A4.1.
- **Bloquea:** cierra A4.1 para desbloquear la petición de autorización de F1 (sin cambios necesarios en S2 v1.1).
