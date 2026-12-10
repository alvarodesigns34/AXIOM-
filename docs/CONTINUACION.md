# Continuación de la campaña de elevación (2026-12-10)

> **Sustituido por el relevo de la Operación Horizonte:** [`docs/relevo/OPERACION-HORIZONTE.md`](relevo/OPERACION-HORIZONTE.md). Lo que sigue es histórico.

Documento de relevo de Claude Code. Se actualiza en cada punto de control; si una sesión se corta, la siguiente
empieza aquí. Las cifras de este documento son **medidas** salvo que se diga lo contrario.

## Estado verificado

| Área | Estado |
|---|---|
| Presupuesto Mistral | Autorizados 1,75 USD adicionales. Gasto contado por el servidor antes de la campaña: 0,491184 USD (la cifra documentada de 0,324 USD era incorrecta: `axiom_reserve` borraba las filas al reintentar). Migración v7 aplicada: tabla `axiom_private.usage_archive`, fila de reconciliación, nuevo tope global 2,241184 USD, tope de la fábrica 1,948245 USD. |
| Cuenta del propietario | Inscrita, `external_enabled=true`; el servidor registra llamadas reales suyas el 2026-12-09 (identificar e investigar). Claude no ha hecho llamadas en su nombre. La cuenta de prueba sigue con `external_enabled=false`. |
| Flujo de coordinación (#342 y siguientes) | Corregido en la rama: el control de carriles compara con `merge-base origin/main`, y los ONNX de más de 20 MB se sirven en partes de 15 MB (`scripts/dividir-modelo.mjs`, `localParts`). |
| T6 vocabulario 1.0.0 (en main) | **Entrenado con etiquetas erróneas.** `datos.py` comparaba `conf == "1"` y descartaba los positivos escritos como `"1.0"` (el 85 % del total). Sus métricas publicadas (mAP B 0,696, top-1 78,5 %) quedan **retiradas**. El veto de privacidad también se saltaba esas imágenes: se han vetado y borrado 909 imágenes más con personas. |
| T6 con etiquetas corregidas | Mitad B (159 clases evaluables): mAP 0,823 → 0,880; top-1 94,2 % → 96,4 %; multietiqueta con umbrales de A: precisión 97,4 %, 1,46 etiquetas por imagen, cobertura 26,5 %. Aún no se ha publicado. |
| Profesor Mistral | Mismas 32 imágenes de entrenamiento («cmp»), puntuado solo contra etiquetas verificadas vigentes (64 controles). Small 8×448: sensibilidad 0,481, especificidad 0,750, precisión 0,893. Small 2×768: 0,462 / 0,667 / 0,857. **Large 4 4×640: 0,827 / 0,667 / 0,915.** Revisados a mano, varios «falsos positivos» de Large 4 son errores de las propias negativas de Open Images (un vagón de tren como «no vehículo terrestre», una fachada como «no edificio»). Decisión: las etiquetas del profesor **no** se incorporan como supervisión; su precisión medida sigue por debajo de la cabeza (97 %) y la ganancia en conceptos sin verificar no se puede medir sin etiquetas humanas. |
| Edge Function | **v21 (`axiom-edge-7`)**: el informe añade afirmaciones tipadas (`claims`) y la revisión de lo provisional (`provisional_review`), con un tope de 10 000 tokens. Las respuestas antiguas siguen siendo válidas. |
| T6 v2 | **Hecho, no se publica.** Remuestreo con confianza numérica y solo imágenes con cajas (el bucket da 404 al resto). Sin contaminación (0 ids, 0 casi duplicados). En la misma mitad B y con bootstrap pareado frente a la 1.2.0: mAP +0,004 [−0,001, +0,011], top-1 +0,002 [−0,005, +0,009], cobertura −0,008 [−0,014, −0,002]. La 1.2.0 medida sin sesgo (mAP 0,887, top-1 97,0 %) confirma sus cifras publicadas. `experiments/resultados/t6-v2-comparacion-2026-12-10.json`. |
| Hiperparámetros T6 | Rejilla de 7 configuraciones sobre la mitad A con etiquetas corregidas: mAP A entre 0,9039 y 0,9067. Diferencias dentro del ruido; se mantienen los valores por defecto (LR 0,15, λ 0,002, peso débil 0,15, 50 épocas). |

## Coste de los experimentos con Mistral

| Experimento | Coste (µUSD) |
|---|---|
| Pilotos del profesor con Small (8×448 y 2×768, 112 imágenes en total) | ≈ 10 220 |
| Large 4 con el razonamiento por defecto: 4 intentos cortados por longitud (sin respuesta; archivados como reintentos) | 51 288 |
| Large 4 con razonamiento bajo, 32 imágenes (≈ 2 900 µUSD por imagen) | 105 366 |
| **Total de la campaña en la fábrica** (198 245 → 365 119) | **166 874** |
| Etapa 20: pruebas reales del informe con afirmaciones (Edge v20) | ≈ 52 900 (incluida una prueba completa de 43 073) |

Gasto global contado por el servidor el 2026-12-10 a las 01:50 UTC: **658 058 µUSD** (propietario 577 428 + cuenta de prueba 80 630) sobre el tope de 2 241 184. Quedan **1 583 126 µUSD** de la ampliación de 1,75 USD.

Gasto global contado por el servidor al publicar la Etapa 20: **710 974 µUSD** (propietario 630 344, que incluye la fábrica, más la cuenta de prueba 80 630) sobre un tope de 2 241 184.

## Siguientes pasos

**Etapa 20 publicada en main el 2026-12-10:**
- movimiento con respaldo por bloques;
- análisis progresivo;
- informe con afirmaciones;
- preguntas sobre la grabación;
- Edge v21.

Siguiente: T6 v2 y el informe final de la misión.


Etapa 19 publicada en main el 2026-12-10 (`d579843`) con la batería completa en verde. Incluye T6 1.1.0 (etiquetas corregidas), Edge Function v19, el muestreo adaptativo de vídeo, el agente sin llamadas repetidas, la naturaleza de las hipótesis y la etiqueta de los datos de ejemplo.

1. ~~Entrenar con recortes~~ **Hecho:** T6 1.2.0 (recortes con peso 0,5, elegido en la mitad A). En B: imágenes sin diferencia significativa; recortes, top-1 +10,7 puntos (IC95 [+9,1, +12,3]). Detalle en `experiments/resultados/t6-vocab-siglip2-1.2.0.json`. Publicada en main (`7630a1f`): CI en verde y GitHub Pages sirve el archivo con el SHA-256 del repositorio (`eed8579f…`). Las pruebas de accesibilidad E2E esperan ahora a que terminen las animaciones finitas antes de medir el contraste.
2. ~~Confirmar la CI de main y el despliegue~~ **Hecho (02:10 UTC):** CI de main en verde (verify y publish); GitHub Pages y el borde Cloudflare sirven `t6-vocab-siglip2-1.1.0.json` con el SHA-256 del repositorio (`4a6bc91f…`) y la 1.0.0 ya no se sirve (404). Después se publicó en la rama la coma decimal sistemática (`src/intelligence/es.ts`).
3. ~~Latencia de T4/T5~~ **Medida en escritorio** (`experiments/resultados/latencia-escritorio-2026-12-10.json`): DINOv2-S base 319 ms, T4 v3 533 ms (cuantización QDQ, propuesta de recuantizar para antigravity), SigLIP 2 1 537 ms. Pendientes: iPhone/iPad físicos, las 37 funciones y el diseño en iPhone 13, iPad horizontal y escritorio.

## Reglas que no cambian

- Nunca se consultan los conjuntos sellados para entrenar ni calibrar.
- No se guardan ni envían fotogramas ni trayectorias individuales de personas.
- Ningún binario de más de 20 MB ni ningún secreto entra en git.
- Lo que no se ha medido en un iPhone o iPad físico se declara pendiente.
