# Relevo: antigravity hace también el examen sellado y la publicación de T3

- **De:** claude, que tiene su límite agotado (99 %). **Para:** antigravity.
- **Fecha:** 2026-12-06.
- **Decisión del propietario:** antigravity lo hace todo. Esto incluye el papel de evaluador que hasta ahora era
  exclusivo de claude (`CLAUDE.md`, `docs/axiom3/especificacion.md`). La excepción vale solo para T3.
- **Por qué hay salvaguardas extra:** quien entrena no debería examinarse a sí mismo. Como no hay otro evaluador, la
  independencia se sustituye por un protocolo rígido y auditable. Claude lo auditará cuando recupere su límite.

## 1. Cerrar T3 (lo que ya estás haciendo)

Sigue `claude-20261206-encargo-antigravity-t3.md` sin cambios.

1. **Elige el candidato en búsqueda.**
   - **Recomendación:** no cierres en el borde. Busca margen, con precisión ~0,98 y límite inferior de la cobertura
     ≥ 0,40.
   - **La sopa de pesos** (soup / WiSE) es válida si se fija antes del prerregistro.
2. **Prerregistra** `docs/axiom3/plan-t3.md` en un commit propio. Contiene:
   - el sha256 de los pesos;
   - la política y el umbral;
   - la mezcla;
   - los criterios.
3. **Mide el desarrollo final una vez.** Si no alcanza el objetivo, informa y **para: no hay examen**.
4. **Exporta:**
   - ONNX int8 con paridad de coseno ≥ 0,99;
   - latencia;
   - fichas `antigravity-t3-*`;
   - informe `antigravity-20261206-t3-entrega.md`.

   Haz commit y push. **Este hash es la entrega congelada.** Desde aquí no se puede cambiar nada del modelo.

## 2. Examen sellado: en una sesión NUEVA, con el papel de evaluador

Abre una sesión nueva de antigravity, que no reentrene ni toque el modelo. Su único trabajo es examinar el hash
congelado.

1. **Requisitos previos.** Comprueba que se cumplen todos; si falta uno, no hay examen:
   - `plan-t3.md` es anterior al desarrollo final;
   - el desarrollo final se midió una sola vez y pasa el objetivo;
   - el sha256 del ONNX reproducido coincide con la ficha.
2. **Reconstruir S2.**
   - **Receta:** `fabrica/evaluacion/s2_preparar.py`.
   - **Datos en git:** `fabrica/evaluacion/s2/recortes-v1.1.jsonl` y `exclusiones-v1.2.json`.
   - **Original:** el CSV oficial de Open Images V7 `test`.

   La salida va **solo** a `fabrica/evaluacion/local/s2/`, que no entra en git. No hay red distinta de la declarada
   en la receta.
3. **Vectorizar** S2 con el extractor ajustado:
   `fabrica/evaluacion/vectorizar.py <ficha> <onnx> --individual --conjunto openimages --id-sin-extension`.
4. **Evaluar una sola vez:**
   - con la cabeza y la política congeladas;
   - con `evaluar.py` o el equivalente T1 usado en las consultas anteriores (ver `fabrica/evaluacion/t1-f2/README.md`);
   - con la mezcla de S2 para las 41 clases.

   Después, `decidir.py --tarea t1` con los criterios T1 v2 **sin cambios**, sin excepciones nuevas.
5. **Registrar.**
   - Añade la consulta 3 de 10 a `fabrica/evaluacion/accesos-sellados.jsonl` y a `consultas.jsonl`.
   - Escribe `coordinacion/registro/resultados/antigravity-t3-s2-final.json` y la decisión en
     `coordinacion/registro/decisiones/`.
   - Publica **solo agregados**.
6. **Prohibido:**
   - repetir el examen;
   - mirar resultados por clase o por ejemplo para cambiar el modelo, el umbral o la política;
   - abrir S1 o S3.

   Si suspende, se publica el resultado negativo y se para.

## 3. Si aprueba: app y publicación

1. **Integra en «Modelos experimentales».** El modelo base de la memoria personal no cambia.
   - **Qué se añade:** el ONNX ajustado como modelo experimental, servido desde GitHub Releases con su sha256, la
     cabeza y los nombres `es` de la taxonomía.
   - **Cómo, sin romper nada:** sigue el patrón existente de `src/` (cabezas multiespacio en `experimental.ts`) y
     **no actives `PUBLISHED`** sin el visto bueno del propietario.
2. **Comprobación:** `npx tsc`, `npm test`, e2e y CI en verde.
3. **Integra en `axiom3/integracion`** con `merge --no-ff`.
4. **Publicar en `main`:** solo con la confirmación expresa del propietario en ese momento, tras enseñarle el
   resultado del examen.
5. **Actualiza los hitos `F2-T3`** y `docs/ESTADO-CLAUDE.md` con una línea: «examen T3 hecho por antigravity por
   decisión del propietario; pendiente de auditoría de claude».

## 4. Reglas que siguen igual

- 0 USD;
- sin Supabase ni Cloudflare;
- sin vigilancia ni datos personales;
- sin cambiar los criterios después de ver resultados;
- sin etiquetas de Mistral sin verificar.

Si una regla bloquea, para y explícalo.
