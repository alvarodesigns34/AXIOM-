# AXIOM 3.0 · Diseño de la integración de modelos en la app (K4)

Este documento concreta el §9 de la especificación: cómo llega a la app un modelo de la fábrica sin poner en
riesgo AXIOM 2.0 ni la memoria del usuario. Hoy (F0) no se integra ningún modelo nuevo. Todo lo que se describe
aquí está preparado y probado, pero **no está conectado a la interfaz ni publicado**.

## 1. Recorrido de un candidato

```text
codex: receta + ficha codex-* (estado candidato) + artefacto fuera de git (sha256)
   │  K5 · auditar.py: carril, receta, entorno limpio, humo reproducido, fugas de sellados
   ▼
claude: evaluar.py (S1 y, cuando exista, S2 sellado) → resultado
   │  decidir.py → G1–G9 → decisión integrar_en_pruebas
   ▼
axiom3/integracion: artefacto + módulo detrás de «Modelos experimentales» (desactivado por defecto)
   │  e2e, memoria 2.0 intacta (G9) y latencia (G7)
   ▼
propietario: prueba S4 en su iPhone 13 → G10 → autorización expresa → main
```

Ningún paso se salta. Una decisión `integrar_en_pruebas` solo existe si G1–G9 están cumplidos, y el validador lo
comprueba. Pasar a `main` exige además G10 y la autorización del propietario.

## 2. Tres tipos de entrega, tres formas de integrarse

| Objetivo | Qué cambia en la app | Riesgo para la memoria | Forma de integración |
| --- | --- | --- | --- |
| **T1 · conocimiento previo** | Añade una cabeza que sugiere «parece X» sobre el CLS que ya calcula la app | Ninguno: el extractor y el espacio no cambian | Archivo JSON (`cabeza.schema.json`) aplicado en TypeScript |
| **T2 · extractor adaptado** | Sustituye el extractor | Alto: crea un **espacio vectorial nuevo** | Modelo ONNX nuevo y recálculo desde miniaturas |
| **T3 · detector** | Sustituye la propuesta de regiones | Bajo: no toca los vectores | Modelo ONNX nuevo en `models.ts` |

### 2.1 T1: cabeza de conocimiento previo

- **Formato.** La cabeza se entrega como JSON con el contrato `coordinacion/contratos/cabeza.schema.json`:
  - pesos en base64 float32 little-endian, con su SHA-256;
  - clases, que deben ser ids activos de la taxonomía (el validador lo comprueba);
  - umbral de abstención y calibración sigmoide del acierto top-1;
  - procedencia: ficha, receta, commit, resultado y decisión.
- **Por qué JSON y no ONNX.** Es una multiplicación de 384 × C:
  - la app la hace en TypeScript en microsegundos;
  - no abre otra sesión de ONNX Runtime ni ocupa memoria WASM;
  - con 121 clases pesa unos 250 KB en base64.

  El ONNX de Codex (`fabrica/entrenamiento/t1/exportar.py`) sigue siendo útil como artefacto de paridad. En el
  banco de latencia de Codex, reproducido por el integrador, la cabeza en ONNX añadió un 0,7 % al p90. Eso está
  dentro del ruido de la máquina.
- **Semántica única.** Hay dos implementaciones que deben dar lo mismo:
  - la referencia en Python, `fabrica/comun/cabeza.py`;
  - la de la app, `src/perception/prior.ts`.

  `test/fixtures/cabeza-paridad.json` contiene 3 cabezas sintéticas (prototipos, lineal con centrado y sin
  umbral) y 21 casos. La prueba `test/unit/prior.test.ts` exige una diferencia menor de 1e-6 en puntuación y
  confianza, y la misma decisión. Si cambia la semántica, se regenera con `python3 fabrica/comun/paridad_cabeza.py`.
  La prueba de Python comprueba que el archivo está al día.
- **Integridad al cargar.** `loadHead` rechaza:
  - un formato desconocido;
  - un espacio distinto del extractor activo;
  - otra versión de la taxonomía;
  - un SHA-256 que no coincide;
  - formas incoherentes;
  - pesos no finitos.

  Una cabeza dañada no se usa: la app sigue como en 2.0.
- **Reglas de interfaz** (`priorHint`, probadas):
  1. Sin el ajuste «Modelos experimentales» no se muestra nada. El ajuste está desactivado por defecto.
  2. Si el reconocedor del usuario reconoce un concepto enseñado, la hipótesis no aparece: **lo enseñado o
     confirmado siempre tiene prioridad**.
  3. Si la cabeza se abstiene, no se muestra nada.
  4. La hipótesis se muestra como «parece una taza», con estilo de hipótesis y no de reconocimiento. Se presenta
     como una pregunta que el usuario puede confirmar, corregir o ignorar.
  5. **Nada se guarda en la memoria sin la confirmación del usuario.** Si confirma, se crea un concepto normal de
     2.0 con su vista; la etiqueta de la cabeza nunca entra sola en la memoria ni en el entrenamiento.
  6. La confianza calibrada sirve para ordenar y para mostrarse como «poca» o «bastante». No se presenta como
     probabilidad exacta, porque procede de una sigmoide de desarrollo.
- **Artículos.** La taxonomía 1.0.0 guarda el nombre sin artículo («taza»). Para «parece una taza», la
  interfaz recibe una función `label` que construye la frase. Se propone añadir `articulo` a las clases en
  la taxonomía 1.1.0, un cambio compatible.

### 2.2 T2: extractor adaptado

- **Espacio nuevo.** Un extractor con otros pesos o con otro preprocesado define un espacio nuevo, por ejemplo
  `dinov2s-axiom-q8-cls-v1`. Los espacios **nunca se mezclan**.
- **Migración.** Se reutiliza el flujo probado de 2.0 (Memoria › Actualizar):
  - `Example.vectors[espacio]` conserva los vectores del espacio anterior;
  - las vistas se recalculan desde las miniaturas guardadas;
  - si falta una miniatura, ese concepto sigue en el espacio anterior hasta que se vuelva a enseñar;
  - nunca se borran ni se reescriben los conceptos del usuario.
- **Vuelta atrás.** Desactivar el ajuste devuelve el extractor de producción, cuyos vectores siguen intactos.
- **Coste.** La descarga adicional es de 40 MB como máximo, y el p90 en Chromium de 1,25× el de producción como
  máximo (G7). La afirmación de rendimiento en iPhone solo se hace tras S4.

### 2.3 T3: detector

- **Interfaz.** Sustituye a EfficientDet-Lite0 en la propuesta de regiones, con la misma interfaz de cajas.
- **Supresión de no máximos.** Si el grafo exportado no la incluye de forma portable, la hace JavaScript.
- **Clases.** Las del detector deben pertenecer a la taxonomía. No se muestra ninguna clase excluida (personas,
  vehículos, documentos o armas), y el filtrado se aplica también en la app, no solo en el entrenamiento.

## 3. Cómo se activa en la app (a partir de F1, tras una decisión favorable)

1. **Ajuste.** `Settings.experimentalModels: boolean`, con `false` por defecto, en `src/app/settings.ts`. Se
   muestra en Ajustes con la explicación «Modelos en pruebas de AXIOM 3.0: pueden equivocarse y no cambian lo que
   has enseñado».
2. **Artefactos.** Van en `public/models/cabezas/<id>-<version>.json` (T1) o en `public/models/` (ONNX):
   - el validador comprueba el contrato de cada cabeza publicada allí;
   - se registran con bytes y SHA-256 en su ficha y en `models.ts`;
   - se precachean solo si el ajuste está activo.
3. **Carga perezosa.** La cabeza se descarga y se verifica al activar el ajuste, nunca al arrancar la app.
4. **Telemetría.** No hay telemetría remota. Las confirmaciones y correcciones del usuario quedan en su
   memoria local, como en 2.0, y solo salen de ella si el usuario lo decide.
5. **Pruebas.** Antes de la decisión, se ejecutan:
   - la paridad;
   - las e2e con el ajuste activado y desactivado, que con el ajuste desactivado deben ser idénticas a las de 2.0;
   - la migración de memoria;
   - el banco de latencia.

## 4. Qué está hecho en F0 y qué falta

| Pieza | Estado |
| --- | --- |
| Contrato `cabeza.schema.json` y validación (esquema y clases de la taxonomía) | Hecho |
| Referencia `fabrica/comun/cabeza.py` y generador de paridad | Hecho |
| Módulo `src/perception/prior.ts` con pruebas (paridad, integridad y reglas de interfaz) | Hecho, sin conectar |
| Ajuste «Modelos experimentales» y componente de hipótesis | Hecho el 2026-12-05: `src/perception/experimental.ts`, ajuste en `settings.ts` y etiqueta «parece «…»» con estilo de hipótesis. Sin cabeza publicada (`PUBLISHED = null`), el ajuste solo informa de que no hay modelo |
| Cabeza T1 real | Pendiente de que Codex la entrene en CORe50 (sesiones 1, 2, 4, 5, 6, 8 y 9) y de que el evaluador la mida |
| Protocolo de evaluación de T1 | S1 no mide T1, que no cambia el extractor. Mientras no exista S2, T1 se mide en desarrollo con CORe50. Su mejora se demuestra en S2 sellado (G4) |

## 5. Coherencia de producto y migración de memoria (preparación de F2, 2026-12-04)

**Objetivo de producto:** una plataforma de inteligencia visual adaptativa en iPhone, iPad y escritorio. Cada
capacidad tiene una pieza responsable, y ninguna pieza nueva sustituye a la memoria del usuario.

| Capacidad | Hoy (2.0) | Pieza de 3.0 | Condición para no romper la experiencia |
| --- | --- | --- | --- |
| Objetos conocidos con conocimiento previo | Solo lo enseñado | T1: «parece X», detrás del ajuste experimental | Lo enseñado manda: si la memoria reconoce, T1 no contradice |
| Conocido frente a desconocido | Umbral k-NN de la memoria | Abstención de T1 (AUROC y rechazo medidos en S2) | Ante la duda, T1 se abstiene: nunca nombra lo que no sabe |
| Escenas | Escena unificada y fusión de evidencias | T3 (aplazado) mejora las regiones | La interfaz de cajas no cambia |
| Aprender de la evidencia | Enseñanza, confirmaciones y correcciones locales | La memoria sigue siendo local | Nada sale del dispositivo sin decisión del usuario |
| Conocimiento estructurado | Memoria de conocimiento versionada | Sin cambio en F2 | Se migra con las reglas de §2.2 |
| Mejora medible | Evolución y autoconocimiento | Evaluador independiente (S1, S2 y S3) | Solo se activa lo que gana en S2 sin regresión en S1 |
| Experimentos físicos seguros | Laboratorio | Sin cambio | Sin funciones de riesgo |

**T3 no se abandona.** Se mantiene su contrato y su forma de integración (§2.3), pero no se entrena sin GPU
autorizada ni licencias de esqueleto verificadas.

**Protocolo de migración de memoria para T2.** Los criterios están congelados antes de entrenar ningún candidato.
Se ejecutan sobre una memoria de prueba sintética y sobre una copia exportada de la memoria del propietario, solo
si él lo decide.

1. **Ningún concepto se pierde.** Mismo número de conceptos, ejemplos y miniaturas antes y después; los conceptos
   sin miniatura siguen en el espacio anterior.
2. **Lo enseñado se sigue reconociendo.** Con la memoria migrada, el acierto k-NN en dejar-uno-fuera por ejemplo
   no cae más de 2 puntos frente al espacio de producción. El límite inferior del IC por concepto debe ser
   ≥ −0,05.
3. **Vuelta atrás exacta.** Al desactivar el ajuste, los vectores del espacio de producción son byte a byte los
   anteriores.
4. **Interrupción.** Una migración cortada a mitad deja la memoria utilizable en el espacio anterior.
5. **Coste.** El tiempo de migración por concepto se mide en Chromium. En iPhone no se afirma nada sin S4.
