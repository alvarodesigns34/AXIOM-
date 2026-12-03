# AXIOM · Adaptive Visual Intelligence

PWA que aprende los objetos que le enseñas con unas pocas vistas y los reconoce después **en el propio
dispositivo**, sin enviar imágenes a ningún sitio. Cuando no sabe algo, puede preguntar a Mistral, solo si
lo autorizas y enseñándote antes exactamente qué se envía; lo que responda no entra en la memoria hasta que
lo confirmas. Plataforma objetivo: iPhone 13 en Safari o instalada en la pantalla de inicio.

> Estado: 2.0 publicada; 3.0 en preparación (fábrica de modelos, fase F0). Verificado en Chromium (escritorio y emulación de iPhone). **La
> compatibilidad con iOS no está verificada todavía en un iPhone físico**: ver [validación](docs/validacion.md).

## Qué hace

- **Enseñar.** Encuadra un objeto, pulsa **+** y gíralo: AXIOM analiza los fotogramas en el dispositivo y
  conserva solo las vistas nítidas y nuevas (sin guardar vídeo), avisa si todas tienen el mismo fondo o si se
  confunde con otro concepto, y dice cuándo basta. Puedes enseñar
  un objeto concreto («mi taza») o un tipo («taza»), y marcar ejemplos de lo que *no* es.
- **Reconocer.** La retícula sigue al objeto y lo nombra por mayoría de sus últimas observaciones; si no lo
  conoce, se abstiene.
- **Responder.** Toca la etiqueta: qué cree y por qué, y respondes *correcto*, *incorrecto*, *es otra cosa*,
  *es de este tipo pero no este* o *no estoy seguro*. Solo aprende lo que aporta (errores, dudas, vistas
  nuevas), detecta contradicciones y te enseña al momento cómo cambia su decisión.
- **Evolución.** Qué necesita aprender, contradicciones pendientes, uso frente a evaluación independiente, y
  mejora controlada de su política: propone cambios evaluados en datos no vistos y tú decides; vuelve atrás
  si los datos posteriores lo contradicen.
- **Preguntar.** Envía el recorte (o la escena) a Mistral con tu confirmación. La respuesta es una
  hipótesis estructurada: la confirmas, la corriges o la descartas. Las relaciones que propone se guardan
  como hipótesis, nunca como hechos.
- **Memoria.** Conceptos, vistas, hechos con procedencia, evaluación honesta con tus propios datos,
  versiones con restauración, exportar e importar (también desde AXIOM 0.3).
- **Escena.** Busca en todo el encuadre lo que le has enseñado, profundidad relativa (qué está delante) y
  lectura de texto, en el dispositivo.
- **Medir.** Velocidad de un objeto sobre un plano calibrado con un folio, con incertidumbre y abstención
  cuando la medida no es fiable.
- **Sincronizar.** Cuenta privada (sin registro público) con cola sin conexión y resolución de conflictos.

No hace reconocimiento facial, identificación de personas, seguimiento de personas, lectura de matrículas
ni recogida de localizaciones.

## Cifras medidas

En CORe50 (sesiones nuevas, protocolo congelado), con 5 vistas por concepto: reconoce el 58 % de objetos
*nuevos* de una categoría enseñada rechazando el 94 % de categorías desconocidas, y el 66 % de objetos
concretos rechazando el 78 % de sus gemelos. El método de AXIOM 0.3, con el mismo extractor, reconocía el 1 % y el 26 %; la 0.3 tal cual (su extractor y su umbral) no reconocía nada en sesiones nuevas.
Detalles, límites y avisos de optimismo en [docs/benchmark.md](docs/benchmark.md).

Con el uso (protocolo 2.0: 6 días simulados con el código de producción, medidos en sesiones que nunca ve,
5 semillas): aprender solo de las respuestas informativas sube la exactitud equilibrada de 0,60 a 0,73 en
objetos y de 0,70 a 0,82 en categorías, y gana al mismo número de ejemplos elegidos al azar en todas las
semillas; preguntar solo cuando duda ahorra un 44–60 % de preguntas con la misma exactitud. La búsqueda
automática de política **no** mostró mejora (por eso solo propone). Ver [docs/mejora.md](docs/mejora.md).

## Desarrollo

Node.js 24. Vite + TypeScript estricto + Preact. Los modelos van en `public/` con su SHA-256.

```sh
npm ci
npm run dev            # http://localhost:5173
npm run typecheck
npm test               # unitarias (motor, migración, movimiento, seguimiento, profundidad, servidor)
npm run test:e2e       # Playwright: compila y prueba la versión de producción
npm run build          # dist/ con service worker generado
```

La cámara y el service worker necesitan HTTPS (o localhost). GitHub Actions ejecuta todas las pruebas en
cada rama `claude/**`, `main` y PR, y solo publica en GitHub Pages desde `main` si todo pasa.

## AXIOM 3.0: fábrica de modelos

Tres agentes trabajan en paralelo, cada uno en su rama y con rutas exclusivas:

- Claude Code (`axiom3/claude`): arquitecto, integrador y evaluador, que integra en `axiom3/integracion`.
- Google Antigravity (`axiom3/antigravity`): fábrica de datos.
- ChatGPT Codex (`axiom3/codex`): fábrica de modelos.

`main` sigue siendo AXIOM 2.0 en producción. Para empezar:

- [Especificación técnica común](docs/axiom3/especificacion.md)
- [Incorporación de los agentes](docs/axiom3/incorporacion.md)
- [Reglas para agentes](AGENTS.md)

`node scripts/axiom3/validar.mjs` comprueba los contratos, la taxonomía, el registro y las rutas de cada
carril.

- [Arquitectura](docs/arquitectura.md)
- [Benchmark y resultados](docs/benchmark.md)
- [Aprendizaje con el uso y mejora controlada](docs/mejora.md)
- [Extractores candidatos y licencias](docs/extractores.md)
- [Nube: Supabase, Mistral, seguridad y presupuesto](docs/nube.md)
- [Validación en dispositivos y alojamiento](docs/validacion.md)
- [Procedencia de modelos y licencias](public/TERCEROS.md)
- Historia: [arquitectura 0.3](docs/evolucion.md), [investigación 0.3](docs/investigacion.md), [benchmark de flores 0.3](docs/benchmark-flores-v03.md)
