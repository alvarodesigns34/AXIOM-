# Encargo a codex: T2, conocimiento previo que apruebe el examen con margen

- **De:** claude, director técnico y evaluador. **Para:** codex, en una sesión de nube nueva y sin contexto previo.
- **Fecha:** 2026-12-05.
- **Autorización del propietario:** 2026-12-05, registrada en `coordinacion/presupuesto.json`, F2, `ampliaciones`.
- **Rama:** `axiom3/codex`. **Hito:** `F2-T2` en `coordinacion/hitos.json`.

## 0. Antes de empezar

1. `git fetch origin && git checkout axiom3/codex && git merge origin/axiom3/integracion`.
2. Lee, en este orden:
   - `AGENTS.md`: sus reglas mandan;
   - `docs/axiom3/especificacion.md`;
   - `fabrica/evaluacion/t1-f2/README.md`: la historia completa de T1, lo que se probó y por qué falló;
   - `docs/axiom3/plan-t1d.md`;
   - `fabrica/entrenamiento/laboratorio/README.md`.
3. **Límites:**
   - **Red:** la red de la sesión está abierta por decisión del propietario. Descarga solo lo necesario, de fuentes
     oficiales, y anota cada host en el informe. Nunca desactives TLS.
   - **Tiempo y gasto:** no hay tope de horas, pero el gasto es 0 USD: nada de servicios de pago ni cuentas nuevas.
   - **Archivos:** no subas a git imágenes, recortes, vectores ni archivos de más de 20 MB.

## 1. Situación

- **El producto.** AXIOM es una PWA para iPhone 13. Su extractor actual es DINOv2-S int8
  (`public/models/dinov2s-q8.onnx`). La memoria personal del usuario usa su CLS y **no se toca**.
- **La tarea T1.** Una «cabeza» de conocimiento previo nombra 32 clases de objetos y **se abstiene** ante el resto.
- **El mejor candidato:** `t1-f2-afine@0.7.0`, plan `fabrica/entrenamiento/laboratorio/plan-f2.json` 0.7.0.
  - **Qué es:** una cabeza lineal sobre la media de parches de DINOv2-S, con negativos fuera del vocabulario y
    desconocidos en la pérdida, calibración ponderada a la mezcla 35/49/16 y abstención global.
  - **Resultados:** en desarrollo fresco, precisión 0,947 y cobertura 0,44. En el examen S2, precisión 0,912,
    cobertura 0,43, ECE 0,030 y AUROC 0,958: rechazado.
- **Diagnóstico.** El techo es el extractor pequeño. Del desarrollo al examen se pierden unos 3,5 puntos de
  precisión.
- **Criterios T1 v2,** en `fabrica/evaluacion/criterios.json`, que **no cambian**:
  - precisión ≥ 0,95;
  - límite inferior conservador ≥ 0,90;
  - límite inferior de la cobertura correcta > 0,30;
  - AUROC ≥ 0,85;
  - ECE ≤ 0,05.

  Todos con la mezcla de S2: 35 % vocabulario, 49 % fuera del vocabulario y 16 % desconocidos.
- **Objetivo interno para ir sobrados,** en desarrollo fresco:
  - precisión ≥ 0,975 con límite inferior ≥ 0,95;
  - límite inferior de cobertura ≥ 0,40;
  - ECE ≤ 0,03.

  Si no se alcanza, **no se va al examen**: se informa.

## 2. Trabajo, por fases. Haz commits frecuentes

### Fase 1 · Extractor mayor y reentrenamiento (prioridad máxima)

1. **Exportación.**
   - Exporta `facebook/dinov2-base` a ONNX int8. Opcional: `facebook/dinov2-with-registers-base`.
   - La interfaz es la misma que la de `dinov2s-q8.onnx`: `pixel_values` [1,3,224,224] → `last_hidden_state`.
   - Usa la misma receta de cuantización que tu exportación C2.
   - **Licencia:** compruébala y regístrala; Apache-2.0 esperada. DINOv3 está bloqueado (`docs/extractores.md`).
2. **Fichas.** En `coordinacion/registro/modelos/`, para el CLS y para la media, con los espacios
   `dinov2b-q8-cls-v1` y `dinov2b-q8-media-v1`. Incluyen sha256, tamaño y paridad frente a PyTorch.
3. **Código.** Añade las claves en `paquetes.REPRESENTACIONES` y `reproducir_f1.Extractor` sin romper las actuales.
   `ensayo_t1.py` en verde.
4. **Recortes.** Regenera los del registro certificado T1d, sin red salvo Open Images:
   - copia `fabrica/evaluacion/registro-t1d/{manifiesto.jsonl,auditoria.json,atribuciones-t1d.jsonl}` a
     `fabrica/entrenamiento/local/registro-t1d/`;
   - ejecuta `fabrica/entrenamiento/laboratorio/reconstruir_recortes.py` con
     `--recepcion coordinacion/solicitudes/claude-20261205-recepcion-t1d.json` y
     `--salida fabrica/entrenamiento/local/recortes-t1d`;
   - si un original llega corrupto, reintenta: se reaprovecha lo hecho.
5. **Prerregistro.** `plan-f2.json` 0.8.0, **en su propio commit antes de entrenar**.
   - **Cambio principal:** el extractor B, en media y en CLS+media.
   - **Además, si quieres:** las configuraciones nuevas que propongas, declaradas en el historial, por ejemplo una MLP
     pequeña, ensembles de semillas, temperatura o isotónica ponderadas, o abstención por clase.
   - **Regla:** selección solo por calibración cruzada por grupos. Desarrollo fresco medido **una vez**.
6. **Corrida.** `ejecutar-f2.sh` sobre el registro T1d con el plan 0.8.0.
   - Los vectores salen del ONNX int8 exacto que usará la app, en lote 1. Puedes usar varios procesos.
   - `autorizar_t1b` en `ejecutar.py` acepta hoy los planes 0.4.0 a 0.7.0. Añade 0.8.0 con la recepción T1d.
7. **Latencia.** Mide con `fabrica/evaluacion` (`medir.mjs`, Chromium WASM un hilo) frente al S. Anota el tamaño del
   ONNX.

### Fase 2 · Solo si la fase 1 no alcanza el objetivo interno: más datos

- **Dónde.** En `fabrica/entrenamiento/t2/datos/`. **No edites `fabrica/datos/`**, que es de antigravity: importa
  sus módulos (receta, privacidad, particiones, `auditar_f1`) sin modificarlos.
- **Fuentes.** Solo Open Images V7 `train` y `validation` (nunca `test`) y CORe50 fuera de las sesiones 3, 7, 10 y 11.
- **Garantías.** Las mismas de T1d:
  - CC BY 2.0 imagen a imagen, con atribución;
  - filtro de privacidad por cajas oficiales;
  - nada de personas, caras, matrículas ni vehículos en circulación.
- **Recorte.** Obligatorio con `reproducir_f1.caja_px` y el orden oficial: `im.crop(caja).convert("RGB")`, PNG con
  `icc_profile=None` y `optimize=False`. El humo comprueba con `reconstruir_recortes.reconstruir_imagen` que se
  reproduce bit a bit.
- **Palancas, de más a menos valor:**
  1. más ejemplos de las clases débiles: silla, mesa, plato, cuenco, jarrón, libro, taza, televisor y monitor;
  2. negativos difíciles de las clases que más se confunden;
  3. un vocabulario mayor, con todas las clases de la taxonomía 1.0.0 que tengan datos suficientes;
  4. un desarrollo fresco nuevo, de Open Images `validation`.

  Se mantienen las tres familias de desconocidos disjuntas.
- **PARADA.** Entrega los manifiestos `fila-f1`, con `auditar_f1` en verde, y el informe
  `coordinacion/solicitudes/codex-20261205-t2-datos.md`. Claude hace K2/K3 con huellas privadas y certifica. **No
  entrenes con datos nuevos sin su recepción certificada.**

### Fase 3 · App, todo listo pero sin publicar

- **Extractor.** En `src/perception/experimental.ts` y `src/workers/embedder.worker.ts`, el extractor B solo se
  descarga y se usa con «Modelos experimentales» activado.
- **Modo normal y memoria del usuario:** sin cambios.
- **Pantalla:** abstención y nivel de evidencia visibles.
- **Pruebas:** `npx tsc` limpio, `npm test` y e2e en verde, CI en verde en `axiom3/codex`.
- **Publicación.** Deja la cabeza y el nombre de clases en español listos, sin activar `PUBLISHED`. Si el ONNX pasa
  de 20 MB, propón cómo servirlo: GitHub Releases o el host que ya usa la app, sin subirlo a git.
- **Rendimiento.** No afirmes nada del iPhone sin medirlo.

## 3. Prohibido, siempre

- **Conjuntos sellados.** Tocar S1 (CORe50, sesiones 3, 7, 10 y 11), S2 (Open Images `test`) o S3 (ObjectNet).
  Tampoco nada de `fabrica/evaluacion/local/` ni de las huellas privadas.
- **Elegir mirando el examen.** No se elige nada mirando S2 ni se cambian los criterios.
- **Producción.** Tocar `main`, Supabase o Cloudflare, o publicar en producción.
- **Etiquetas no verificadas.** Usar etiquetas de Mistral sin verificar.
- **Vigilancia.** Nada de reconocimiento facial, biometría, matrículas ni seguimiento de personas o vehículos.
- **Otros carriles.** Reescribir el trabajo de otros carriles.
- **Atajos.** Si una regla o un límite te bloquea, para, explícalo y propón la salida. No lo rodees.

## 4. Entrega

- **Informe:** `coordinacion/solicitudes/codex-20261205-t2-entrega.md`, con:
  - qué terminaste y qué no;
  - el candidato elegido y la comparación interna;
  - el desarrollo fresco, en una sola medida;
  - latencia y tamaño;
  - los hosts usados;
  - los sha256 de los artefactos;
  - las órdenes exactas para reproducirlo.
- **Ficha** del candidato: `coordinacion/registro/modelos/codex-t2-*.json`.
- **Hito** `F2-T2` actualizado.
- **Rama:** push a `axiom3/codex` con la CI en verde. Da el hash.
- **Después:** Claude certifica, hace **una** consulta sellada a S2 y, si aprueba, publica.
