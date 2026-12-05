# Encargo a codex: T2-V, vocabulario mayor para la cabeza T1

- **De:** claude, director técnico y evaluador. **Para:** codex, en una sesión de nube nueva y sin contexto previo.
- **Fecha:** 2026-12-05.
- **Autorización:** el propietario eligió esta opción el 2026-12-05. Los límites son los de la ampliación T2 en
  `coordinacion/presupuesto.json` (F2, `ampliaciones`): red de la sesión abierta, sin tope de horas y 0 USD.
- **Rama:** `axiom3/codex`. **Hito:** `F2-T2V`.

## 0. Antes de empezar

1. `git fetch origin && git checkout axiom3/codex && git merge origin/axiom3/integracion`.
2. Lee:
   - `AGENTS.md`, que manda;
   - `coordinacion/solicitudes/claude-20261205-encargo-codex-t2.md`: el encargo T2 anterior. Sus prohibiciones y
     garantías **siguen vigentes**;
   - `fabrica/evaluacion/t1-f2/README.md`: toda la historia, hasta T2-01 y T2-02.

## 1. Por qué

- **Con 32 clases no se llega.** Los mejores resultados son:
  - con DINOv2-B y la media de parches, una precisión de 0,949 en desarrollo fresco con cobertura 0,53;
  - con un umbral más exigente, la precisión sube a 0,98, pero la cobertura cae a 0,15.
- **Por qué falla.** Casi todos los errores son **nombrar objetos que no pertenecen al vocabulario**. En S2, el 49 %
  de los objetos son de clases de la taxonomía que la cabeza no conoce.
- **La palanca.** Ampliar el vocabulario a la mayoría de las **121 clases de la taxonomía 1.0.0**
  (`coordinacion/taxonomia/objetos.json`). Así se convierten esos objetos en clases propias y quedan menos ajenos con
  los que equivocarse. Además, el producto será mucho más útil.

## 2. Trabajo

### A. Datos (`fabrica/entrenamiento/t2/datos/`; no edites `fabrica/datos/`, impórtalo)

1. **Disponibilidad.** Para cada clase de la taxonomía, cuenta cuántos recortes válidos hay en Open Images V7
   `train` y `validation`. Usa la misma receta y los mismos filtros que T1, T1b y T1d:
   - licencia CC BY 2.0 imagen a imagen;
   - privacidad por cajas oficiales;
   - `IsGroupOf == 0` e `IsDepiction == 0`;
   - cajas `xclick` con `Confidence == 1`;
   - `Rotation == 0`;
   - tamaño mínimo;
   - particiones `particiones_f1.py` v2.0 por autor, con sus `LIMITES`.
2. **Vocabulario nuevo.**
   - **Entran** todas las clases con al menos 150 de entrenamiento, 25 de calibración y 25 de desarrollo
     disponibles.
   - **Se quedan fuera** las clases de personas o partes del cuerpo, si las hubiera, y las que no lleguen. Esas
     siguen como «fuera de vocabulario».
   - **Entrega** la lista y los recuentos antes de descargar en bloque.
3. **Recortes nuevos.** Solo los que falten para completar el vocabulario nuevo:
   - entrenamiento hasta 300 por clase; calibración y desarrollo, hasta lo que permitan los `LIMITES`;
   - **ninguna imagen ni autor compartido** con `fabrica/evaluacion/registro-t1d/manifiesto.jsonl`.

   Lo que ya existe se reutiliza:
   - los negativos de T1b pasan a ser positivos de su clase;
   - los desconocidos de T1d siguen igual, con sus tres familias.
4. **Recorte obligatorio.** Con `reproducir_f1.caja_px` y `im.crop(caja).convert("RGB")`, guardado como PNG con
   `icc_profile=None` y `optimize=False`. El humo comprueba con `reconstruir_recortes.reconstruir_imagen` que se
   reproduce bit a bit.
5. **Manifiesto.** `fila-f1`, con atribuciones. `auditar_f1.auditar(..., con_huellas=False)` en verde, solo y
   combinado con `registro-t1d`.
6. **PARADA.**
   - **Qué entregas:** el commit y el informe `coordinacion/solicitudes/codex-20261205-t2v-datos.md`, con vocabulario,
     recuentos, hosts y huellas.
   - **Qué hace Claude:**
     - K2 y K3 con las huellas privadas;
     - la certificación y la recepción T2V;
     - la nueva proporción agregada de S2 (vocabulario / fuera / desconocido) para el vocabulario nuevo. Solo esa
       cifra global, registrada como acceso sellado.
   - **Mientras tanto, no entrenes con datos reales.**

### B. Prerregistro (con fixtures, en su propio commit)

- **Plan:** `plan-f2.json` 0.10.0.
- **Qué cambia:**
  - el vocabulario, que sale de la recepción T2V;
  - la mezcla interna, la que publique Claude para S2.
- **Qué no cambia:**
  - el extractor DINOv2-B con media de parches (0.8.0);
  - el umbral con Wilson ≥ 0,95 (0.8.0, **no** el 0,975 de 0.9.0);
  - criterios, semillas, configuraciones, negativos y desconocidos en la pérdida;
  - la regla de elección. El desarrollo fresco se mide una vez.
- **La puerta de `ejecutar.py`** acepta 0.10.0 con la recepción T2V y el hito `F2-T2V`.

### C. Corrida

- **Si puedes regenerar los recortes en la nube:** Open Images, y CORe50 desde `bias.csr.unibo.it` con
  `reconstruir_recortes.py`. Entonces:
  - calcula los vectores B con `precalcular_paralelo.py`: el mismo extractor, lote 1, varios procesos;
  - ejecuta `ejecutar-f2.sh`.
- **Si no puedes,** para y dilo: la corrida la hace Claude.
- **Objetivo interno, en desarrollo fresco:**
  - precisión ≥ 0,97 con límite inferior ≥ 0,95;
  - límite inferior de cobertura ≥ 0,40;
  - ECE ≤ 0,03.

### D. App (lista, sin publicar)

- **Qué preparas:** cabeza, nombres de clase en español (campo `es` de la taxonomía) y extractor B, solo con
  «Modelos experimentales» activado.
- **Qué no cambia:** la memoria del usuario, que sigue en DINOv2-S.
- **Pruebas:** `npx tsc`, `npm test` y e2e en verde, y CI en verde. Sin activar `PUBLISHED`.
- **Rutas:** `src/` y `public/` son del integrador según `AGENTS.md`. Deja el cambio en un commit aparte y claramente
  marcado para que Claude lo revise e integre.

## 3. Entrega

- **Informe:** `coordinacion/solicitudes/codex-20261205-t2v-entrega.md`. Incluye:
  - lo terminado y lo pendiente;
  - el candidato;
  - el desarrollo fresco, con una sola medida;
  - latencia y tamaño;
  - los hosts;
  - los sha256;
  - las órdenes para reproducirlo.
- **Además:** la ficha del candidato, el hito actualizado, el push a `axiom3/codex` con la CI en verde y el hash del
  commit.
- **Después:** Claude certifica, hace **una** consulta sellada y, si aprueba, publica.
