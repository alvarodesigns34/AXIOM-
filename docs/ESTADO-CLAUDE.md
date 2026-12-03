# Estado del trabajo (relevo entre sesiones)

Rama de trabajo: `claude/kind-cannon-elaurr`. No hay PR abierto: se fusiona en `main` cuando el
propietario lo decida, y solo entonces se publica en GitHub Pages.

## Hecho y verificado

- App 1.0 (Vite + TypeScript + Preact): cámara, seguimiento, reconocimiento local con DINOv2-S,
  enseñanza guiada, memoria con hechos y versiones, migración desde 0.3, asistente Mistral con vista
  previa y confirmación, sincronización, escena (profundidad y texto), laboratorio de movimiento.
- Pruebas: unitarias, legado 0.3 y e2e (Chromium y WebKit) en CI. Todo en verde en el último commit.
- Benchmark CORe50 documentado en `docs/benchmark.md` con sus avisos.
- Servidor Supabase `axiom` desplegado; Mistral probado de verdad (gasto total ≈ 0,0072 USD de 0,50).

## Pendiente del propietario

1. Darse de alta: Ajustes › Crear con código (el código de un solo uso se le entregó por chat).
2. Supabase › Authentication: desactivar «Allow new users to sign up».
3. Confirmar el borrado de la cuenta de pruebas `axiom-pruebas@axiom-test.local` (el conector de
   Supabase pide confirmación para borrar y la pregunta caducó sin respuesta).
4. Prueba física en iPhone 13 con el protocolo de `docs/validacion.md`. Hasta entonces, la compatibilidad
   con iOS **no** está verificada.
5. Fusionar la rama en `main` para publicar.

## Siguientes pasos técnicos (por valor)

- MobileCLIP-S0 fp16 ya está medido (`docs/benchmark.md`): mejor que DINOv2 en categorías, sobre todo con
  1-5 vistas, y con latencia parecida en Chromium. **Descartado para la app por licencia** (pesos de Apple
  solo para investigación no comercial). Siguiente paso posible: buscar un extractor con licencia abierta
  (Apache-2.0/MIT) de calidad parecida y medirlo con el mismo protocolo (`experiments/embed.py`).
- Con los resultados del iPhone: ajustar ritmos del planificador, tamaño de lotes y memoria del extractor.
- Validar el laboratorio contra una referencia física externa antes de mostrar sus cifras como medidas.
- Evaluación en la app con objetos reales del propietario (Memoria › Evaluar) y comparar con CORe50.
- Si el propietario lo pide: dominio propio u origen dedicado (ver `docs/validacion.md#alojamiento`).

## Reglas que no cambian

- Sin gastos nuevos ni servicios de pago sin autorización expresa; tope de Mistral 0,50 USD.
- La clave de Mistral solo vive en los secretos de la Edge Function.
- Nada de reconocimiento facial, personas, matrículas ni localizaciones.
- Lo que propone Mistral es hipótesis hasta que el usuario lo confirma.
