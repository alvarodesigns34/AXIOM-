# Operación Horizonte · inventario visual y auditoría (2026-12-10)

> **Todo es emulación.** Las capturas salen de Chromium (Playwright) con la ventana, la escala y el tacto de cada
> dispositivo. No es Safari, ni un iPhone 13 ni un iPad A16 físicos. La cámara es un vídeo simulado
> (`--use-file-for-fake-video-capture`). Las pruebas en hardware siguen pendientes (`docs/validacion.md`).

## Cómo se generan

```sh
npm run build && npx vite preview --host 127.0.0.1 --port 3102
AXIOM_CHROMIUM=/usr/bin/google-chrome node scripts/inventario-visual.mjs http://127.0.0.1:3102/ salida/inventario camara.y4m
```

`scripts/inventario-visual.mjs` recorre 23 estados por perfil y, si hay contenido desplazable, captura también el final.
Perfiles: iPhone 13 (390×844 @3), iPad 11" en horizontal (1180×820 @2) y en vertical (820×1180 @2), y Windows a 1024,
1366 y 1920 px. Registra también el desbordamiento horizontal y los errores de consola.

## Mapa de pantallas y estados recorridos

| Zona | Estados capturados |
|---|---|
| Portada | vacía, con datos, sin conexión |
| Ajustes | arriba y final (cuenta, reconocimiento, motor, privacidad, avanzado) |
| Investigar | vacío; con ejemplo: Explorar, Informe, Comparar, Preguntar, Mediciones y Datos |
| Memoria y Evolución | hojas completas |
| Foto | identificar (gato), foco, Enseñar, Preguntar, Escena |
| Cámara | identificar, modo Grabar, grabando (6 s), informe tras grabar, Medir |
| Errores | cámara denegada |

## Hallazgos del «antes» (`925fc46`) y qué se hizo

| # | Hallazgo | Dónde | Estado |
|---|---|---|---|
| 1 | Estética genérica de clon iOS claro, sin identidad propia | todas | Identidad «Observatorio»: tokens nuevos, grafito, filetes, datos en monoespaciada, señal menta y ámbar |
| 2 | La barra de 6 secciones de Investigar se corta en iPhone («Medici…») | iPhone, Investigar | Rejilla 3×2 |
| 3 | La portada sumaba las sesiones del ejemplo a las cifras reales («6 grabaciones») | portada | Las sesiones de ejemplo se cuentan aparte y se avisa |
| 4 | Jerga en Ajustes («T4 v3», «SigLIP 2», «3× más acierto» sin respaldo) | Ajustes | Lenguaje llano; se retira la cifra sin respaldo |
| 5 | La portada no explica qué pasa al grabar | portada | Recorrido en tres pasos: Observa, Graba e Investiga |
| 6 | Escritorio de 1920 px: franja estrecha, mucho vacío y texto diminuto | Windows | Rejilla más ancha a partir de 1500 px y cuerpo de 16 px; **sigue siendo mejorable** |
| 7 | El aviso de ejemplo tapa contenido del informe en iPhone | iPhone | Pendiente |
| 8 | Al importar un vídeo solo se analizaban los primeros 30 s y la sesión quedaba en 30 s **sin avisar** | Investigar → Importar vídeo | Corregido: hasta 10 min |
| 9 | El paso «foco» (tocar la etiqueta) no encuentra la etiqueta tras 6 s con el gato en Chromium | foto | Pendiente de investigar (puede ser el tiempo de carga de los motores) |
| 10 | Grabar una escena fija simulada con zoom lento genera unos 25 eventos en 6 s | cámara | Lo marca como «cámara movida»; es coherente con el zoom, pero hay que revisar el ruido de eventos |

Una corrección a la primera lectura: la imagen que parecía «residual» en la cámara es el fotograma simulado (taza y
adaptador de CORe50), no un fallo.

## Auditoría funcional (estado verificado en esta sesión)

| Función | Qué hace realmente | Verificado con |
|---|---|---|
| Presencia humana | Conteo, densidad y tercios agregados por tramos de 5 s; nunca guarda cajas ni identidades | `test/unit/people.test.ts`; banco de 200 imágenes de Open Images (validación) |
| Anonimización | Tapa a las personas en toda imagen que sale hacia Mistral; si no puede comprobarlo, no la envía | 91 % de las personas tapadas ≥ 90 % (95 % de las grandes); `experiments/resultados/personas-anonimas-2026-12-10.json` |
| Revisión completa del vídeo | Tramos con memoria, segunda pasada y cobertura medida con lo enviado | `test/unit/review.test.ts`; prueba real con Large 4 (`experiments/video/`) |
| Edge | v22 `axiom-edge-8`, idéntica al repositorio (comprobado byte a byte) | `npm test` (backend) |

El resto de funciones (Enseñar, Evolución, Laboratorio, agente, reglas, CSV, sincronización…) está cubierto por la
batería existente (175 pruebas unitarias, 42 E2E). Su auditoría detallada queda en la lista de pendientes del relevo.

## Antes y después (hojas de contacto, emulación)

Están en [`capturas/`](capturas/). Antes: `antes-*.jpg` (`925fc46`). Después: `despues-*.jpg` (`9f11550`). En el
«después» los seis perfiles no tienen desbordamiento horizontal. El único paso que falla en todos es tocar la etiqueta
del foco (hallazgo 9, pendiente).
