# AXIOM · Adaptive Visual Intelligence

PWA local-first para observar, reconocer y aprender sobre objetos cotidianos. Su primera plataforma objetivo es el iPhone 13.

## Instalar

Abre [AXIOM en Safari](https://alvarodesigns34.github.io/AXIOM-/). Pulsa **Compartir → Añadir a pantalla de inicio** y activa **Abrir como app web** si aparece. Abre AXIOM desde el icono nuevo. Espera **Disponible sin conexión** antes de cerrar para probar en modo avión. **Leer texto**, **Aislar objeto** y **Profundidad relativa** descargan sus modelos la primera vez. [Guía de Apple](https://support.apple.com/guide/iphone/turn-a-website-into-an-app-iph42ab2f3a7/ios)

- **Visión.** Abre la cámara o una foto. Captura un fotograma para seleccionar un objeto, aislarlo, leer texto, estimar profundidad relativa o enseñar un ejemplo. Cuando una pista o el recuadro central coinciden de forma repetida con la memoria, AXIOM muestra la etiqueta aprendida.
- **Memoria.** Corregir, eliminar y exportar ejemplos, guardar relaciones verificadas y evaluar con imágenes independientes. Guardar recortes es opcional y local.
- **Laboratorio.** Calibrar una superficie plana con cuatro esquinas y una marca central independiente. Registrar el movimiento de un objeto no personal y exportar su estimación y trayectoria.
- **Ajustes.** Exportar diagnósticos y administrar el acceso privado si se ha conectado un proyecto de AXIOM. La instalación pública funciona localmente mientras el proyecto independiente de Supabase esté pendiente.

## Desarrollo

Requisitos: Node.js 24 recomendado y Python 3 para servir el build estático.

```sh
npm ci
npm test
npx playwright install chromium webkit
npm run test:e2e
npm run dev
```

El servidor de desarrollo se abre en `http://localhost:3000`. Usa HTTPS para cámara, service worker e instalación desde un iPhone. `npm run build` genera `dist/`. GitHub Actions ejecuta las pruebas y publica los builds verificados de `main`.

- [Arquitectura de la versión 0.3 y límites](docs/evolucion.md)
- [Benchmark reproducible y resultados](docs/benchmark.md)
- [Infraestructura privada, sincronización y presupuesto](docs/nube.md)
- [Investigación y validación del prototipo](docs/investigacion.md) · [validación inicial](docs/validacion.md)
- [Procedencia de modelos y licencias](public/TERCEROS.md)
