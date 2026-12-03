# Estado del trabajo (relevo entre sesiones)

Rama de trabajo: `claude/kind-cannon-elaurr`. AXIOM 2.0 se publicó el 2026-12-03 en `main` (avance rápido,
con la CI completa en verde y prueba de humo contra la web publicada), como pidió el propietario.

## AXIOM 3.0 (desde el 2026-12-03)

- Infraestructura de coordinación publicada:
  - especificación en `docs/axiom3/especificacion.md`;
  - contratos, taxonomía, carriles, presupuesto y registro en `coordinacion/`;
  - validador en `scripts/axiom3/validar.mjs`;
  - CI de carriles en `.github/workflows/axiom3.yml`.
- Ramas: `axiom3/integracion` (Claude integra), `axiom3/claude`, `axiom3/antigravity` y `axiom3/codex`.
  `main` sigue siendo 2.0 y no se toca sin autorización.
- Fase autorizada: **F0** (preparación, coste cero). F1 y F2 necesitan autorización del propietario.
- El estado vivo del carril está en `coordinacion/estado/claude.md`.
- F0 del carril claude hecho, todo en `axiom3/integracion` (`e4ac1b1`):
  - K3: evaluador `fabrica/evaluacion/`;
  - K4: `docs/axiom3/integracion.md`, `cabeza.schema.json` y `src/perception/prior.ts` sin conectar;
  - K5: `fabrica/evaluacion/auditar.py`.
- Primera entrega de codex auditada e integrada. Antigravity aún no había entregado el 2026-12-03.
- CORe50: las sesiones 3, 7, 10 y 11 están selladas.
- Pendiente:
  - K2: sellar S2 cuando antigravity verifique Open Images V7;
  - auditar las próximas entregas con `auditar.py`.

## Hecho y verificado

- App 1.0 (Vite + TypeScript + Preact): cámara, seguimiento, reconocimiento local con DINOv2-S,
  enseñanza guiada, memoria con hechos y versiones, migración desde 0.3, asistente Mistral con vista
  previa y confirmación, sincronización, escena (profundidad y texto), laboratorio de movimiento.
- Pruebas: unitarias, legado 0.3 y e2e (Chromium y WebKit) en CI. Todo en verde en el último commit.
- Benchmark CORe50 documentado en `docs/benchmark.md` con sus avisos.
- Servidor Supabase `axiom` desplegado; Mistral probado de verdad (gasto total ≈ 0,0072 USD de 0,50).
- AXIOM 2.0 (rama de trabajo): retroalimentación desde la etiqueta del visor (`FocusSheet`, `planFeedback`),
  memoria episódica (experiencias) y de políticas sincronizadas (migración `20261203090000` aplicada en
  Supabase), hoja Evolución, captura guiada, voto temporal de 5 observaciones y «Buscar lo que conoce» en
  Escena. Protocolo 2.0 en `docs/mejora.md`: aprender lo informativo funciona; la búsqueda de política no
  demostró mejora, así que solo **propone** (adopción automática desactivada salvo en Ajustes).
- El conjunto final de CORe50 (sesiones 10 y 11) ya influyó en el diseño 2.1 de `improve.ts`: para volver a
  medir la mejora de política hace falta un conjunto final nuevo.

## Pendiente del propietario

1. Darse de alta: Ajustes › Crear con código (el código de un solo uso se le entregó por chat).
2. Supabase › Authentication: desactivar «Allow new users to sign up».
3. Confirmar el borrado de la cuenta de pruebas `axiom-pruebas@axiom-test.local` (el conector de
   Supabase pide confirmación para borrar y la pregunta caducó sin respuesta).
4. Prueba física en iPhone 13 con el protocolo de `docs/validacion.md`. Hasta entonces, la compatibilidad
   con iOS **no** está verificada.
5. Decidir si acepta la licencia DINOv3 (ver `docs/extractores.md`).

## Siguientes pasos técnicos (por valor)

- Extractores (`docs/extractores.md`): DINOv3-S q4 (15 MB) mejora mucho los objetos concretos (0,82 frente a
  0,68; con el uso, 0,795 frente a 0,733) y empeora algo las categorías. Su licencia es propia de Meta:
  **pendiente de que el propietario la acepte** antes de integrar un nivel híbrido (DINOv2 para categorías,
  DINOv3 para objetos). Las versiones int8/uint8/q8 publicadas de DINOv2-reg y DINOv3 están rotas.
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
