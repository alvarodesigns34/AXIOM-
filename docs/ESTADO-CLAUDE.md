# Estado del trabajo (relevo entre sesiones)

Rama de trabajo: `claude/kind-cannon-elaurr`. AXIOM 2.0 se publicó el 2026-12-03 en `main` (avance rápido,
con la CI completa en verde y prueba de humo contra la web publicada), como pidió el propietario.
## Mañana del 2026-12-05: T1b y T1c sin candidato aprobado

- **T1b.** Los negativos fuera del vocabulario arreglan el error de la corrida 02, que nombraba clases que nunca vio.
  Con la calibración ponderada, la cobertura se queda en 0,19.
- **T1c (media de parches).** La cobertura sube a 0,50, pero en desarrollo fresco la precisión es 0,939, por debajo
  del 0,95 exigido.
- **Examen sellado.** No se hace. Van 1 de las 10 consultas de F2.
- **T1d (más desconocidos, datos nuevos de antigravity).**
  - En desarrollo fresco, la precisión es 0,9466 frente al 0,95 exigido, con cobertura 0,44.
  - Es negativo por 0,0034.
  - Con la excepción del propietario (0,947), fue al examen: **rechazado en S2**, con precisión 0,912 y ECE 0,030.
    Van 2 de 10 consultas.
- **Siguiente.** Decide el propietario: T2 (extractor mayor o adaptado) o un vocabulario mayor. Detalle en
  `fabrica/evaluacion/t1-f2/README.md`.

## Resumen de la noche del 2026-12-05 (Claude en solitario, por decisión del propietario)

- **T1 completo, de principio a fin.**
  - **Datos.** 14 434 fotos descargadas de las fuentes oficiales y verificadas una a una.
  - **Corrida 01.** Sin candidato: el umbral de la regla congelada quedaba justo en el 95 %.
  - **Corrida 02.** Aprobada por usted, con un umbral prudente. Produce el candidato `t1-f2-afine@0.3.0`, que pasa
    la revisión independiente de un subagente.
  - **Examen sellado único (S2): rechazado.**

    | Medida | Valor | Requisito |
    | --- | ---: | ---: |
    | Precisión | 0,798 | ≥ 0,95 |
    | ECE | 0,283 | ≤ 0,05 |
    | Cobertura | 0,465 | cumple |
    | AUROC | 0,922 | cumple |

  - **Causa.** La cabeza nombra objetos de clases que nunca vio. Detalle en `fabrica/evaluacion/t1-f2/README.md`.
- **Producción.** `main` está en `28ee67c`: laboratorio nuevo y ajuste «Modelos experimentales» (todavía sin
  modelo). La CI pasó en verde, el despliegue terminó bien y la web publicada sirve la misma compilación. La prueba
  de humo en Chromium no dio errores.
- **Siguiente.** Plan T1b (`docs/axiom3/plan-t1b.md`): negativos fuera del vocabulario como datos nuevos y un
  desarrollo que imite la mezcla de S2.
- **Herramientas corregidas.**
  - `decidir.py --tarea t1`: el import y la búsqueda del resultado.
  - Contratos ampliados de forma aditiva.
  - Datos «condicionados» aceptados solo con una recepción certificada.


## Resumen consolidado para el propietario (2026-12-04, noche)

- **Gobernanza.** El mandato maestro queda registrado (`docs/axiom3/gobernanza.md`) y Claude es el director
  técnico.
  - La cola de trabajo es `coordinacion/hitos.json` y se puede ver con `node scripts/axiom3/tablero.mjs`.
  - La hoja de ruta es `docs/axiom3/hoja-de-ruta.md`.
- **F1.** Cumplen A-F1-1, A-F1-3, A-F1-6, A-F1-7 y A-F1-8.
  - A-F1-4 está registrado como no cumplido, con 36 de 50.
  - A-F1-5 es negativo, así que T1 se entrena solo con etiquetas humanas.
  - **Falta A-F1-2.** Se resuelve con el plan prerregistrado §6.3, que usted autorizó: 29 clases, filtro OWLv2
    validado antes de usarlo y una auditoría definitiva única.
- **En marcha:**
  - antigravity: filtro OWLv2 y simulaciones físicas;
  - codex: preparación de T1 y motor físico.
  - Producción (`main`) no cambia.
- **Carriles inactivos.** Desde las 17:29 UTC no hay entregas nuevas (revisiones de las 18:10, 18:56 y 20:27).
  - La causa probable es que sus plataformas no se reanudan solas: antigravity documentó el límite de su
    programador.
  - Para reactivarlos, el propietario les envía el mensaje fijo, que remite a la cola `coordinacion/hitos.json`.
- **F1 certificada (2026-12-04).** El propietario aceptó el residuo de privacidad. F2-T1 está autorizado: solo T1,
  en CPU y con 0 USD.
  - El registro certificado (32 clases, 14 434 filas) está en `fabrica/evaluacion/registro-t1/`.
  - Codex entrena. Claude hará una sola evaluación sellada.
- **Dependencias suyas:**
  - Siguen abiertas las de «Pendiente del propietario», más abajo. La prueba en el iPhone 13 es la más valiosa.
  - De F1 no hay ninguna nueva. Aparecería una solo si la auditoría definitiva falla, porque entonces haría falta
    una revisión humana independiente.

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
- Codex: C1–C5 integrados (C3 en `629111c`).
- Antigravity (auditoría de `422df94`):
  - integrados A0, A1, A2, A5 y A6;
  - A3 y A4 esperan correcciones;
  - A0.1 está recomendado.
- S2 sellado en su v1.1: 31 desconocidos que eran subclases de clases conocidas, retirados sin usar modelos.
- Criterios propios de T1 implementados (`fabrica/evaluacion/t1.py`).
- CORe50: las sesiones 3, 7, 10 y 11 están selladas.
- **C3 reproducido de forma exacta** e integrado como experimento negativo: precisión de desarrollo 40/74 y 4/16
  desconocidos rechazados.
- Integrados además A4, A4.1 y A5. T1 queda conectado a `evaluar.py` y `decidir.py`, con criterios T1 v2, y hay
  paridad completa de paquetes.
- **F0 bloqueado solo por A3.2** (antigravity): defectos de privacidad, red y presupuesto en la receta de Open
  Images. A0.2 es recomendable. Plan y decisiones del propietario en `docs/axiom3/plan-f1-f2.md` §1, §2.4 y §6.

- **2026-12-04 (madrugada): F1-K5 cerrado.**
  - Compromisos publicados. Solo excluye lo sellado: los fotogramas permitidos de CORe50 se conservan.
  - Particiones de F1 v2.0 prerregistradas, por autor en train y validation, sin cambiar los criterios.
  - Listos el contrato `fila-f1/1`, el auditor K3 y el tipo de evaluación de S3.
  - Decisiones para antigravity en `coordinacion/solicitudes/claude-20261204-f1-decisiones-antigravity.md`.

- **2026-12-04 (tarde): auditoría de los datos reales de F1. F1 no se puede cerrar todavía.**
  - Integrados antigravity `3fc273d` y codex `564ad68` con `merge --no-ff`. El propietario autorizó el CDN
    `us.gcp.cdn.hf.co` solo para los maestros; está registrado en `presupuesto.json`.
  - A-F1-4 llega a **36/50** con las reglas v2: dos recuentos independientes idénticos.
  - Decisiones D1 (alcance de A-F1-4) y D2 (paridad sin canal de vectores) pendientes del propietario.
  - Dictamen: `coordinacion/solicitudes/claude-20261204-k3-dictamen-f1.md`.
  - Aceptación y propuesta de F2: `coordinacion/solicitudes/claude-20261204-f1-aceptacion-y-propuesta-f2.md`.
  - Siguiente: revisar las correcciones de antigravity (D-11 a D-15 y los 2 ids de CORe50) y, tras el piloto de
    maestros, K2 vectorial y la auditoría del residuo de privacidad.
  - **Pendiente del propietario:** autorizar o no el CDN `us.gcp.cdn.hf.co`. Sin él, OWLv2 queda fuera y SigLIP2
    se descarga por GCS.
- **2026-12-04 (noche): F1-K1 (S2 v1.2, 3503 recortes, vectores de producción) y F1-K4 (S3, 450 imágenes de
  ObjectNet) integrados.** F1-K5 en curso: S2 y S3 listas, falta S1. Punto de control en
  `coordinacion/estado/claude.md`.
- **2026-12-04 (tarde): F0 cerrada y F1 activada** tras integrar A3.2, A0.2 y el laboratorio de codex. Punto de
  control en `coordinacion/estado/claude.md`.
- **2026-12-04: dirección técnica autónoma.**
  - F1 está autorizada de forma condicionada y registrada, pero **no activada**: A3.2 aún no está publicado.
  - Hechos: tablero e hitos con validación en CI, diagnóstico T1, herramientas F1-K1/K2/K4/K5 y plan §2.5.
  - Punto de control en `coordinacion/estado/claude.md`.
  - Para continuar: «Continúa AXIOM 3.0: revisa A3.2 y, si pasa, cierra F0 y activa F1».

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
