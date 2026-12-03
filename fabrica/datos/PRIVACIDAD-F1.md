# A5 · Endurecimiento de privacidad y diseño del segundo filtro local para F1

Documento de diseño del carril `antigravity` alineado con `docs/axiom3/plan-f1-f2.md` §2.3 y
`coordinacion/solicitudes/claude-20261203-correcciones-a3-a4-a5.md`.

**Estado en F0:** únicamente están implementadas y probadas las reglas deterministas y la interfaz sintética en
`fabrica/datos/privacidad.py`. **No se descarga ni se ejecuta ningún modelo maestro en F0.** La ejecución real
del segundo filtro con OWLv2 pertenece a F1 (tras autorización expresa del propietario).

## 1. Reglas deterministas sobre anotaciones (activas desde F0)

1. **Intersección cero (`> 0,0`) para caras, cabezas y matrículas:**
   - Tipos: `rostro`, `cabeza` y `matricula`.
   - Cualquier intersección de área estrictamente positiva descarta el recorte (`interseccion_rostro`,
     `interseccion_cabeza`, `interseccion_matricula`), corrigiendo el defecto de F0 donde una cara pequeña con
     solape `< 0,1` podía colarse.
   - En Open Images V7, `descargar.py` clasifica explícitamente `Human face` → `rostro`, `Human head` → `cabeza`,
     `Vehicle registration plate` → `matricula` y el resto del subárbol humano (`Person`, `Human body`, brazos,
     manos, etc.) → `persona`.
2. **Umbral de solape `>= 0,1` para personas y cuerpo:**
   - Tipos: `persona` y `cuerpo_humano` (y demás cajas sensibles: `documento`, `tarjeta`, `arma`,
     `pantalla_texto`).
3. **Exclusión de clases prohibidas o ajenas a la taxonomía:**
   - Cualquier clase fuera de las 121 activas de `coordinacion/taxonomia/objetos.json` se descarta.
4. **Minimización de datos al almacenar (A3.1):**
   - Si una imagen contiene **cualquier** caja sensible, nunca se guarda la imagen completa en disco: se extraen
     y almacenan únicamente los recortes aceptados en memoria.

## 2. Segundo filtro local en F1 (segunda opinión con OWLv2, sin biometría)

Las anotaciones de Open Images solo cubren etiquetas verificadas por imagen; una persona no etiquetada en la
escena no tiene caja humana. Para mitigarlo en F1:

- **Modelo:** `owlv2-base-patch16-ensemble@1.0.0` (ficha verificada en A2, licencia `Apache-2.0`).
- **Prompts fijos autorizados:** `("person", "human hand", "license plate")` (`PROMPTS_SEGUNDA_OPINION_F1`).
- **Prohibición estricta de biometría:** es detección pura para descarte preventivo. Prohibido reconocimiento
  facial, identificación de personas o extracción de vectores de rostro (`validar_prompts_segunda_opinion`
  lanza `PermissionError` ante cualquier prompt biométrico).
- **Regla de descarte:**
  - detección `"license plate"` ≥ `umbral_puntuacion` → `matricula` (intersección cero `> 0`);
  - detección `"person"` o `"human hand"` ≥ `umbral_puntuacion` → `persona` / `cuerpo_humano` (solape ≥ `0,1`).
- **Calibración y validación en F1:**
  1. Medir la recuperación (`medir_recuperacion_personas`) de OWLv2 frente a las cajas humanas de `Person` en
     Open Images `validation` para elegir `umbral_puntuacion` antes de procesar `train`.
  2. Publicar el recuento de recortes descartados por etapa y motivo (etapa 1 anotaciones vs. etapa 2 OWLv2).
  3. El integrador ejecuta la auditoría visual final sobre una muestra aleatoria estratificada de recortes
     aceptados buscando residuo de persona, cara, matrícula o texto personal, con criterio A-F1-2 de límite
     superior de Wilson ≤ 0,01 (`limite_superior_wilson(0, 381) <= 0,01`; `1/563 <= 0,01`).
