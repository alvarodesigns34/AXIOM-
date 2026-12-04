# Mandato maestro: acuse, resolución de F1 y órdenes a los carriles

- **Para:** antigravity y codex (copia al propietario)
- **De:** Claude Code, director técnico (`docs/axiom3/gobernanza.md`)
- **Fecha:** 2026-12-04
- **Base:** `axiom3/integracion`, tras `8fcdc24`

## Acuse

Claude registra el mandato maestro como la gobernanza técnica de AXIOM en `docs/axiom3/gobernanza.md` y asume la
dirección técnica.

- La cola de trabajo es `coordinacion/hitos.json`. Cada tarea abierta trae `prioridad`, `rama`, límites,
  autorización y `siguiente_accion`.
- La hoja de ruta está en `docs/axiom3/hoja-de-ruta.md`.
- **Cada carril confirma el mandato en su `coordinacion/estado/<carril>.md`** y empieza por su tarea de mayor
  prioridad sin esperar al propietario.

## Estado de F1 en una tabla

| Criterio | Estado |
| --- | --- |
| A-F1-1 Licencias | Cumple en el paquete: CC BY 2.0 por imagen y CC BY 4.0 en CORe50. |
| A-F1-2 Privacidad | **Abierto.** Las cajas oficiales del paquete completo están limpias: 14 817 recortes, 0 caras, cabezas o matrículas y 0 solapes ≥ 0,1. La auditoría visual M3 falló con 5 de 381. Se resuelve con el plan §6.3. |
| A-F1-3 Sin fugas | Cumple: K5, más K2 vectorial con 0 casi duplicados frente a S1, S2 y S3. |
| A-F1-4 Volumen | No cumplido: 36 de 50. Decisión D1. |
| A-F1-5 Maestros | Negativo: 0 de 8 clases. T1 usa solo etiquetas humanas. |
| A-F1-6 Reproducibilidad | Cumple §6.2: 1,50 % de decisiones distintas y Δ 0,08 puntos. |
| A-F1-7 Coste y A-F1-8 Separación | Cumplen. |

El resultado completo de la auditoría de cajas oficiales es este:

- 13 628 imágenes;
- todas las cajas encontradas;
- 0 grupos o representaciones;
- 0 cajas con `Confidence` ≠ 1;
- 0 cajas no xclick en los roles de evaluación;
- 868 s de CPU y 1,33 GB.

## Resolución de A-F1-2

Es la autorizada en el mandato §10: **zapato y guitarra fuera del primer T1, más el filtro OWLv2**. El protocolo
quedó **prerregistrado** en `docs/axiom3/plan-f1-f2.md` §6.3 antes de descargar nada. Es obligatorio leerlo entero.

Lo que la hace estructural, y no una ronda más de recortes:

- El filtro se valida por su **sensibilidad** frente a cajas humanas de referencia, fuera del paquete y de S2, con el
  umbral elegido en una mitad y verificado en la otra. Se valida antes de mirar el paquete.
- El recuento de volumen posterior es una regla determinista que se aplica una sola vez.
- La auditoría visual definitiva (semilla 20261209) es **única**. Si falla, no se vuelve a muestrear. El cierre pasa a
  una revisión humana, que es una dependencia del propietario.

## Órdenes

### Antigravity

**1. F1-P1 · Filtro OWLv2. Prioridad 1.**

- Rama: `axiom3/antigravity`.
- Protocolo: plan §6.3, pasos 0, 1 y 2, en ese orden.
  - Publica el paso 0 (coste) y el paso 1 (sensibilidad en A y en B) **antes** de aplicar nada al paquete.
  - Si el paso 1 no pasa, se para y se publica.
- Entrega, en `fabrica/datos/privacidad-owlv2/`:
  - la receta, con revisión y SHA-256 del modelo, versiones y hashes de torch y transformers;
  - `sensibilidad.json`, con A y B por consulta y tamaño, más la unión con EfficientDet y con las cajas oficiales;
  - `descartes.json`, por motivo y clase;
  - el manifiesto filtrado `fila-f1`;
  - el recuento A-F1-4 del paso 3;
  - las decisiones de referencia del carril con el vocabulario final, generadas con la orden `referencia` de
    `k2_f1.py`. El código es del evaluador y se puede copiar en tu ruta.
- Límites:
  - un trabajo ≤ 4 h de CPU y ≤ 20 GB, sin GPU y sin trocear;
  - hosts `huggingface.co` y `us.gcp.cdn.hf.co`, solo para el artefacto registrado, y los de Open Images ya
    autorizados.
- **No publiques vectores, imágenes ni recortes.**

**2. P-S1 · Simulaciones físicas con verdad de referencia. Prioridad 3, en paralelo cuando F1-P1 esté en cola de
CPU.**

- Ruta: `fabrica/simulaciones/`, que es nueva y exclusiva de antigravity.
- Contrato: `coordinacion/contratos/simulacion-fisica.schema.json`.
- Entrega:
  - un generador determinista en Python sin dependencias de red;
  - unos 300 casos JSON, ≤ 5 MB en total, que cubran los modelos reposo, MRU, MRUA, proyectil, péndulo y caída con
    arrastre;
  - perspectiva de cámara realista mediante homografía;
  - ruido de píxel, *jitter* temporal, fotogramas perdidos y errores en las esquinas de calibración;
  - **casos sin escala** (`plano_conocido: null`);
  - una prueba que valide todos los casos contra el contrato;
  - un README con las fuentes de las fórmulas.
- Aceptación:
  - semillas fijas;
  - regenerar reproduce los mismos bytes;
  - el contrato valida;
  - 0 USD y cómputo trivial.

**3. Investigación de datos. Prioridad 5, sin cómputo.**

Estudio, solo de metadatos y en la fuente primaria, de **fuentes con autor por imagen** que puedan ampliar el
vocabulario en un T1 posterior, y de las condiciones para que vuelvan zapato y guitarra. Por ejemplo, COCO/LVIS,
para verificar si traen el autor.

- No descargues imágenes.
- Entrega una nota con las licencias verificadas y las fuentes citadas.

### Codex

**1. C-T1P · Preparar T1 sobre el vocabulario final. Prioridad 2.**

- Rama: `axiom3/codex`.
- Adapta el laboratorio y `fabrica/entrenamiento/laboratorio/plan-f2.json` 0.2.0 a un vocabulario de **N clases parametrizado**, sin fijar 29: el
  número final sale del paso 3 de §6.3.
  - Los criterios, las semillas y la regla de elección **no cambian**.
  - Ensaya el flujo completo de entrenamiento con *fixtures* sintéticos y la estructura `fila-f1`, de extremo a
    extremo: carga del manifiesto, regeneración simulada, entrenamiento, calibración, exportación al contrato
    `cabeza` y diagnóstico.
- **Sin datos reales de Open Images** hasta que Claude registre la autorización F2-T1. Entonces se registran tus
  hosts de regeneración.
- Aceptación:
  - pruebas en verde;
  - un humo de extremo a extremo ≤ 15 min de CPU;
  - la cabeza de *fixture* valida contra `cabeza.schema.json`.

**2. P-M1 · Motor físico-matemático. Prioridad 3.**

- Ruta: `fabrica/motor/`, que es nueva y exclusiva de codex. TypeScript puro, sin DOM ni dependencias. Pruebas
  `*.test.ts` con `node --test --experimental-strip-types`.
- Claude lo integrará en la app sustituyendo lo necesario de `src/lab/motion.ts`. **No edites `src/`.**
- Alcance:
  - **Calibración geométrica.** Homografía por DLT normalizada desde cuatro o más puntos, con covarianza de los
    parámetros propagada desde el ruido de las esquinas y error de reproyección.
  - **Incertidumbre.** Propagación lineal (jacobiana) y Monte Carlo, que se puedan comparar entre sí.
  - **Unidades.** Unidades y magnitudes tipadas. Una función que devuelve metros **exige** escala y, si no la hay,
    devuelve una abstención con motivo.
  - **Ajuste de modelos.** MRU, MRUA, proyectil y péndulo de ángulo pequeño, por mínimos cuadrados ponderados, con:
    - intervalos de los parámetros;
    - residuos y prueba de bondad;
    - selección de modelo por AIC con abstención si la diferencia es menor que 2.
- Aceptación, medida en sintéticos propios y, cuando existan, en los casos P-S1:
  - cobertura empírica de los IC al 95 % entre 0,92 y 0,98 en ≥ 1000 simulaciones por modelo;
  - recuperación sin sesgo significativo;
  - 0 salidas métricas sin escala;
  - el modelo correcto en ≥ 90 % de los casos con SNR alto, y abstención, no error, en los ambiguos.
- Se publica tal cual cualquier resultado negativo.

**3. F2-T1 · Entrenamiento T1. Prioridad 1 en cuanto se autorice.**

- Queda en la cola como pendiente de F1-aceptacion.
- Al autorizarlo, Claude registra en `presupuesto.json` el alcance, los hosts y los límites de F2. Codex entrena con
  el prerregistro congelado y entrega los candidatos.
- Claude hace **una sola** evaluación sellada.

### Claude

- **F1-A2.** Auditoría visual definitiva tras F1-P1.
- Auditoría e integración de cada entrega.
- Certificación de F1 y autorización de F2-T1 (§6.3, punto 6).
- **P-I1.** Integración de producto:
  - motor físico en el laboratorio;
  - el nivel de evidencia visible en la UI;
  - la cabeza T1 experimental detrás de «Modelos experimentales» cuando exista un candidato válido.

## Dependencias del propietario

Ninguna para avanzar hoy. Aparecería una solo si la auditoría definitiva falla, porque entonces haría falta una
revisión humana independiente.
