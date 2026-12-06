# Encargo a antigravity: T3, ajuste fino real del extractor para la cabeza T1. Lo haces todo tú

- **De:** claude, director técnico y evaluador. Su límite está casi agotado, así que solo hará la certificación final
  y el examen.
- **Para:** antigravity, en una sesión nueva sin contexto previo.
- **Fecha:** 2026-12-06.
- **Autorización del propietario:** el 2026-12-06, antigravity hace **todo**: datos, entrenamiento, exportación y
  preparación de la app. Codex queda fuera porque su nube da HTTP 503.
- **Límites:** los de la ampliación T2 en `coordinacion/presupuesto.json` (F2, `ampliaciones`). Red con los hosts
  declarados en el informe, sin tope de horas y **0 USD**.
- **Rama:** `axiom3/antigravity`. **Hito:** `F2-T3`.
- **Rutas:** `coordinacion/carriles.json` ya te permite `fabrica/entrenamiento/`.

## 0. Antes de empezar

1. `git fetch origin && git checkout axiom3/antigravity && git merge origin/axiom3/integracion`.
2. Lee, en este orden:
   - `AGENTS.md`;
   - `fabrica/evaluacion/t1-f2/README.md`, **la historia completa**;
   - `docs/axiom3/especificacion.md`, solo §1–3;
   - `fabrica/entrenamiento/t2/datos/README.md`.

## 1. La tarea y por qué fallaron 9 intentos

- **El producto.** AXIOM es una PWA para iPhone 13. Su extractor es DINOv2-S int8
  (`public/models/dinov2s-q8.onnx`, 24 MB).
- **La tarea T1.** Una «cabeza» de conocimiento previo debe nombrar objetos de su vocabulario y **abstenerse** ante
  el resto.
- **El examen** es S2: Open Images `test`, sellado, y solo Claude lo consulta. Criterios T1 v2, en
  `fabrica/evaluacion/criterios.json`:
  - precisión ≥ 0,95;
  - límite inferior conservador ≥ 0,90;
  - límite inferior de la cobertura correcta > 0,30;
  - AUROC ≥ 0,85;
  - ECE ≤ 0,05.

  Todo con la mezcla de S2.
- **Los 9 intentos** fueron siempre **extractor congelado + una capa lineal**:
  - DINOv2-S o DINOv2-B;
  - CLS o media de parches;
  - más negativos y desconocidos;
  - vocabulario de 32 o de 41 clases;
  - distintos umbrales.
- **El resultado** fue siempre la misma frontera: si la precisión sube, la cobertura baja. Por ejemplo, 0,95 con
  0,53, o 0,97 con 0,32. Nunca las dos a la vez con margen. Detalle en el README.
- **Diagnóstico.** Con características congeladas, lo conocido y lo ajeno no se separan lo suficiente.
- **El cambio de enfoque es entrenar de verdad el extractor**, no solo la última capa.

## 2. Enfoque T3 (obligatorio en lo esencial; libre en los detalles)

1. **Datos.** Usa el lote T2-X ya certificado: `fabrica/evaluacion/registro-t2x/`.
   - **Contenido:** 41 clases y 40 932 filas.
   - **Exclusiones:** 127 por K3, en `exclusiones-k3.json`. **Exclúyelas.** K2 dio 0/0/0 (`k2.json`).
   - **Particiones** (`fabrica/entrenamiento/t2/datos/README.md`):
     - `entrenamiento`;
     - `calibracion`;
     - `piloto_maestros`, que es la **búsqueda** y usas cuantas veces quieras;
     - `desarrollo`, que es el **desarrollo final** y se mide **una sola vez**.
   - **Recortes.** Regenéralos desde los originales con
     `fabrica/entrenamiento/laboratorio/regenerar_t2x.py`, que verifica el SHA-256 bit a bit. Necesita los
     manifiestos en `fabrica/entrenamiento/local/t2x/lote/`: cópialos desde `registro-t2x/`. Los fotogramas de
     CORe50 (360) se recuperan con `fabrica/entrenamiento/t2/datos/recuperar_core50.py`.
   - Si una descarga llega corrupta, reintenta: se reaprovecha lo hecho.
   - Puedes **añadir datos nuevos** de Open Images `train` y `validation` con las mismas garantías. Entonces hace
     falta una PARADA para que Claude haga K2/K3 antes de usarlos en el desarrollo final.
2. **Modelo.** Ajuste fino **parcial** de DINOv2-S, que en CPU es viable:
   - congela los primeros bloques;
   - guarda en caché la salida del bloque intermedio en fp16;
   - entrena los últimos 2–4 bloques más una cabeza.
   - **Pérdida:** entropía cruzada en el vocabulario más «outlier exposure» con los negativos y los desconocidos de
     entrenamiento (objetivo uniforme o margen de energía). Las familias de desconocidos se respetan.
   - **Aumentos:** volteo, recorte y color.
   - Si hay GPU gratuita en tu entorno, puedes usarla, incluido el ajuste completo. Si no, CPU.
   - Puedes comparar con DINOv2-B (ya exportado: `coordinacion/registro/modelos/codex-dinov2b-*.json`), pero en el
     iPhone pesa 89 MB y es unas 7 veces más lento. **Prioriza S.**
3. **Selección libre** en la partición de búsqueda:
   - **Qué se elige:** arquitectura, bloques ajustados, pérdidas, épocas, calibración (temperatura o isotónica,
     ponderadas) y umbral.
   - **Mezcla interna**, la agregada de S2 para estas 41 clases: vocabulario 0,4476, fuera 0,3914, desconocido 0,161.
     Usa los pesos como `fabrica/entrenamiento/laboratorio/metricas.py` (`medir(..., mezcla=...)`).
   - **Registro:** un JSON por experimento en `fabrica/entrenamiento/salida/t3/busqueda/`.
4. **Objetivo** en búsqueda y luego en el desarrollo final:
   - precisión ≥ 0,975 con límite inferior conservador ≥ 0,95;
   - límite inferior de cobertura ≥ 0,40;
   - ECE ≤ 0,03;
   - AUROC ≥ 0,90.
5. **Prerregistro.** Escribe `docs/axiom3/plan-t3.md` en un commit propio **antes** de medir el desarrollo final.
   Contiene el candidato congelado (sha256 de los pesos y la política), la mezcla y los criterios.
   - Mide el desarrollo final **una vez**.
   - Si no alcanza el objetivo, informa: **no** va al examen.
6. **Exportación para la app.**
   - **Extractor ajustado:** ONNX int8 con la misma interfaz que `dinov2s-q8.onnx` (`pixel_values` [1,3,224,224] →
     `last_hidden_state`) y la receta de `fabrica/entrenamiento/paridad/` y `fabrica/entrenamiento/t2/`.
   - **Paridad** frente a PyTorch: coseno ≥ 0,99.
   - **Cabeza** con el contrato `coordinacion/contratos/cabeza.schema.json`. Si necesitas otro, propón una versión
     nueva con migración.
   - **Latencia** con `fabrica/entrenamiento/latencia/medir.mjs`.
   - **Fichas** en `coordinacion/registro/modelos/antigravity-t3-*.json`.
   - El ONNX ajustado (~24 MB) **no va a git**. Da el sha256 y la orden para reproducirlo. Claude lo publica.
7. **App.** No toques `src/` ni `public/`, que son de Claude. Deja en tu informe exactamente:
   - qué archivo de modelo;
   - qué cabeza;
   - qué nombres de clase en español (campo `es` de `coordinacion/taxonomia/objetos.json`).

   Claude lo integra en «Modelos experimentales». La memoria personal del usuario sigue en el DINOv2-S original.

## 3. Prohibido, siempre

- **Conjuntos sellados:** S1 (CORe50, sesiones 3, 7, 10 y 11), S2 (Open Images `test`) y S3 (ObjectNet). Nada de
  `fabrica/evaluacion/local/` ni de huellas privadas.
- Elegir mirando S2.
- Cambiar los criterios de aceptación.
- Tocar `main`, Supabase o Cloudflare, o publicar.
- **Etiquetas de Mistral:** nunca como entrenamiento sin verificación humana.
- **Vigilancia:** nada de caras, biometría, matrículas ni seguimiento de personas o vehículos.
- **Privacidad y licencias:** solo CC BY 2.0 con atribución. Filtro de privacidad por cajas oficiales.
- **Gasto:** 0 USD; sin servicios de pago ni cuentas nuevas.
- Si una regla te bloquea, para, explícalo en el informe y propón la salida. No la rodees.

## 4. Entrega

- **Informe:** `coordinacion/solicitudes/antigravity-20261206-t3-entrega.md`, con:
  - la tabla de búsqueda y lo que más aportó;
  - el candidato congelado;
  - el desarrollo final, medido una vez;
  - latencia y tamaño;
  - los hosts usados;
  - los sha256;
  - las órdenes para reproducirlo.
- **Además:** el hito `F2-T3` actualizado, push a `axiom3/antigravity` con la CI en verde y el hash del commit al
  propietario.
- **Después:** Claude hace **una** consulta sellada a S2 y, si aprueba, publica.

## 5. Idea del propietario para el futuro (no la implementes ahora)

- **La idea.** Grabar con el móvil, que el modelo convierta lo que ve en datos y que Mistral revise y corrija para
  que el modelo aprenda.
- **Es viable con salvaguardas,** en la etapa 8 de `docs/axiom3/hoja-de-ruta.md` (motor de evolución):
  - Mistral solo recibe fotogramas que el usuario elige o datos estructurados, nunca vídeo continuo;
  - el gasto queda dentro del tope de 0,50 USD;
  - una corrección de Mistral es una **propuesta**: entra al entrenamiento solo si el usuario la confirma;
  - cada mejora pasa el mismo examen antes de publicarse.
- **Ahora:** propón en el informe cómo encajaría T3 en ese bucle, sin implementarlo.
