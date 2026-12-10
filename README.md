# AXIOM · Plataforma Experimental de Inteligencia Visual y Datos

PWA minimalista de inteligencia visual y análisis experimental que observa, mide en el propio dispositivo y conecta sesiones de cámara o vídeo, reglas sin código, tablas CSV, hipótesis y un **grafo ontológico interactivo**. Cuando quieres una segunda opinión o redactar un dossier ejecutivo, consulta al modelo frontera **`mistral-large-4-0`** vía Supabase solo bajo petición explícita y con auditoría exacta de lo enviado.

> **Estado actual (2026-12-08 · Etapa 15 completada y publicada en `main`, commit `b670012`):**
> - **PWA en producción:** [`https://alvarodesigns34.github.io/AXIOM-/`](https://alvarodesigns34.github.io/AXIOM-/)
> - **Borde Cloudflare (caché global de modelos ONNX y origen aislado):** [`https://axiom.alvarodesigns34.workers.dev/`](https://axiom.alvarodesigns34.workers.dev/)
> - **Dispositivos prioritarios:** **iPad A16 de 11" en horizontal** (`1180×820`, mesa de trabajo de 3 paneles) e **iPhone 13** (`390×844`, captura directa y flujo móvil).
> - **Verificado en CI y en vivo (Chromium + WebKit + Supabase + Cloudflare + Mistral Large 4).** **Pendiente:** medición física en **iPad A16 11"** e **iPhone 13** reales (en especial tiempos/RAM de SigLIP 2 Q4 en Safari iOS); ver [validación](docs/validacion.md).

---

## Capacidades principales

- **Estética Apple claro minimalista y logotipo óptico.** Lienzo claro (`#f5f5f7`), tarjetas elevadas (`#ffffff`), barras translúcidas flotantes, acento azul óptico (`#0066cc`), nuevo icono de prisma óptico (`public/icons/axiom.svg`) y **0 infracciones WCAG 2.2 AA (`axe-core`)**.
- **Motor visual local dual (0 USD, 100 % en el navegador con SHA-256):**
  - **Rápido (`T4 v3` · 23,1 MB):** `dinov2s-t3-q8.onnx` + cabeza `t4-cabeza-v3@3.0.0` (90 categorías cotidianas en español, paridad Python ↔ TS 64/64).
  - **Alta precisión (`SigLIP 2 ViT-B/16 Q4` · 63,2 MB, Apache-2.0):** servido en 2 partes inmutables desde Cloudflare Edge / Supabase Storage (**0 bytes en git**), ensamblado en un buffer con verificación SHA-256 y cabeza `t5-siglip2-cabeza-1.0.0.json` (768D, 90 categorías; **3× más cobertura fuerte en escenas reales** que T4 v2).
- **Enseñar, reconocer y aprender en 1 toque.** Encuadra un objeto, pulsa **+** y gíralo (conservando solo vistas nítidas y no redundantes); reconoce por mayoría temporal y permite confirmar, rechazar o corregir desde la etiqueta.
- **Espacio de trabajo Investigar (`Investigar`, 3 paneles en iPad horizontal):**
  - **Explorar:** sesiones de cámara o **vídeos importados persistentes en IndexedDB v4 (`media`)** con reproductor cuadro a cuadro, re-análisis de tramos/zonas, **mapa espacial dibujable con el dedo** (`ZoneCanvas`), gráfica de tendencia con detección de cambio de régimen (`CUSUM`) y filtro multiobjeto resistente a reflejos y sombras (`MOTA 97,0 %` en benchmark controlado).
  - **Informe IA y Grafo Ontológico:** síntesis local instantánea (`0 USD`) de dinámica de flujo, ráfagas/congestión (CV) y anomalías, ampliable con **`mistral-large-4-0`** (con hasta 2 fotogramas JPEG con limpieza binaria de metadatos APP1–APP15/COM, **0 fotogramas garantizados en `Calle agregada`**), citas tocables que saltan al segundo exacto del vídeo, exportación **HTML/PDF** y **Markdown**, y grafo interactivo de Escenas, Sesiones, Objetos, CSV, Reglas e Hipótesis.
  - **Comparar, Preguntar (14 herramientas + Agente Mistral Large 4), Mediciones (reglas sin código) y Datos (CSV + hipótesis rivales + aprendizaje real con rollback).**
- **Laboratorio de física, Escena y Sincronización.** Velocidad y período pendular con calibración guiada e IC 95 % (`m/s`, `km/h`), búsqueda en todo el encuadre, profundidad relativa (`Depth Anything V2 Small`), OCR (`Tesseract.js`) y sincronización privada por Supabase con cola sin conexión.

AXIOM es de uso **exclusivamente civil**: no realiza reconocimiento facial, identificación ni seguimiento de personas, lectura de matrículas ni recogida de localizaciones.

---

## Cifras y verificación automatizada

- **Pruebas unitarias e integración (`npm test`):** **107/107** en verde (motor de prototipos, paridad Python ↔ TS, `T4 v3`, `SigLIP 2` 768D, agente 14 herramientas, dinámica de flujo e informes IA, ciclos de aprendizaje con rollback, física, privacidad `Calle agregada`, PostgreSQL embebido PGlite para Supabase y Worker de Cloudflare Edge).
- **Legado (`node --test legacy/v03/test/*.test.js`):** **12/12** en verde.
- **E2E (`npm run test:e2e`, Playwright):** **50/50** pruebas activas en verde cubriendo Chromium (iPhone 13, iPad 11" horizontal, escritorio) y WebKit iPhone, incluyendo `axe-core` WCAG 2.2 AA y sin conexión por Service Worker.
- **Presupuesto Mistral (verificado en el servidor el 2026-12-10):** tope global de **2,241184 USD**, que suma los 0,491184 USD gastados antes de la campaña y los 1,75 USD que el propietario autorizó el 2026-12-09. La fábrica de modelos tiene un tope propio de 1,948245 USD. Sin recargas ni compras; **0,00 USD** en el resto de servicios. Detalle y conciliación en [`docs/nube.md`](docs/nube.md).

---

## Desarrollo rápido

Node.js 24 · Vite 8 · TypeScript 7 estricto · Preact 11.

```sh
npm ci
node scripts/axiom3/validar.mjs            # contratos, taxonomía, presupuesto y registro
npm run dev                                # http://localhost:5173
npm run typecheck                          # tsc --noEmit
npm test                                   # 107 pruebas unitarias y backend PGlite
node --test legacy/v03/test/*.test.js      # 12 pruebas legado 0.3
npm run build                              # compila dist/ + Service Worker
AXIOM_CHROMIUM=/usr/bin/google-chrome npm run test:e2e
```

La cámara y el Service Worker requieren HTTPS (o `localhost`). El flujo de GitHub Actions ([`.github/workflows/axiom.yml`](.github/workflows/axiom.yml)) verifica todo en cada push y publica automáticamente en GitHub Pages desde `main`.

---

## Documentación técnica

- [Estado actual y relevo técnico](docs/ESTADO-CLAUDE.md) — **empieza por aquí si retomas el proyecto en un chat nuevo**
- [Instrucciones para agentes y reglas innegociables](AGENTS.md)
- [Hoja de ruta integrada (Etapas 1–15)](docs/axiom3/hoja-de-ruta.md)
- [Relevo Fase 1 → Fase 2 (histórico y mandato)](docs/axiom3/relevo-fase2.md)
- [Arquitectura actual de la aplicación](docs/arquitectura.md)
- [Nube: Supabase, Mistral Large 4, Cloudflare Edge y presupuesto](docs/nube.md)
- [Validación en dispositivos y protocolo físico](docs/validacion.md)
- [Extractores y benchmarks](docs/extractores.md) · [Benchmark 1.0](docs/benchmark.md) · [Mejora con el uso](docs/mejora.md)
- [Procedencia de modelos y licencias de terceros](public/TERCEROS.md)
- [Especificación original AXIOM 3.0](docs/axiom3/especificacion.md)
