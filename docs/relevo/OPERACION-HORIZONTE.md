# Relevo · Operación Horizonte (2026-12-10)

> **Documento de entrada de la sesión nueva.** Lo escribió Claude Code al cerrar la sesión anterior, que quedó demasiado
> larga. El mandato completo del propietario, copiado literalmente, está en [`MANDATO-HORIZONTE.md`](MANDATO-HORIZONTE.md):
> léelo entero.
>
> **No te fíes de este documento sin comprobarlo.** Cada cifra lleva la fecha y la fuente de donde salió; vuelve a
> verificarlas en el repositorio y en el servidor antes de actuar. Si algo de aquí no coincide con lo que observes,
> manda lo observado y corrige este documento.

---

## 1. Reglas que no cambian (resumen; detalle en el mandato, `AGENTS.md` y `CLAUDE.md`)

- **Idioma.** Todo en español: código, comentarios, interfaz, documentación, commits y respuestas al propietario.
- **Repositorio.**
  - Nunca subas a git binarios de más de 20 MB ni secretos.
  - No incluyas identificadores de modelo de Claude en commits ni en documentos.
  - Los commits terminan con los trailers que indique la sesión.
- **Ramas.**
  - Se trabaja en la rama `claude/*` que asigne la sesión.
  - `main` es producción. Se actualiza por avance rápido (`git push origin HEAD:main`) y solo después de pasar la batería
    completa (§6).
  - El mandato del propietario autoriza a publicar en `main` lo que supere las pruebas.
- **Carriles.**
  - No edites `fabrica/datos/` (antigravity) ni `fabrica/entrenamiento/` (codex). La excepción registrada es
    `fabrica/entrenamiento/t6/`, que es de Claude.
  - Las entregas de otros carriles se integran, no se reescriben.
- **Conjuntos sellados.** Nunca se tocan `fabrica/evaluacion/sellado/`, `fabrica/evaluacion/local/`, las sesiones 3, 7,
  10 y 11 de CORe50 ni el test de Open Images, ni para entrenar ni para calibrar.
- **Privacidad.**
  - Nada de reconocimiento facial, biometría, identificación o reidentificación de personas, lectura de matrículas ni
    seguimiento individual persistente.
  - En Calle agregada no se guardan ni se envían fotogramas, miniaturas ni trayectorias individuales.
  - Lo que el mandato §5.2 sí autoriza es la detección local y anónima de la categoría «persona», con conteos y densidad
    agregados. Las imágenes que salgan hacia Mistral desde Calle agregada tienen que ir anonimizadas.
- **Supabase.** Solo se toca el proyecto `waywemumfoperzdxzmxm`. Se conservan las políticas RLS y los topes económicos.
  Las claves de Mistral están únicamente en el servidor.
- **Dinero.** No se compran créditos, servicios ni planes, y no se crean cuentas.
- **Modelos.** No se publica ningún modelo sin verificar su SHA-256, su licencia, su procedencia y su compatibilidad, y
  sin superar al anterior con criterios fijados antes de medir y en una evaluación independiente.
- **Dispositivos.** No digas que algo está probado en un iPhone o iPad físico si no ha ocurrido. Las capturas hechas
  con Playwright son emulación y se declaran como tal.

## 2. Estado de GitHub (comprobado el 2026-12-10 al cerrar la sesión)

- **`origin/main` = `59de58b`**, la documentación de la Etapa 20. La CI de `main` pasó en verde con ese commit (verify y
  publish).
- **La rama `claude/sleepy-cerf-7tjvqk` va por delante de `main`.** Estos commits **no están en main**:
  - `805f3bf`: T6 `datos.py` muestrea train solo entre imágenes con cajas.
  - `570ef5a`: T6 v2 sin mejora significativa, más `comparar_cabezas.py`, los resultados y la documentación.
  - El commit de este relevo (`docs/relevo/`).
  - Ninguno cambia la app, solo la fábrica y la documentación. Se pueden integrar en `main` con la batería completa en la
    primera publicación de la sesión nueva.
- **Otras ramas remotas** que no son de esta campaña (no las borres):
  - `axiom/evolucion`, `axiom/profundidad`, `axiom/prototipo-local`;
  - `axiom3/antigravity`, `axiom3/claude`, `axiom3/codex`;
  - `axiom3/integracion` (`e1f1280`);
  - `claude/kind-cannon-elaurr` (`e1f1280`).
- **Rollback.** Cada etapa publicada es un avance rápido de `main`. Para volver atrás basta un
  `git revert` del rango o volver a publicar el commit anterior. La Edge Function se despliega por versiones (v21 ahora;
  v20 es la anterior, con el tope de 9 000 tokens).

## 3. Servidor y presupuesto (consultado en Supabase el 2026-12-10 al cerrar)

- **Edge Function `axiom` v21**, `handlerVersion` `axiom-edge-7`, `verify_jwt: false`, con el código de
  `supabase/functions/axiom/{index.ts,handler.js}`.
  - No hay CLI de Supabase en el contenedor: se despliega con la herramienta MCP `deploy_edge_function`, que recibe los
    dos ficheros completos.
  - Modos de la app: identify / scene / chat / investigate / agent_step / briefing.
  - Modos de la fábrica (cabecera `x-axiom-action: fabrica` más el token de la fábrica): vocabulario / etiquetar /
    informe / agente.
  - Todo va a `mistral-large-4-0` con `reasoning_effort` bajo en informes y medio en agente e investigación.
  - Topes de salida: 10 000 tokens en informes, 3 400 en agente e investigación y 2 200 en el resto.
- **Miembros (`axiom_members`).**
  - Cuenta del propietario: `external_enabled = true`, budget 2 160 554 µUSD, **spent 630 344 µUSD** (incluye lo gastado
    por la fábrica), reserved 0.
  - Cuenta de prueba: `external_enabled = false`, spent 80 630 µUSD.
- **Tope global:** `global_budget_microusd` = **2 241 184**.
  - Gasto global: 630 344 + 80 630 = **710 974 µUSD**.
  - **Margen: 1 530 210 µUSD (1,530210 USD).**
  - Como quedan más de 0,75 USD, la condición del propietario dice que **no** se amplía a 2,00 USD.
- **Fábrica.**
  - Tope `fabrica_cap_microusd` = **1 948 245**.
  - Gasto contado por `axiom_fabrica_status` (filas `fabfab%` más reintentos archivados): **408 192 µUSD**.
  - **Corrección al mandato:** el mandato da 0,365119 USD, que era la cifra del 2026-12-10 a las 01:50. Después se
    gastaron 43 073 µUSD en la prueba real del informe con afirmaciones y unos 10 000 µUSD en pruebas previas.
- **Reservas y estados.**
  - Reservas pendientes (`status = 'reserved'`): **0**.
  - Estados en `axiom_usage`: done 122, uncertain 8, failed 1.
- **Configuración.**
  - Claves de `axiom_private.config`: `owner_email`, `mistral_enabled` (true), `initial_budget_microusd`,
    `enroll_attempts`, `enroll_claimed`, `fabrica_token_hash`, `global_budget_microusd`, `fabrica_cap_microusd` y
    `campana_2026_12_09`.
  - `campana_2026_12_09` registra la autorización de 1,75 USD y sus bases: global 491 184, fábrica 198 245 y propietario
    410 554.
- **Token de la fábrica.**
  - El token en claro solo existía en el contenedor anterior (`local/t6/.fabrica_token`, fuera de git) y **no se
    transfiere**. Para usar la fábrica en la sesión nueva:
    1. Genera un token aleatorio de 48 caracteres o más.
    2. Guárdalo en `local/t6/.fabrica_token` (ignorado por git; nunca en un commit ni en un mensaje).
    3. Actualiza el hash con SQL:
       `update axiom_private.config set value = to_jsonb('<sha256 hex de "axiom-fabrica:" || token>'::text) where key = 'fabrica_token_hash';`
  - Esto invalida el token anterior, y es lo correcto. El cliente es `fabrica/entrenamiento/t6/profesor.py`, función
    `consultar()`.
- **Diferencia entre presupuesto interno y saldo real.** Estos contadores son el presupuesto interno de AXIOM. El saldo
  real de la cuenta de Mistral no se puede consultar desde aquí y no es lo mismo.

### Coste registrado de Mistral en la campaña (fábrica)

| Experimento | µUSD |
|---|---:|
| Pilotos del profesor con Small (112 imágenes) | ≈ 10 220 |
| Large 4 con el razonamiento por defecto: 4 intentos cortados por longitud | 51 288 |
| Large 4 con razonamiento bajo, 32 imágenes | 105 366 |
| Etapa 20: pruebas del informe con afirmaciones (incluida una completa de 43 073) | ≈ 43 073 + ≈ 10 000 |

## 4. Experimentos y su estado

### T6 (vocabulario abierto: cabeza lineal sobre SigLIP 2, 1449 conceptos)

- **Publicada: 1.2.0** (`7630a1f`). Sirve `public/models/cabezas/` con el SHA-256 del repositorio. Usa recortes de caja
  con peso 0,5.
- **v2: entrenada y descartada** (`570ef5a`). Detalle en `experiments/resultados/t6-v2-comparacion-2026-12-10.json`.
  - **Comparación** sobre la misma mitad B de la validación v2 (3 437 imágenes, 260 clases evaluables), con bootstrap
    pareado de 500 repeticiones:

    | Métrica | Diferencia v2 − 1.2.0 | IC95 |
    |---|---:|---|
    | mAP | +0,004 | [−0,001, +0,011] |
    | Top-1 | +0,2 puntos | [−0,5, +0,9] |
    | Precisión multietiqueta | +0,4 puntos | [−0,1, +0,9] |
    | Cobertura | −0,008 | [−0,014, −0,002] |

  - **Contaminación:** 0 ids compartidos y 0 casi duplicados (coseno > 0,98) entre train v2 y validación v2.
  - **Distribución de clases** en train v2: 15 631 imágenes y 15 937 recortes; mediana de 24 positivos por clase;
    **87 clases con menos de 5**.
  - En la validación v2 hay 237 clases con menos de 5 positivos y 6 clases que no tienen ninguno en train.
  - **Fallo del primer intento v2.** 11 357 de 20 116 imágenes de train dieron 404: el bucket público
    `open-images-dataset` solo sirve las 1 743 042 imágenes de train «con cajas». Se corrigió `datos.py` para muestrear
    solo entre ellas antes del muestreo por clase. Además, solo en ellas se aplican el veto de personas por cajas y la
    comprobación de rotación. Toda la validación (41 620 imágenes) tiene cajas.
- **Discrepancia documental sobre el sesgo de la validación de 1.2.0, reconstruida.**
  1. Fallo de origen: hasta el 2026-12-10, `datos.py` comparaba la confianza como texto (`conf == "1"`) y descartaba los
     positivos escritos «1.0» (el 85 %).
  2. La **1.1.0** corrigió las **etiquetas** de las imágenes ya elegidas (`corregir_etiquetas.py`). La **selección** de
     imágenes, en cambio, seguía hecha con el criterio erróneo: el muestreo de hasta K positivos por clase solo veía las
     filas «1».
  3. Por eso un texto intermedio decía que las métricas de la 1.2.0 «se midieron sobre una mitad B sesgada». Es correcto
     como descripción de la selección.
  4. Se midió el efecto: con la validación v2, cuya selección es numérica y no está sesgada, la 1.2.0 da mAP 0,887 y
     top-1 97,0 %. Las cifras publicadas sobre la B antigua eran 0,878 y 96,3 %.
  5. **Conclusión vigente:**
     - las cifras de la 1.0.0 (mAP B 0,696; top-1 78,5 %) están **retiradas**, porque se obtuvieron con etiquetas
       erróneas;
     - las de 1.1.0 y 1.2.0 sobre la B antigua son válidas como estimación, y la medición sin sesgo las confirma;
     - la referencia de comparación a partir de ahora es la **mitad B v2**.
  6. Las mitades A y B se reparten por el SHA-256 del id, así que un mismo id cae siempre en la misma mitad. La A
     antigua, donde la 1.2.0 eligió época y umbrales, nunca se solapa con la B v2.
  7. **Por confirmar en la sesión nueva:** que ningún documento siga diciendo otra cosa. Revisa `docs/ESTADO-CLAUDE.md`,
     `docs/CONTINUACION.md`, `coordinacion/estado/claude.md` y `experiments/resultados/t6-vocab-siglip2-1.2.0.json`.
- **Profesor Mistral** (Etapa 19). Comparado con las etiquetas verificadas en 32 imágenes de train:

  | Configuración | Sensibilidad | Especificidad | Precisión |
  |---|---:|---:|---:|
  | Large 4, 4×640 | 0,827 | 0,667 | 0,915 |
  | Small, 8×448 | 0,481 | 0,750 | 0,893 |

  **Decisión:** sus etiquetas no se usan como supervisión, porque su precisión queda por debajo de la de la cabeza
  (≈ 97 %). Su aportación como «profesor» **no está demostrada**, y el mandato §6 pide replantear su papel.

### Movimiento (Etapa 20)

- `src/perception/egomotion.ts`:
  - el desplazamiento global solo cuenta como paneo con respaldo neto por bloques en una rejilla de 3×3
    (`blockSupport`);
  - las fotos del banco no cambian: F1 0,974 en validación.
- Barrido sintético: 0 paneos falsos de 360 frente a 1 sin la regla. **Efecto pequeño.**
- Banco de 24 vídeos: sin mejora significativa.
- **Límite conocido:** un objeto sobre un fondo totalmente uniforme se lee como paneo.
- No hay velocidades físicas sin una referencia espacial.
- Resultados en `experiments/resultados/movimiento-egomovimiento-2026-12-10.json`.

### Informe con afirmaciones (Etapa 20, Edge v20/v21)

- Prueba real desde la fábrica: grabación real de 15,7 s, Large 4, 43 073 µUSD.
  - 8 afirmaciones bien tipadas.
  - Descartó la provisional falsa puesta a propósito («piano»).
  - Corrigió la detección local «camión» → coche aplastado.
  - Usó 8 147 tokens de salida; por eso el tope sube a 10 000.

## 5. Qué hay implementado (mapa rápido; compruébalo en el código)

- **App** (`src/`): Preact + TS + Vite, PWA con service worker.
  - Paneles en `src/ui/`: App, Assistant, Briefing, Evolution, Focus, Investigate, Lab, Memory, OntologyGraph,
    ScanLanes, Scene, Settings, Teach, ZoneCanvas y AskRecording.
- **Percepción** (`src/perception/`):
  - modelos y workers;
  - DINOv2-S en dos variantes: base y T3/T4 con su cabeza;
  - SigLIP 2 Q4 con la cabeza T6 de vocabulario;
  - detector y embedder MediaPipe (tflite);
  - profundidad, OCR, egomovimiento, seguimiento genérico (`tracking.ts`), poca luz y calidad de captura.
- **Inteligencia** (`src/intelligence/`):
  - observador y grabación: `observer.ts`, `recorder.ts`, `video.ts`, `videoscan.ts`;
  - análisis progresivo: `progressive.ts`, `livecheck.ts`;
  - informe: `briefing.ts`, con hojas de contacto, afirmaciones y revisión de lo provisional;
  - preguntas sobre la grabación: `askvideo.ts`;
  - agente con 18 herramientas: `agent.ts`, `tools.ts`;
  - hipótesis, reglas, ontología, fuentes CSV, verificación de cifras (`verify.ts`, `auditNumbers`) y almacén.
- **Memoria** (`src/memory/`): IndexedDB, conocimiento y explicaciones.
- **Aprendizaje** (`src/learning/`).
- **Laboratorio** (`src/lab/`): medidas físicas con referencia.
- **Nube** (`src/cloud/`): cliente de la Edge Function, autenticación Supabase y sincronización.
- **Borde Cloudflare:** `https://axiom.alvarodesigns34.workers.dev/`, espejo de modelos. Los ONNX de más de 20 MB se
  sirven en partes de 15 MB (`scripts/dividir-modelo.mjs`).
- **Historial por etapas:** `docs/ESTADO-CLAUDE.md` (Etapas 16–20) y `coordinacion/estado/claude.md`.

## 6. Pruebas y batería de publicación

En el último estado, el 2026-12-10 con `59de58b`, toda la batería pasó en verde:

| Comando | Resultado |
|---|---|
| `node scripts/axiom3/validar.mjs` | OK; avisa de que no hay historia completa de git |
| `npx tsc --noEmit -p .` | limpio |
| `npm test` | 165/165 |
| `node --test legacy/v03/test/*.test.js` | 12/12 |
| `npm run build` | OK |
| E2E: `AXIOM_CHROMIUM=/usr/bin/google-chrome AXIOM_WEBKIT=0 npx playwright test --trace off --reporter=line` | 42 pasan y 2 se omiten por diseño |

Notas sobre las pruebas:
- En el contenedor anterior, WebKit no se ejecutaba (`AXIOM_WEBKIT=0`). Compruébalo de nuevo: el mandato pide Safari
  WebKit si está disponible.
- Las E2E usan la vista previa de la build en el puerto 3101. El servidor de desarrollo (raíz `src`) sirve los módulos en
  `/intelligence/...`.

## 7. Errores conocidos, limitaciones y lo no verificado

1. **Nada se ha probado en un iPhone 13 ni en un iPad A16 físicos.** Todo es emulación con Playwright. El checklist
   está en `docs/validacion.md`.
2. **La lectura de Mistral durante la grabación (`livecheck`) y las preguntas sobre la grabación (`AskRecording`)
   nunca se han usado con una sesión real de la app.** Solo se han probado con simulaciones y desde la fábrica.
3. El informe de vídeo ve **hojas de contacto y unos pocos fotogramas**, no la grabación entera. **No hay medida de
   cobertura temporal.** El mandato §4.3 pide revisión por segmentos con memoria y cobertura medible.
4. **No hay detección genérica de personas** con conteo y densidad agregados (mandato §5.2). El modo Calle agregada
   actual cuenta objetos y flujos sin guardar trayectorias.
5. **Egomovimiento:** el fondo uniforme se lee como paneo. En el banco de vídeo, las escenas «paneo con objeto» dan unas
   11 pistas espurias por vídeo.
6. **T6:** 87 clases con menos de 5 positivos en train. Las probabilidades no están calibradas (ECE ≈ 0,2), así que la
   app usa umbrales y no muestra la probabilidad.
7. **El propietario no está satisfecho con el diseño visual actual** (mandato §3). No hay una auditoría con capturas de
   toda la app en los tres dispositivos.
8. **Datos locales.** `local/` (11 GB en el contenedor anterior) no está en git y **no se transfiere**. Contenía:
   - `local/t6/meta`: CSV de Open Images, 5,4 GB;
   - `local/t6/img`: 2,4 GB;
   - los vectores `vectores/` y `vectores_v2/`;
   - las cabezas candidatas;
   - los vídeos del banco de movimiento.

   Se pueden regenerar con las recetas:
   - `fabrica/entrenamiento/t6/datos.py --conceptos vocabulario --salida local/t6/conjunto_v2.json`; cuidado, necesita
     `local/t6/vocabulario.json` y los CSV de `meta`;
   - `vectorizar.py`;
   - `local/t6/descargar_modelos.sh`, cuyo equivalente está en `fabrica/entrenamiento/t6/`;
   - `python3 -I experiments/movimiento/gen_videos.py`.

   Antes de reentrenar, comprueba qué falta. Lo pequeño y caro de regenerar (`vocabulario.json` curado con Mistral, la
   receta de descarga de modelos, las respuestas del profesor y los informes de las cabezas) se guardó en git, en
   [`fabrica/entrenamiento/t6/instantanea/`](../../fabrica/entrenamiento/t6/instantanea/LEEME.md).

## 8. Decisiones técnicas que conviene recordar

- Large 4 con el razonamiento por defecto o «medium» gasta toda la salida razonando y no escribe el JSON. En informes se
  usa «low». El proveedor no admite «none».
- `auditNumbers` trata como triviales los enteros ≤ 10. El servidor y el cliente verifican cada cifra citada contra los
  datos, e `intervalText` comprueba los intervalos de cada afirmación.
- La fábrica no reintenta los cortes por longitud ni los errores 4xx.
- `axiom_reserve` borraba filas al reintentar. Ahora se archivan en `axiom_private.usage_archive` (migración v7), y por
  eso el gasto documentado antes era más bajo que el real.
- En el HUD, las animaciones con `transform` estropean `backdrop-filter`; las notas en directo van sin animación.

## 9. Prompt inicial para la sesión nueva

El texto que se envió como primer mensaje de la sesión nueva está en [`PROMPT-INICIAL.md`](PROMPT-INICIAL.md).

## 10. Segunda sesión (2026-12-10, tarde): verificación y avance

**Verificado al empezar** (coincidía con este relevo):
- `origin/main` = `925fc46`;
- presupuesto: global 2 241 184 µUSD, gastado 710 974, margen 1 530 210, 0 reservas pendientes;
- Edge v21 idéntica byte a byte al repositorio;
- 165/165 pruebas unitarias, 12/12 legacy, build correcta y E2E con 42 pasadas y 2 omitidas.

**Cambios** (rama `claude/horizonte`):
- **Personas anónimas** (§5.2):
  - conteo, densidad y reparto por tercios agregados por tramos de 5 s;
  - tapado denso de personas en toda imagen hacia Mistral;
  - medido en 200 imágenes de la validación de Open Images: especificidad 0,90, error de conteo 0,96, y el 91 % de las
    personas tapadas al 90 % o más.
  - Calle agregada sigue sin enviar fotogramas, porque un 9 % de las personas se escapa al tapado.
- **Revisión temporal exhaustiva** (§4.3):
  - `src/intelligence/review.ts`, `src/ui/ReviewPanel.tsx` y Edge v22 `axiom-edge-8` con el modo `review` (fábrica:
    `revision`);
  - la documentación oficial de Mistral confirma un máximo de 8 imágenes por petición, que no hay entrada de vídeo en
    los modelos de chat y que Clipstral solo produce *embeddings*.
- **Fallo corregido**: al importar un vídeo solo se analizaban los primeros 30 s y la sesión quedaba en 30 s sin avisar.
- **Rediseño en curso**: identidad «Observatorio» por tokens (tema oscuro, WCAG AA con axe) y portada nueva. Detalle en
  `docs/horizonte/auditoria-visual.md`.
- **Token de la fábrica**: se regeneró (hash en `axiom_private.config`; el token en claro está en
  `local/t6/.fabrica_token`, fuera de git) y se invalidó el anterior.

**Prueba real de la revisión completa** (`experiments/resultados/revision-temporal-real-2026-12-10.json`). Se hizo con
un montaje de 90 s a partir de fotos de Open Images, con la verdad conocida. **Es un solo caso y no es concluyente.**

| | Método anterior (3 hojas + informe) | Revisión completa |
|---|---|---|
| Cobertura visual (±1 s) | 69 % | 100 % |
| Fotogramas vistos | 36 | 104 |
| Cortes localizados (±2,5 s) | 5/5 | 5/5 |
| Aparición y desaparición del gato | ✓ / ✗ | ✓ / ✓ |
| Coste | 42 041 µUSD | 136 709 µUSD |

**Presupuesto tras la sesión** (consultado en Supabase):
- gasto global: 1 084 781 µUSD;
- margen: **1 156 403 µUSD**;
- reservas pendientes: 0.

Esta sesión gastó 373 807 µUSD, todo en las dos ejecuciones reales de la revisión; la primera destapó el recorte de 30 s
al importar. El margen sigue por encima de 0,75 USD, así que no se amplía.

**Publicado en `main`**: `9f11550`, por avance rápido desde `925fc46`. La CI de GitHub quedó en verde: AXIOM (verificación
y publicación) y coordinación. Para volver atrás, se vuelve a publicar `925fc46` y se despliega la Edge v21 desde git.

**Siguientes pasos por impacto:**
1. iPad y escritorio con distribuciones propias (el escritorio ancho sigue desaprovechado).
2. Rediseñar el HUD de la cámara y el informe.
3. Revisar el ruido de eventos con una escena casi fija.
4. Arreglar el toque en la etiqueta del foco.
5. Auditar Enseñar, el agente, la sincronización y el laboratorio.
6. Ampliar el banco de vídeo con grabaciones reales y más casos (ahora hay n = 1).
7. Usar Mistral para analizar fallos de T6 en sus 87 clases con pocos positivos.

## 11. Tercera fase (2026-12-11): inteligencia, validación y producto

**Estado inicial comprobado.**
- `main` en `58cfcd7`. Producción servía la misma build que el repositorio.
- Presupuesto: gasto global 1 084 781 µUSD, margen 1 156 403 µUSD y 0 reservas.
- El saldo real de la cuenta de Mistral no se puede consultar desde aquí: no hay un punto de la API accesible con la clave
  del servidor. No se confunde con el presupuesto interno.

**Hecho y validado (emulación Chromium salvo que se diga otra cosa).**
- **Estética.** Se retira el tema oscuro, que al propietario le pareció peor, y se vuelve a la base clara.
  - Barra de Investigar en 3×2 en iPhone.
  - Textos sin frases grandilocuentes ni jerga.
  - Accesibilidad: axe WCAG 2.2 AA sin infracciones en la batería E2E.
- **Cobertura honesta de la revisión.** Ya no se dice «100 %». Se separan:
  - la duración;
  - el tiempo representado por los tramos;
  - los fotogramas vistos;
  - la cobertura estimada (±0,5 s por fotograma);
  - el hueco máximo;
  - los intervalos sin analizar.
  Con un fotograma cada 1,5 s, la cobertura estimada es del 67 % (prueba unitaria).
- **Selección de fotogramas.** Los tramos sin cambios según la cronología local se aclaran (1 de cada 3, hueco máximo de
  3 s) y se declara el ahorro.
- **Modo foto.** La etiqueta del detector no se podía tocar por dos motivos: era texto inerte y quedaba bajo el panel
  inferior. Corregido, con una prueba E2E nueva (`test/e2e/etiqueta.spec.ts`).
- **Eventos en escenas quietas** (20 s, `experiments/resultados/eventos-escena-quieta-2026-12-11.json`):
  - tráfico: de 78 eventos y 30 trayectorias a 1 evento y 10;
  - gato: de 6 eventos a 1.
- **Relaciones espaciales locales** (`src/perception/relations.ts`, `experiments/resultados/relaciones-espaciales-2026-12-11.json`):
  - evaluadas con las relaciones anotadas de la validación de Open Images, mitad A para ajustar y mitad B para informar;
  - «encima de»: F1 de 0,11 a 0,68 (precisión 0,60, por eso se muestra como «probable»);
  - «contiene»: precisión 1,00 y recall 0,48;
  - se ven en la hoja Escena y van en la cronología del vídeo.

**Pendiente y por qué.**
- **Validación con vídeos reales continuos: bloqueada.**
  - Los hosts de vídeos libres están fuera de la lista de red permitida.
  - Wikimedia (el único permitido) devuelve 429 a las descargas: su política pide un contacto en el identificador del
    cliente, y no se envían datos del propietario sin permiso.
  - Alternativas:
    - que el propietario grabe 3–4 vídeos reales con la app y los deje en `local/` o en el dispositivo;
    - o que autorice un contacto para Wikimedia o un host adicional.
- **Relaciones con las cajas del detector** (no las verdaderas): sin medir.
- **T6, 87 clases con menos de 5 positivos:** sin avance. Los datos de `local/` no se transfirieron y regenerarlos exige
  descargar unos 8 GB de Open Images.
- **Clipstral:** sin evaluar. La Edge no tiene ruta de embeddings y añadirla es otra llamada de pago. Su valor sería la
  búsqueda en vídeo, no el análisis.
- **Pruebas en iPhone 13 y en iPad A16 físicos:** ninguna.

## 12. Cuarta fase (2026-12-11): estética de iPhone e iPad, inteligencia híbrida y pendientes

**Estética (emulación Chromium; no hay hardware físico).**
- iPad en vertical: paneles centrados de iPadOS en vez de hojas de iPhone estiradas, e Investigar a ancho completo
  (antes se quedaba en 430 px y su cabecera se rompía).
- Informe sin cajas anidadas: las métricas van en rejilla con filetes y en lenguaje llano («Ritmo: constante»,
  «Datos usados: 1 grabación», velocidades en anchos de imagen por segundo).
- Objetivos táctiles de 44 pt en la navegación del estudio y tipografía de 16 px en iPad.

**Inteligencia.**
- **Comprobar con Mistral** (Edge v23, `axiom-edge-9`, modo `verify`).
  - Funcionamiento: Mistral verifica lo que T6 afirma o casi afirma (banda de 3, 15 candidatos) y lo que ve el detector.
  - Medido en 80 imágenes de la validación de Open Images, con la verdad verificada por humanos:
    `experiments/resultados/hibrido-t6-mistral-2026-12-11.json`.

    | | Precisión | Recall | F1 |
    |---|---|---|---|
    | T6 sola | 0,969 | 0,130 | 0,229 |
    | Con verificación | 0,946 | 0,265 | 0,414 |

  - Controles falsos marcados: 3 de 158. Coste: unos 0,0023 USD por imagen.
  - Está en Escena y en Interpretación. La imagen sale con las personas tapadas; si no se puede tapar, no sale.
- **Relaciones con el detector real** (`experiments/resultados/relaciones-detector-*.json`).
  - El cuello de botella es el detector: con umbral 0,4 solo ve los dos objetos en 10 de 46 pares «encima».
  - Con 0,3 solo para las relaciones, los aciertos pasan de 4 a 7 y los falsos se quedan en 1 de 28.
- **Foco en pantallas anchas.** Un objeto mayor que el visor (el gato que llena la foto) se ignoraba porque se exigía un
  IoU > 0,15. Ahora también cuenta si cubre el 60 % del visor.

**Auditoría funcional.**
- Se añaden E2E de ajustes que persisten tras recargar y de la calibración de Medir. Las pruebas cubren:
  cámara, enseñar, corregir, investigar, importar y exportar, sin conexión, migración, permisos, accesibilidad y escena.
- La autenticación y la sincronización tienen pruebas del servidor con PGlite. Su recorrido completo en la app necesita
  la cuenta del propietario.

**Incidencias de esta fase (dichas tal cual).**
- En una prueba manual del modo `verify` desde la fábrica se envió una foto de validación con personas pequeñas al fondo
  **sin tapar**. No se identificó ni se guardó a nadie, pero incumple la regla: la fábrica no tapa. Cualquier prueba
  futura con personas debe pasar por `anonymizeCanvas`.
- Un commit sobrescribió por error `test/unit/verify.test.ts` (7 pruebas). Se restauró y el recuento vuelve a 183.

**No resuelto y por qué.**
- **Vídeos reales continuos:** red bloqueada (ver §11). Hacen falta grabaciones del propietario, un contacto autorizado
  para Wikimedia o un host permitido.
- **Reentrenar T6 para sus 87 clases con pocos ejemplos:** no se ha hecho. Exige regenerar unos 8 GB de datos de
  `local/` y otra campaña de entrenamiento.
  - Mitigación medida: la verificación con Mistral rescata conceptos que T6 casi afirma.
  - No se ha medido su efecto específico en esas 87 clases.
- **Clipstral:** no se ha evaluado. Serviría para buscar en vídeo, no para analizarlo, y exige una ruta nueva de pago en
  la Edge.
- **Dispositivos físicos:** sin pruebas.
- **Presupuesto:** gasto global de 1 440 766 µUSD y margen de **800 418 µUSD**. Se acerca al límite de 0,75 USD, a
  partir del cual se aplicaría la ampliación acordada a 2,00 USD en total.
