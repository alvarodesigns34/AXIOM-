# AXIOM · Adaptive Visual Intelligence

PWA que aprende los objetos que le enseñas con unas pocas vistas y los reconoce después **en el propio
dispositivo**, sin enviar imágenes a ningún sitio. Cuando no sabe algo, puede preguntar a Mistral, solo si
lo autorizas y enseñándote antes exactamente qué se envía; lo que responda no entra en la memoria hasta que
lo confirmas. Plataforma objetivo: iPhone 13 en Safari o instalada en la pantalla de inicio.

> Estado: 1.0 en desarrollo. Verificado en Chromium (escritorio y emulación de iPhone). **La
> compatibilidad con iOS no está verificada todavía en un iPhone físico**: ver [validación](docs/validacion.md).

## Qué hace

- **Enseñar.** Encuadra un objeto y pulsa **+**: AXIOM captura varias vistas, descarta las borrosas, avisa
  si son repetidas o si se confunde con otro concepto, y dice cuántas vistas más necesita. Puedes enseñar
  un objeto concreto («mi taza») o un tipo («taza»), y marcar ejemplos de lo que *no* es.
- **Reconocer.** La retícula sigue al objeto, se fija en ámbar y lo nombra cuando dos observaciones
  seguidas coinciden; si no lo conoce, se abstiene.
- **Preguntar.** Envía el recorte (o la escena) a Mistral con tu confirmación. La respuesta es una
  hipótesis estructurada: la confirmas, la corriges o la descartas. Las relaciones que propone se guardan
  como hipótesis, nunca como hechos.
- **Memoria.** Conceptos, vistas, hechos con procedencia, evaluación honesta con tus propios datos,
  versiones con restauración, exportar e importar (también desde AXIOM 0.3).
- **Escena.** Profundidad relativa (qué está delante) y lectura de texto, en el dispositivo.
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

- [Arquitectura](docs/arquitectura.md)
- [Benchmark y resultados](docs/benchmark.md)
- [Nube: Supabase, Mistral, seguridad y presupuesto](docs/nube.md)
- [Validación en dispositivos y alojamiento](docs/validacion.md)
- [Procedencia de modelos y licencias](public/TERCEROS.md)
- Historia: [arquitectura 0.3](docs/evolucion.md), [investigación 0.3](docs/investigacion.md), [benchmark de flores 0.3](docs/benchmark-flores-v03.md)
