# AXIOM · Adaptive Visual Intelligence

Prototipo de PWA para investigar percepción visual y aprendizaje local en iPhone. Detecta objetos cotidianos, conserva pistas temporales durante la captura y aprende categorías a partir de recortes etiquetados. La detección, las imágenes y la memoria se procesan en el dispositivo.

## Ejecutar

Requisitos del entorno de desarrollo: Node.js 22 o superior y Python 3 para el servidor de ejemplo.

```sh
npm ci
npm test
npm run dev
```

Abre `http://localhost:3000` en el mismo ordenador. El acceso a la cámara en el iPhone requiere servir la app por HTTPS. En Safari, abre el sitio y usa **Compartir → Añadir a pantalla de inicio**. Espera el estado **Disponible sin conexión** y vuelve a abrir la app. Prueba la cámara y el reconocimiento con el modo avión activado. [Guía de Apple](https://support.apple.com/guide/iphone/turn-a-website-into-an-app-iph42ab2f3a7/ios)

`npm run build` genera `dist/`. Puede publicarse en un alojamiento estático con HTTPS, incluso bajo una subruta. El servicio de desarrollo de Python sirve para pruebas, mientras que GitHub Pages es el candidato para el despliegue. Consulta la [guía de alojamiento y validación](docs/validacion.md#alojamiento).

El prototipo numérico de calibración se ejecuta con `node experiments/planar-motion.mjs`.

## Primer experimento

1. Abre la cámara o elige una foto de un objeto. En cámara, pulsa **Capturar** para fijar el fotograma.
2. Elige un recorte con el dedo o usando una detección de la lista. Guarda una categoría comprobada con un nombre de sesión que identifique la secuencia de captura.
3. Repite con distintas perspectivas y fondos. Si un objeto parecido causa confusión, marca una captura de ese objeto como **Ejemplo negativo**.
4. Captura en otra sesión con condiciones genuinamente distintas y guarda ejemplos de **Evaluación**. Incluye objetos ajenos para medir el rechazo. Pulsa **Evaluar** y lee los recuentos por categoría.
5. Exporta una copia al terminar. La importación reemplaza la memoria tras confirmar. Puedes corregir la etiqueta o eliminar un ejemplo desde la lista de memoria.

Los ejemplos guardan vectores y etiquetas. Usa objetos no personales y evita incluir imágenes de terceros. La cámara se detiene al pasar a segundo plano. Los identificadores de pista son locales a la sesión. La velocidad métrica permanece indeterminada hasta disponer de una calibración válida.

- [Investigación técnica y arquitectura provisional](docs/investigacion.md)
- [Plan de validación y despliegue](docs/validacion.md)
- [Procedencia de modelos y licencias](public/TERCEROS.md)
