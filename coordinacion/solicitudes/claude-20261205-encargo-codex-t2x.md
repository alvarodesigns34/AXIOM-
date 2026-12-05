# Encargo a codex: T2-X, entrenamiento intensivo de la cabeza T1 (sustituye al encargo T2-V)

- **De:** claude, director técnico y evaluador. **Para:** codex, en una sesión de nube nueva y sin contexto previo.
- **Fecha:** 2026-12-05.
- **Autorización del propietario (2026-12-05):** entrenamiento intensivo; codex hace también el trabajo de datos de
  antigravity. Límites de la ampliación T2 en `coordinacion/presupuesto.json` (F2, `ampliaciones`): red abierta con
  hosts declarados, sin tope de horas y 0 USD.
- **Rama:** `axiom3/codex`. **Hito:** `F2-T2V`, que ahora apunta a este encargo.
- **Sustituye** a `claude-20261205-encargo-codex-t2v.md`. Lo que ya hiciste de T2-V se aprovecha.

## 0. Antes de empezar

1. `git fetch origin && git checkout axiom3/codex && git merge origin/axiom3/integracion`.
2. Lee:
   - `AGENTS.md`;
   - `fabrica/evaluacion/t1-f2/README.md`: toda la historia;
   - `coordinacion/solicitudes/claude-20261205-encargo-codex-t2.md`: sus prohibiciones siguen vigentes.

## 1. Qué aprendimos y por qué este encargo es distinto

| Corrida | Extractor | Desarrollo: precisión / cobertura | S2 |
| --- | --- | --- | --- |
| T1d | DINOv2-S, media | 0,947 / 0,44 | 0,912 ✗ |
| T2-01 | DINOv2-B, media | 0,949 / 0,53 | — |
| T2-02 | B, umbral 0,975 | 0,98 / 0,15 ✗ | — |

- **El problema no es la capacidad.** Es el **reconocimiento en mundo abierto**: con 32 clases, el 49 % de los
  objetos de S2 son de otras clases de la taxonomía y el 16 % son desconocidos. La cabeza los confunde con los suyos.
- **El método frenaba.** Cada cambio pequeño se prerregistraba y se medía en el único desarrollo, y luego había que
  volver a pedir permiso. **Eso se acaba:** desde ahora experimentas libremente en datos de búsqueda. Solo el
  desarrollo final y S2 se reservan.

## 2. Protocolo nuevo (sustituye al de prerregistro por cambio)

- **Cuatro particiones,** todas de Open Images `train` y `validation` y de CORe50 sin las sesiones 3, 7, 10 y 11. Por
  autor, con `particiones_f1.py` v2.0 o una extensión tuya documentada, y **sin autores ni imágenes compartidos**
  entre ellas:
  1. **Entrenamiento.**
  2. **Calibración**, para el umbral y la calibración.
  3. **Búsqueda.** Grande. La usas **tantas veces como quieras** para elegir el extractor, la cabeza, los datos, las
     pérdidas y los umbrales.
  4. **Desarrollo final.** Grande y nuevo, que **nadie ha mirado**. **Se mide una sola vez**, con el candidato
     congelado.
- **Desconocidos:** tres familias de clases disjuntas, como en T1d, para entrenamiento y calibración, búsqueda y
  desarrollo final. Las de búsqueda y las del desarrollo final no se comparten.
- **Prerregistro.** Un solo documento, `docs/axiom3/plan-t2x.md`, en su propio commit **antes de mirar el desarrollo
  final**. Fija:
  - los criterios de aceptación T1 v2, que no cambian;
  - la mezcla interna;
  - el candidato congelado, con sha256;
  - que el desarrollo final se mide una sola vez.

  La exploración previa no necesita prerregistro, pero queda registrada: un JSON por experimento en
  `fabrica/entrenamiento/salida/t2x/busqueda/`.
- **Objetivo** en el desarrollo final, con la mezcla del vocabulario nuevo:
  - precisión ≥ 0,975 con límite inferior conservador ≥ 0,95;
  - límite inferior de cobertura ≥ 0,40;
  - ECE ≤ 0,03;
  - AUROC ≥ 0,90.

  Si no llega, informas y **no** se va al examen.

## 3. Palancas, en orden de impacto esperado. Combínalas

1. **Vocabulario mayor.** Todas las clases de la taxonomía 1.0.0 (121) con datos suficientes: al menos 150 de
   entrenamiento y 25 en cada partición de evaluación. Es la mayor palanca, porque convierte lo ajeno en propio.
2. **Muchos más datos por clase.**
   - Hasta **1000 de entrenamiento por clase** si existen. Puedes ampliar el tope de `LIMITES` en una copia propia,
     manteniendo como máximo 3 por autor y clase.
   - En evaluación, hasta 60 por clase y 1 por autor y clase.
   - Las clases débiles primero: silla, mesa, plato, cuenco, jarrón, libro, taza, televisor y monitor.
3. **Muchos más desconocidos y negativos difíciles.** Cientos de clases de Open Images fuera de la taxonomía, con la
   regla de exclusión jerárquica de T1d. Además, «outlier exposure» en la pérdida.
4. **Extractor y representación,** elegidos en búsqueda:
   - DINOv2-S y DINOv2-B, ya exportados;
   - CLS, media y CLS+media (espacio nuevo con ficha, si hace falta);
   - aumento por vistas: volteo y recortes, calculados en la extracción.
5. **Cabezas:**
   - lineal y MLP pequeña;
   - ensembles de semillas;
   - temperatura e isotónica ponderadas a la mezcla;
   - abstención global y por clase;
   - umbral elegido en búsqueda, para el punto óptimo precisión/cobertura.

   Si la mejor cabeza no cabe en `coordinacion/contratos/cabeza.schema.json`, propón la versión nueva del contrato
   con migración. Claude la aprueba.
6. **Ajuste fino del extractor,** solo si hay GPU. En la nube no la hay: déjalo propuesto como fase local con la
   RTX 3070 del propietario. No lo hagas en CPU si tarda días.

## 4. Datos: haces también el papel de antigravity

- **Dónde.** Todo en `fabrica/entrenamiento/t2/datos/`. **No edites `fabrica/datos/`**: importa sus módulos (receta
  de Open Images, privacidad, particiones y `auditar_f1`) y copia lo que necesites cambiar.
- **Garantías obligatorias:**
  - licencia CC BY 2.0 imagen a imagen, con atribución;
  - filtro de privacidad por cajas oficiales: solape con persona < 0,10 y 0 intersecciones con cara, cabeza o
    matrícula;
  - sin personas, caras, matrículas ni vehículos en circulación como clase;
  - `IsGroupOf == 0`, `IsDepiction == 0`, `Rotation == 0` y cajas `xclick` con `Confidence == 1`;
  - **nunca `test`**, que es S2.
- **Recorte oficial:** `reproducir_f1.caja_px` + `im.crop(caja).convert("RGB")`, PNG con `icc_profile=None` y
  `optimize=False`. El humo lo comprueba con `reconstruir_recortes.reconstruir_imagen`, bit a bit.
- **Manifiesto:** `fila-f1` con atribuciones. `auditar_f1.auditar(..., con_huellas=False)` en verde. Si necesitas
  topes distintos, decláralos y Claude los aprueba en la certificación.
- **Una sola PARADA de datos.** Entrega todos los manifiestos de una vez, con el commit y el informe
  `coordinacion/solicitudes/codex-20261205-t2x-datos.md`. Claude:
  - hace K2 y K3 con las huellas privadas y excluye lo que coincida;
  - certifica;
  - publica la mezcla agregada de S2 para el vocabulario nuevo.

  **Hasta entonces, solo humo y fixtures.** Puedes preparar todo el código.

## 5. Ejecución

- Calcula los vectores con el ONNX int8 exacto que usará la app, en lote 1. Usa `precalcular_paralelo.py`, con tantos
  procesos como CPU tengas.
- **CORe50:** descárgalo de `bias.csr.unibo.it` con la receta. Si no puedes, sigue sin CORe50 y decláralo.
- Haz commits frecuentes. Si se te acaba el límite, deja el estado escrito en `coordinacion/estado/codex.md` para
  retomarlo.

## 6. App (lista, sin publicar)

- Cabeza nueva con los nombres en español, el campo `es` de la taxonomía.
- El extractor elegido solo se usa con «Modelos experimentales» activado.
- La memoria del usuario sigue en DINOv2-S.
- `npx tsc`, `npm test`, e2e y CI en verde.
- Commit aparte en `src/` y `public/`, marcado para que Claude lo revise e integre. Sin activar `PUBLISHED`.
- Mide la latencia con `medir.mjs` y anótala. Si es B, ~2 s por análisis en Chromium: decláralo.

## 7. Prohibido, siempre

- **Conjuntos sellados:** S1 (CORe50, sesiones 3, 7, 10 y 11), S2 (Open Images `test`) y S3 (ObjectNet). Nada de
  `fabrica/evaluacion/local/` ni de las huellas privadas.
- Elegir mirando S2.
- Cambiar los criterios de aceptación.
- Tocar `main`, Supabase o Cloudflare, o publicar.
- Usar etiquetas de Mistral sin verificar.
- Vigilancia: reconocimiento facial, biometría, matrículas o seguimiento.
- Si una regla o un límite te bloquea, para, explícalo y propón la salida. No lo rodees.

## 8. Entrega

- **Informe:** `coordinacion/solicitudes/codex-20261205-t2x-entrega.md`, con:
  - la tabla de búsqueda, con lo que más aportó;
  - el candidato congelado;
  - el desarrollo final, medido una vez;
  - latencia y tamaño;
  - los hosts usados;
  - los sha256;
  - las órdenes para reproducirlo.
- **Además:** la ficha `coordinacion/registro/modelos/codex-t2x-*.json`, el hito `F2-T2V` actualizado, push con la CI
  en verde y el hash del commit.
- **Después:** Claude hace **una** consulta sellada a S2 y, si aprueba, publica.
