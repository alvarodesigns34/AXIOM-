# AXIOM — OPERACIÓN HORIZONTE (mandato del propietario, copia literal)

> Texto íntegro del encargo del propietario recibido el 2026-12-10 en la sesión anterior. Se conserva sin cambios para que
> la sesión nueva lo lea completo. El estado verificado y las correcciones a cifras de este texto están en
> [`OPERACION-HORIZONTE.md`](OPERACION-HORIZONTE.md).

---

# AXIOM — OPERACIÓN HORIZONTE
# TRANSFORMACIÓN ABSOLUTA DEL PRODUCTO, INTELIGENCIA MULTIMODAL Y EXPERIENCIA DE USUARIO

## ORDEN EJECUTIVA

Quiero que AXIOM experimente el mayor salto de calidad, capacidades e inteligencia de toda su historia.

No quiero otra actualización incremental.

No quiero otra iteración en la que entrenes un clasificador, consigas una diferencia estadísticamente no significativa, añadas dos herramientas, cambies algunos colores y declares que has elevado sustancialmente el producto.

Quiero resultados radicalmente superiores y demostrables.

Quiero que replantees profundamente el producto completo, su arquitectura, sus modelos, su experiencia de usuario, sus capacidades analíticas, sus informes y todas sus funciones.

El objetivo es construir una plataforma de inteligencia visual y análisis del mundo real de categoría profesional, tomando como inspiración el nivel de ambición de Palantir: investigación multidimensional, relaciones entre entidades, análisis temporal, inteligencia contextual, visualización avanzada, trazabilidad y descubrimiento de conocimiento.

No quiero una copia de Palantir. Quiero una plataforma de inteligencia visual propia, extraordinariamente bien diseñada y especializada en las capacidades de AXIOM.

**Quiero brillantez técnica, ambición y resultados. No quiero mediocridad presentada como progreso.**

---

# 0. INSTRUCCIÓN INMEDIATA: ABANDONAR EL CHAT ACTUAL Y ABRIR UNO NUEVO

No quiero que continúes desarrollando esta misión dentro del hilo actual.

El contexto de la conversación anterior se ha vuelto demasiado extenso y quiero evitar que sigas arrastrando inercias, suposiciones, instrucciones antiguas, conclusiones equivocadas o decisiones que deban reconsiderarse.

Tu primera tarea es preparar una transferencia completa a una conversación nueva.

Antes de abandonar el chat:

1. Inspecciona el estado actual de GitHub.
2. Guarda el estado exacto de las ramas y commits.
3. Identifica todos los cambios que siguen sin integrar.
4. Registra el estado de cada experimento.
5. Registra el estado presupuestario y el consumo de Mistral.
6. Registra todas las funcionalidades actualmente implementadas.
7. Documenta errores conocidos, limitaciones, pruebas fallidas y tareas pendientes.
8. Incorpora las instrucciones completas de esta misión.
9. Incorpora el contexto técnico y las decisiones relevantes de las etapas anteriores.
10. Prepara un documento autocontenido que permita continuar sin acceder al historial del chat anterior.

Guárdalo en una ubicación adecuada, por ejemplo:

`docs/relevo/OPERACION-HORIZONTE.md`

También prepara un prompt inicial autocontenido para la nueva conversación.

Si dispones de un mecanismo real para crear una sesión nueva, úsalo.

Si no puedes crearla automáticamente, no finjas que lo has hecho. Deja preparado el archivo y el mensaje completo para que el propietario abra una conversación nueva y lo pegue.

La nueva conversación debe empezar leyendo el documento de relevo y comprobando nuevamente el repositorio. No debe confiar ciegamente en el diagnóstico anterior.

**No pierdas información, cambios, resultados ni trabajo útil durante el traspaso.**

---

# 1. ESTADO DE PARTIDA Y CONTEXTO OBLIGATORIO

Repositorio:

https://github.com/alvarodesigns34/AXIOM-

Aplicación:

https://alvarodesigns34.github.io/AXIOM-/

Infraestructura:

- Preact.
- TypeScript.
- Vite.
- PWA.
- IndexedDB.
- Supabase.
- Cloudflare Workers.
- GitHub Pages.
- Modelos ONNX.
- Mistral Large 4.
- Fábrica de entrenamiento T6.
- Agente investigador.
- Memoria y ontología.
- Análisis de vídeo.

Dispositivos prioritarios:

- iPhone 13.
- iPad A16 de 11 pulgadas.
- Windows de escritorio.

### Último estado conocido

La Etapa 20 se publicó en `main` el 10 de diciembre de 2026.

Incluye:

- Movimiento con respaldo por bloques.
- Análisis progresivo durante la grabación.
- Informes con afirmaciones tipadas y verificables.
- Preguntas sobre grabaciones.
- Edge Function v21.

T6 1.2.0 continúa siendo la versión publicada.

T6 v2 se ha entrenado y comparado con 1.2.0, pero no ha conseguido una mejora concluyente y no debe publicarse.

La comparación se realizó sobre 3.437 imágenes de validación compartidas:

| Métrica | 1.2.0 | v2 |
|---|---:|---:|
| mAP | 0,887 | 0,891 |
| Top-1 | 96,96 % | 97,17 % |
| Precisión multietiqueta | 96,5 % | 96,9 % |
| Cobertura | 0,278 | 0,270 |

La decisión de no sustituir 1.2.0 fue correcta.

Hay 87 clases con menos de cinco positivos en el conjunto nuevo. Investiga cómo mejorar su cobertura sin introducir etiquetas poco fiables.

Existe también una discrepancia documental que debes resolver: diferentes informes describen de manera distinta el sesgo de la validación anterior de 1.2.0. Reconstruye la metodología y determina qué resultados son válidos.

### Cuenta Mistral

El último estado de continuidad indica que la cuenta del propietario ya está inscrita y tiene `external_enabled=true`, con llamadas reales registradas.

La cuenta de pruebas continúa deshabilitada.

No vuelvas a afirmar que la cuenta del propietario está pendiente de alta basándote en documentación histórica.

Verifica todo de nuevo.

---

# 2. PRESUPUESTO: 1,530210 USD DE MARGEN INTERNO

El último registro documentado antes de iniciar esta misión refleja:

- Límite global: 2,241184 USD.
- Gasto global: 0,710974 USD.
- Margen restante: 1,530210 USD.
- Límite de fábrica: 1,948245 USD.
- Gasto acumulado de fábrica: 0,365119 USD.

La cifra incluye la autorización adicional de 1,75 USD concedida por el propietario el 9 de diciembre.

La condición económica del propietario es:

- Si quedan más de 0,75 USD de autorización interna, se conserva el límite existente.
- Si quedan menos de 0,75 USD, se eleva la autorización total adicional de la campaña a 2,00 USD, registrando correctamente la ampliación.

En el último registro comprobado quedan 1,530210 USD, por lo que NO debes ampliar el presupuesto a 2 USD.

Antes de empezar, comprueba los contadores reales del servidor y cualquier reserva pendiente.

No confundas el presupuesto interno de AXIOM con el saldo real de crédito del proveedor Mistral.

Utiliza el margen disponible para experimentos que produzcan mejoras reales.

Quiero que aproveches Mistral mucho más intensamente que en la campaña anterior, cuando los experimentos se limitaron a un pequeño piloto del profesor.

No quiero llamadas innecesarias, pero tampoco quiero que la prudencia económica te impida realizar experimentos que pueden producir mejoras importantes.

Distribuye el presupuesto con criterio entre:

- Análisis visual.
- Profesor.
- Entrenamiento.
- Evaluación.
- Vídeo.
- Informes.
- Agente.
- Comparación de modelos.
- Investigación de errores.

Registra el coste de cada experimento y el resultado obtenido.

No compres créditos ni servicios adicionales.

---

# 3. PRIORIDAD MÁXIMA: REDISEÑO COMPLETO DE LA APLICACIÓN

Esta es una de las partes en las que considero que el trabajo anterior ha sido claramente insuficiente.

El propietario no está satisfecho con el aspecto visual actual.

No interpretes esta orden como una petición de cambiar colores, modificar tarjetas o retocar algunos márgenes.

Quiero una transformación visual y funcional profunda.

## 3.1. Auditar toda la experiencia existente

Mapea absolutamente todas las pantallas, rutas, modales, componentes, estados y recorridos de usuario.

No te limites a abrir la portada.

Construye un inventario de la aplicación completa.

Identifica:

- Qué pantallas existen.
- Qué funciones contiene cada una.
- Qué acciones puede realizar el usuario.
- Qué estados presenta.
- Cómo se navega entre ellas.
- Qué información aparece.
- Qué componentes se repiten.
- Qué interacciones son confusas.
- Qué elementos parecen provisionales.
- Qué experiencias son inconsistentes.

## 3.2. Capturas completas de la aplicación

Quiero una auditoría visual basada en capturas reales de toda la experiencia.

Utiliza Playwright, Browser, Safari WebKit, herramientas de desarrollo o los mecanismos disponibles.

Genera capturas organizadas de:

**iPhone 13**
- Todas las pantallas.
- Todos los estados principales.
- Cámara.
- Grabación.
- Informes.
- Investigación.
- Ajustes.
- Formularios.
- Navegación.
- Estados de carga y error.

**iPad A16, 11 pulgadas**
- Orientación horizontal.
- Orientación vertical.
- Todas las pantallas.
- Paneles y distribuciones.
- Experiencias multipanel.
- Informes y visualizaciones.
- Cámara y vídeo.

**Windows**
- Pantallas completas.
- Diferentes anchos de ventana.
- Navegación.
- Paneles.
- Informes.
- Investigación.
- Gráficos.

No quiero solamente capturas de portada.

Quiero un mapa visual completo.

Después de obtenerlas, examina cada imagen y detecta problemas reales.

Establece un antes y un después.

Si no tienes acceso físico a alguno de los dispositivos, utiliza emulación y documenta claramente qué se ha simulado. No afirmes que has probado Safari en un iPhone físico si no ha ocurrido.

## 3.3. Crear una identidad propia de AXIOM

Quiero que replantees el lenguaje visual completo.

Debe sentirse como un producto tecnológico de primera categoría.

Busco una combinación de:

- Sofisticación.
- Minimalismo.
- Inteligencia.
- Claridad.
- Profundidad.
- Precisión.
- Personalidad visual.
- Usabilidad.
- Profesionalidad.

No quiero una plantilla de dashboard.

No quiero una colección de tarjetas genéricas.

No quiero una interfaz que parezca un proyecto de inteligencia artificial generado automáticamente.

Quiero una identidad reconocible como AXIOM.

Diseña desde cero cuando sea necesario:

- Sistema de diseño.
- Tipografía.
- Colores.
- Jerarquías.
- Espaciado.
- Iconografía.
- Componentes.
- Navegación.
- Paneles.
- Gráficos.
- Tablas.
- Cronologías.
- Visualizaciones relacionales.
- Animaciones.
- Transiciones.
- Estados interactivos.

La estética debe estar al nivel de la ambición del proyecto.

## 3.4. Experiencia intuitiva

La aplicación tiene que ser mucho más user-friendly.

No quiero que el usuario tenga que comprender qué es T4, T5, T6, un embedding, una ontología o una inferencia para utilizar AXIOM.

Debe poder obtener resultados complejos mediante interacciones sencillas.

Cada pantalla debe explicar visualmente qué sucede.

Elimina fricción.

Simplifica decisiones.

Mejora los recorridos.

Haz que las funciones avanzadas sean accesibles sin convertir la interfaz en un entorno técnico incomprensible.

## 3.5. Informes y visualización

Quiero que los informes parezcan productos profesionales de inteligencia.

Investiga visualizaciones adecuadas:

- Cronologías interactivas.
- Grafos.
- Mapas conceptuales.
- Relaciones.
- Estadísticas.
- Detección de anomalías.
- Comparaciones temporales.
- Evidencias.
- Paneles contextuales.
- Exploración de datos.

No utilices gráficos únicamente para decorar.

Cada visualización debe aportar información.

**No des el rediseño por terminado hasta haber revisado visualmente el antes y el después de toda la aplicación.**

---

# 4. VÍDEO: EL CAMBIO MÁS IMPORTANTE DE EXPERIENCIA Y CAPACIDAD

Quiero que grabar un vídeo sea una experiencia extraordinariamente potente.

Por ejemplo, el usuario puede colocar el iPhone en una calle y comenzar a grabar.

AXIOM debe procesar la escena de manera coherente, comprender lo que aparece y permitir analizar posteriormente toda la grabación.

No quiero que el análisis dependa exclusivamente de aquello que el detector local haya conseguido identificar.

## 4.1. Problema actual

La arquitectura actual puede enviar a Mistral:
- Cronología.
- Hojas de contacto.
- Un número limitado de fotogramas.
- Eventos detectados localmente.
- Inventarios.
- Observaciones previas.

Esto es insuficiente para mi objetivo.

No quiero que Mistral reciba una representación incompleta y se limite a corregir lo que ya ha detectado otro modelo.

Quiero que tenga acceso a evidencia visual de toda la grabación.

## 4.2. Investigar la capacidad real de Mistral

No presupongas que Mistral Large 4 puede aceptar directamente un archivo MP4.

Verifica la documentación oficial actual y realiza una prueba real de las interfaces disponibles.

Examina:
- Entrada nativa de vídeo, si existe.
- Entrada de imágenes.
- Procesamiento por lotes.
- Contexto entre solicitudes.
- Respuestas en streaming.
- Clipstral.
- Embeddings de vídeo.
- Recuperación temporal.
- Modelos multimodales alternativos ya disponibles en la infraestructura.

Diferencia entre un modelo que genera embeddings de vídeo y un modelo generativo que comprende acontecimientos y produce informes.

No confundas ambas capacidades.

## 4.3. Si no existe entrada nativa de vídeo, construir una solución completa

Investiga una arquitectura de revisión temporal exhaustiva.

Quiero que Mistral tenga acceso visual a todas las partes relevantes de la grabación, no exclusivamente a los momentos que haya seleccionado el detector local.

Diseña:

1. Una división del vídeo en segmentos temporales.
2. Un muestreo uniforme que garantice cobertura de toda la duración.
3. Un muestreo adaptativo que aumente la densidad cuando ocurren cambios.
4. Selección de fotogramas independientes del detector.
5. Procesamiento de fragmentos mediante solicitudes multimodales.
6. Conservación de marcas temporales exactas.
7. Memoria entre fragmentos.
8. Resúmenes progresivos.
9. Consolidación de información entre segmentos.
10. Segunda revisión de intervalos ambiguos.
11. Análisis global de todo el vídeo.
12. Construcción de un informe definitivo.

Respeta el límite real de imágenes por solicitud de Mistral y organiza correctamente los lotes.

No basta con crear una hoja de contacto de 12 imágenes para una grabación de varios minutos.

Tampoco basta con analizar cada minuto por separado sin conservar contexto entre minutos.

Construye un sistema de memoria temporal que permita entender cómo evoluciona la misma escena.

### Requisito fundamental

La cobertura debe ser medible.

Quiero conocer:

- Duración total del vídeo.
- Número de segmentos.
- Tiempo cubierto.
- Intervalos revisados por Mistral.
- Intervalos sin evidencia.
- Fotogramas enviados.
- Fotogramas descartados.
- Coste.
- Tiempo de procesamiento.

No afirmes que Mistral ha revisado el vídeo entero si existen intervalos que nunca recibió.

La aplicación debe indicar claramente qué porcentaje de la cobertura visual ha sido procesado por el modelo.

Si hay un vídeo largo, debe ser posible continuar el análisis por fases sin perder contexto.

## 4.4. Mistral durante la grabación

Quiero que Mistral pueda intervenir mientras se graba, no únicamente después.

Investiga una arquitectura asíncrona:

- Análisis local continuo.
- Eventos y observaciones.
- Fotogramas seleccionados.
- Envíos periódicos a Mistral.
- Respuestas progresivas.
- Actualización contextual.
- Detección de contradicciones.
- Consolidación temporal.

No quiero que el análisis remoto bloquee la captura.

Si la red falla, continúa grabando y conserva el trabajo pendiente.

Si el dispositivo no tiene potencia suficiente, adapta la frecuencia del análisis.

Distingue observaciones provisionales de conclusiones definitivas.

## 4.5. Informe final de Mistral

Quiero una capacidad de análisis auténtica.

El informe debe comprender:

- Qué aparece.
- Qué cambia.
- Qué acontecimientos ocurren.
- Cuándo ocurren.
- Qué objetos aparecen y desaparecen.
- Qué relaciones espaciales existen.
- Qué movimiento se observa.
- Qué patrones existen.
- Qué anomalías aparecen.
- Qué elementos no detectó el sistema local.
- Qué hipótesis son plausibles.
- Qué conclusiones no pueden demostrarse.

Cada conclusión debe enlazarse a su evidencia temporal.

El informe debe ser interactivo.

Pulsar sobre una afirmación debe llevar al momento correspondiente de la grabación.

No quiero texto genérico.

Quiero que Mistral actúe como un analista que ha examinado realmente la secuencia completa.

## 4.6. Preguntar sobre una grabación

Quiero que el usuario pueda preguntar prácticamente cualquier cosa relacionada con una grabación.

Por ejemplo:

- ¿Qué ha ocurrido durante el vídeo?
- ¿Qué objetos aparecen?
- ¿En qué momento se produce un cambio importante?
- ¿Qué elementos se repiten?
- ¿Qué ha pasado entre dos intervalos?
- ¿Qué diferencias existen entre el principio y el final?
- ¿Qué detecciones son dudosas?
- ¿Qué momentos merecen atención?
- ¿Qué elementos no reconoció el modelo local?

Si Mistral necesita volver a revisar una parte, debe poder recuperarla de la grabación original y analizarla.

No debe limitarse a responder desde un resumen incompleto.

Construye un índice temporal visual y semántico que permita recuperar evidencia original bajo demanda.

---

# 5. INTELIGENCIA VISUAL: AUMENTAR RADICALMENTE LA CAPACIDAD

No quiero que AXIOM se limite a un vocabulario fijo de conceptos.

Quiero que sea mucho más inteligente.

Investiga nuevas arquitecturas, técnicas, modelos y conjuntos de datos.

## 5.1. Reconocimiento de objetos

Quiero una mejora profunda en:

- Objetos cotidianos.
- Animales.
- Mascotas.
- Gatos.
- Perros.
- Aves.
- Plantas.
- Vehículos.
- Herramientas.
- Mobiliario.
- Elementos urbanos.
- Objetos pequeños.
- Objetos lejanos.
- Objetos parcialmente ocultos.
- Objetos desconocidos.
- Categorías visualmente parecidas.

Amplía sustancialmente la cobertura del sistema.

Pero no quiero ampliar las categorías a costa de inventar identificaciones.

Cuando no sepa qué es algo, debe proponer alternativas razonables o reconocer que no dispone de información suficiente.

Investiga open-vocabulary detection, modelos visión-lenguaje, segmentación, embeddings, zero-shot, clasificación multietiqueta y reconocimiento jerárquico.

## 5.2. Detección genérica de personas

Quiero que AXIOM pueda reconocer la categoría visual genérica de persona.

En una grabación urbana debe poder distinguir una figura humana de otros objetos, detectar presencia y estimar cantidades de manera agregada.

No estoy pidiendo reconocimiento facial ni identificación personal.

Quiero capacidades de percepción genérica, no identificación.

Implementa la detección local y anónima.

Respeta estos límites:
- Sin reconocimiento facial.
- Sin identificación de personas.
- Sin reidentificación entre grabaciones.
- Sin inferencias de identidad, edad, género, etnia, emociones o atributos sensibles.
- Sin almacenamiento de trayectorias individuales.
- Sin seguimiento persistente de individuos.

Sí quiero:
- Presencia humana.
- Conteos aproximados.
- Densidad agregada.
- Cambios en la cantidad de personas presentes.
- Flujos agregados de movimiento.
- Presencia de peatones en diferentes segmentos temporales.

Utiliza procesamiento local y minimización de datos.

En el modo Calle agregada, conserva la privacidad existente: no envíes fotogramas identificables de personas a Mistral ni almacenes trayectorias individuales. Para el análisis remoto utiliza imágenes adecuadamente anonimizadas y estadísticas agregadas.

## 5.3. Contexto y razonamiento visual

Quiero que AXIOM pueda interpretar qué puede estar sucediendo sin inventarlo.

Combina:

- Reconocimiento.
- Contexto.
- Geometría.
- Posición.
- Movimiento.
- Profundidad.
- Historial temporal.
- Relaciones entre objetos.
- Embeddings.
- Memoria.
- Conocimiento previo.
- Evidencia de Mistral.

Por ejemplo, si aparecen simultáneamente un gato, un sofá y una ventana, AXIOM debe poder entender el contexto general de la escena, no limitarse a devolver tres etiquetas sin relación.

Si ve un objeto desconocido, debe proponer qué podría ser y explicar qué características visuales respaldan la hipótesis.

## 5.4. Movimiento y velocidad real

Esta área debe recibir una investigación profunda.

Mejora:
- Optical flow.
- Compensación del movimiento de cámara.
- Seguimiento de objetos genéricos.
- Velocidad aparente.
- Dirección.
- Aceleración estimada.
- Profundidad relativa.
- Distancias aproximadas.
- Relaciones temporales.
- Cambios de posición.

Distingue siempre entre movimiento en píxeles y velocidad física real.

Para esta última se necesita una referencia espacial o calibración válida.

Investiga técnicas que permitan obtener estimaciones más fiables sin introducir datos inventados.

---

# 6. MISTRAL Y LOS MODELOS: MÁS INTELIGENCIA, NO MÁS APARIENCIA

Audita los modelos actuales y busca alternativas mejores.

No estás obligado a mantener T4, T5 y T6 si encuentras soluciones superiores.

Investiga:
- Nuevos modelos de visión.
- Modelos abiertos.
- Modelos multimodales.
- Modelos especializados en vídeo.
- Modelos de detección de objetos.
- Modelos de segmentación.
- Modelos de profundidad.
- Embeddings multimodales.
- Recuperación visual.
- Razonamiento contextual.
- Modelos eficientes para móvil.

Comprueba licencias, recursos, tamaño, latencia y compatibilidad.

No compres servicios nuevos.

### Selección inteligente

Diseña una arquitectura donde AXIOM no dependa de un único modelo.

Por ejemplo:

- Motor rápido.
- Motor de precisión.
- Motor de vocabulario abierto.
- Detector especializado.
- Motor de profundidad.
- Sistema temporal.
- Analista Mistral.

El propio sistema debe decidir cuándo necesita capacidades adicionales.

Si dos modelos discrepan, debe investigar la discrepancia.

Si la confianza es baja, debe buscar más evidencia.

No cargues modelos innecesariamente si perjudican el rendimiento.

### Profesor Mistral

Reconsidera críticamente el experimento anterior.

No quiero seguir llamando profesor a Mistral si su aportación no está demostrada.

Investiga otras formas de utilizarlo:

- Análisis de fallos.
- Identificación de clases difíciles.
- Evaluación de casos ambiguos.
- Selección de datos.
- Generación de pruebas.
- Supervisión de ejemplos.
- Distillation.
- Curación de vocabulario.
- Comparación entre modelos.
- Revisión de resultados.

La decisión de entrenar debe basarse en pruebas.

Quiero que Mistral aporte conocimiento real al sistema, no solamente costes adicionales.

---

# 7. PALANTIR: CONSTRUIR UNA AUTÉNTICA PLATAFORMA DE INTELIGENCIA

Quiero desarrollar muchísimo más la capacidad relacional de AXIOM.

No quiero que los resultados sean una colección de informes independientes.

Quiero construir un sistema de conocimiento conectado.

## 7.1. Grafo de conocimiento

Investiga y amplía el grafo para conectar:

- Objetos.
- Escenas.
- Observaciones.
- Grabaciones.
- Eventos.
- Intervalos.
- Sesiones.
- Mediciones.
- Hipótesis.
- Reglas.
- Resultados.
- Relaciones temporales.
- Conceptos.
- Evidencias.

Cada nodo y conexión debe tener procedencia verificable.

Quiero poder explorar cómo se relacionan los diferentes elementos.

## 7.2. Inteligencia temporal

AXIOM debe comprender cómo evoluciona una situación.

No solo qué aparece en un fotograma.

Debe poder identificar:
- Eventos anteriores y posteriores.
- Repeticiones.
- Cambios.
- Patrones.
- Apariciones.
- Desapariciones.
- Relaciones temporales.
- Anomalías.
- Diferencias entre sesiones.

## 7.3. Investigación autónoma

Quiero que AXIOM pueda iniciar investigaciones a partir de observaciones relevantes.

Por ejemplo:

- Detectar un patrón que se repite.
- Comparar dos grabaciones.
- Identificar diferencias inesperadas.
- Detectar contradicciones.
- Encontrar relaciones no evidentes.
- Formular hipótesis alternativas.
- Indicar qué información falta.
- Recomendar qué observación permitiría resolver una incertidumbre.

## 7.4. Predicción y anticipación

Quiero una inteligencia más proactiva.

Cuando exista suficiente evidencia, AXIOM debe detectar tendencias y anticipar posibles cambios.

Debe utilizar modelos apropiados, expresar probabilidades y explicar las limitaciones.

No quiero causalidad inventada ni predicciones presentadas como hechos.

La brillantez de un sistema de inteligencia reside también en saber cuándo no puede concluir.

---

# 8. AUDITORÍA ABSOLUTA DE TODAS LAS FUNCIONES

No quiero excepciones.

Genera un mapa completo de la aplicación y audita cada ruta de usuario, componente y función.

Incluye como mínimo:

- Cámara.
- Reconocimiento.
- Motor rápido.
- Motor de precisión.
- Grabación.
- Análisis de vídeo.
- Lectura progresiva de Mistral.
- Informes.
- Preguntas sobre vídeos.
- Memoria.
- Enseñar.
- Evolución.
- Vocabulario.
- Escena.
- OCR.
- Profundidad.
- Movimiento.
- Seguimiento genérico de objetos.
- Investigar.
- Comparar.
- Agente.
- Ontología.
- Reglas.
- Hipótesis.
- Datos CSV.
- Laboratorio.
- Aprendizaje.
- Exportación.
- Importación.
- Historial.
- Ajustes.
- Autenticación.
- Sincronización.
- Persistencia.
- Diagnósticos.
- Funcionamiento sin conexión.

Y cualquier otra funcionalidad que encuentres.

Para cada una, determina:
1. Qué debería hacer.
2. Qué hace realmente.
3. Qué limitaciones presenta.
4. Qué errores tiene.
5. Qué dependencia posee.
6. Cómo puede mejorar.
7. Qué pruebas verifican su funcionamiento.

No acepto botones decorativos, estados falsos, datos de prueba mezclados con datos reales ni funcionalidades aparentemente terminadas que no ejecutan el recorrido completo.

---

# 9. EXPERIENCIA COMPLETA EN LOS DISPOSITIVOS

Todo lo anterior debe probarse y revisarse en los tres entornos objetivo.

Quiero una experiencia excelente en iPhone 13, iPad A16 y Windows.

Construye una matriz de capturas completa.

Revisa:
- Proporciones.
- Distribuciones.
- Navegación.
- Pantallas.
- Lectura.
- Controles.
- Cámara.
- Vídeo.
- Informes.
- Gráficos.
- Interacciones.
- Accesibilidad.
- Animaciones.
- Rendimiento percibido.

No quiero que una mejora de escritorio rompa el móvil.

No quiero que el iPad sea simplemente una versión estirada del iPhone.

No quiero que la aplicación parezca una web convencional instalada como PWA.

Debe sentirse como una aplicación nativa bien diseñada dentro de las posibilidades de una PWA.

---

# 10. CICLOS DE MEJORA MASIVA

No trabajes en un único ciclo de cambios.

Implementa ciclos continuos:

1. Auditoría.
2. Detección de limitaciones.
3. Investigación.
4. Diseño de soluciones.
5. Pruebas iniciales.
6. Implementación.
7. Evaluación.
8. Comparación.
9. Integración.
10. Revisión visual y funcional.
11. Pruebas de regresión.
12. Nueva auditoría.

No te detengas tras una mejora.

No gastes todo el tiempo en una sola área.

No concentres todo el esfuerzo en entrenar un clasificador si la experiencia de usuario continúa siendo deficiente.

Quiero progreso sustancial en las diferentes dimensiones del producto.

Prioriza por impacto real, pero mantén una visión integral.

Si un experimento no mejora nada, descártalo.

Si un sistema debe sustituirse, estudia cómo hacerlo.

Si una funcionalidad necesita una arquitectura diferente, no tengas miedo de rediseñarla.

---

# 11. VALIDACIÓN REAL Y CRITERIOS DE PUBLICACIÓN

No quiero más resultados artificialmente presentados como éxitos.

Cada cambio debe tener pruebas adecuadas.

Para IA:
- Evaluación independiente.
- Intervalos de confianza.
- Cobertura por clase.
- Calidad de etiquetas.
- Calibración.
- Falsos positivos.
- Falsos negativos.
- Calidad de informes.
- Evidencias y citas.
- Coste por análisis.

Para vídeo:
- Vídeos cortos.
- Vídeos largos.
- Cámara fija.
- Cámara móvil.
- Cambios de iluminación.
- Escenas urbanas.
- Animales.
- Personas anónimas.
- Objetos pequeños.
- Escenas dinámicas.
- Escenas estáticas.

Para interfaz:
- Capturas de toda la aplicación.
- Recorridos completos.
- Interacciones reales.
- Pruebas adaptativas.
- Accesibilidad.
- Errores y recuperación.

Para dispositivos:
- iPhone 13.
- iPad A16.
- Windows.

Diferencia claramente emulación de pruebas físicas.

No declares terminado algo que no has podido probar.

No publiques modelos que no superen al anterior bajo criterios prerregistrados y evaluaciones independientes.

No publiques cambios importantes con errores de CI.

Mantén rollback.

---

# 12. INFRAESTRUCTURA Y SEGURIDAD

GitHub sigue siendo la fuente de verdad.

Trabaja con ramas limpias y commits pequeños.

No destruyas datos ni configuraciones.

No alteres otros proyectos de Supabase.

No expongas credenciales.

No introduzcas servicios de pago nuevos.

Mantén las claves de Mistral en el servidor.

Conserva las políticas RLS y los límites económicos.

Respeta la privacidad de las grabaciones.

La ampliación de reconocimiento genérico de personas no autoriza reconocimiento facial, identificación, seguimiento individual persistente ni reidentificación.

El procesamiento en modo Calle agregada debe mantener la privacidad y evitar la transmisión de imágenes identificables de personas a Mistral.

No cambies estas reglas silenciosamente.

---

# 13. RESULTADO FINAL EXIGIDO

Quiero que el resultado final suponga una diferencia perceptible y verificable.

Al abrir AXIOM debo encontrar:

- Una identidad visual mucho más sofisticada.
- Una navegación extraordinariamente intuitiva.
- Una experiencia de cámara excelente.
- Una grabación fiable.
- Mucha más capacidad de reconocimiento.
- Mejor comprensión de escenas.
- Mejor análisis de movimiento.
- Mayor cobertura de objetos.
- Informes de Mistral realmente profundos.
- Acceso a toda la línea temporal del vídeo.
- Preguntas contextuales sobre grabaciones.
- Memoria y relaciones conectadas.
- Un agente más inteligente.
- Investigación y descubrimiento de patrones.
- Una plataforma de inteligencia integrada.

No quiero que me entregues un informe diciendo que todo esto podría hacerse.

Quiero que lo construyas.

No quiero que modifiques únicamente lo que resulta más cómodo.

No quiero una lista de funcionalidades marcadas como completadas sin demostrarlo.

Quiero que identifiques las deficiencias, tomes decisiones técnicas y ejecutes las mejoras.

---

# 14. COMUNICACIÓN Y TRANSPARENCIA

Durante el trabajo mantén un registro del progreso.

Quiero conocer:
- Cambios reales.
- Modelos probados.
- Experimentos.
- Costes.
- Resultados.
- Errores.
- Regresiones.
- Limitaciones.
- Capturas.
- Commits.
- Despliegues.
- Pruebas físicas pendientes.

No infles los resultados.

No utilices expresiones como «transformación radical» si únicamente has hecho pequeños cambios.

No confundas una compilación correcta con una aplicación funcional.

No confundas más líneas de código con más inteligencia.

No confundas más categorías con más precisión.

No confundas un informe largo con un buen informe.

No confundas un modelo visual con un sistema que comprende el mundo.

---

# 15. INICIO DE LA NUEVA CONVERSACIÓN

La conversación nueva debe empezar con este mandato, el documento de relevo y una revisión completa del repositorio.

Antes de implementar:

1. Verifica los últimos commits.
2. Verifica el presupuesto.
3. Verifica las ramas.
4. Verifica la Etapa 20.
5. Verifica T6 1.2.0 y el experimento v2.
6. Comprueba las pruebas actuales.
7. Comprueba la arquitectura de Mistral y vídeo.
8. Construye el inventario visual completo.

Después empieza inmediatamente a trabajar.

No dediques una sesión entera a escribir un plan.

Haz una planificación ejecutable y pasa a implementar.

No me pidas que revise manualmente código, commits o informes técnicos.

Tu trabajo es construir, verificar y entregar.

**ESTE ENCARGO SUSTITUYE LAS PRIORIDADES ANTERIORES QUE SEAN INCOMPATIBLES CON ESTA MISIÓN, PERO NO ELIMINA LAS RESTRICCIONES DE SEGURIDAD, PRIVACIDAD, PRESUPUESTO Y CALIDAD.**

# MANDATO FINAL

Quiero que AXIOM alcance su máximo potencial.

Quiero una plataforma de inteligencia visual que sea realmente impresionante, que pueda analizar grabaciones, comprender escenas, reconocer objetos, descubrir relaciones, producir informes precisos y ofrecer una experiencia visual extraordinaria.

No quiero que te conformes con lo que ya has construido.

Investiga métodos mejores.

Replantea arquitecturas.

Prueba nuevos modelos.

Optimiza.

Rediseña.

Experimenta.

Descarta lo que no funciona.

Implementa lo que demuestra valor.

Continúa mejorando.

**NO QUIERO OTRA ITERACIÓN MEDIOCRE. QUIERO EL MAYOR SALTO REAL DE AXIOM HASTA LA FECHA.**

EMPIEZA PREPARANDO LA TRANSFERENCIA AL NUEVO CHAT Y EJECUTA ESTA MISIÓN.
