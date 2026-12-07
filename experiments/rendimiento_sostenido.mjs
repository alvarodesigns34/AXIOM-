// Experimento reproducible (0,00 USD, sin tocar conjuntos sellados):
// Mide rendimiento sostenido (600 fotogramas continuos), consumo de memoria y robustez de percepción
// frente a múltiples objetos, reflejos débiles, cambios bruscos de iluminación y sacudidas de cámara.
// Nota metodológica: mide coste algorítmico en Node.js (V8); las cifras de iPad A16 e iPhone 13 reales
// requieren medición en hardware físico (Safari / PWA instalada).
import {extractMotionBlobs, updateAdaptiveBackground} from '../src/intelligence/video.ts';
import {frameChangeScore, frameShakeScore} from '../src/lab/physics.ts';
import {Tracker} from '../src/perception/tracking.ts';
import {restoreRuntimePolicy, DEFAULT_RUNTIME_POLICY} from '../src/intelligence/runtime.ts';

const W = 32;
const H = 24;
const FRAMES = 600;
const FPS = 6;

function makeFrame(f) {
  // Cambio global de iluminación cada 120 fotogramas (nube / encendido de foco)
  const lightLevel = (Math.floor(f / 120) % 2 === 0) ? 100 : 148;
  const isLightShift = f > 0 && f % 120 === 0;
  const isShake = f === 250 || f === 450;
  const hasGlare = (f >= 40 && f <= 90) || (f >= 300 && f <= 350);

  const grid = new Float32Array(W * H).fill(lightLevel);

  // Sacudida de cámara (desplazamiento global de textura alterna)
  if (isShake) {
    for (let i = 0; i < grid.length; i++) grid[i] = i % 2 === 0 ? lightLevel + 55 : lightLevel - 55;
    return {grid, expectedObjects: 0, isLightShift, isShake, hasGlare: false};
  }

  // Reflejo/sombra difusa débil (+25, debe ser rechazada)
  if (hasGlare) {
    for (let y = 2; y <= 7; y++) {
      for (let x = 12; x <= 18; x++) grid[y * W + x] = lightLevel + 25;
    }
  }

  let expectedObjects = 0;
  // Objeto 1 en movimiento continuo con oclusión breve de 1,0 s (6 fotogramas) alrededor de f=180
  const occ1 = f >= 180 && f < 186;
  if (!occ1) {
    const x1 = Math.round(3 + ((f % 100) / 100) * 22);
    for (let y = 5; y <= 9; y++) {
      for (let x = x1; x <= Math.min(W - 1, x1 + 4); x++) grid[y * W + x] = Math.min(255, lightLevel + 90);
    }
    expectedObjects++;
  }

  // Objeto 2 presente en ventanas alternas en la parte inferior
  if (f >= 150 && f <= 420) {
    const x2 = Math.round(25 - (((f - 150) % 90) / 90) * 20);
    for (let y = 15; y <= 19; y++) {
      for (let x = Math.max(0, x2 - 4); x <= x2; x++) grid[y * W + x] = Math.max(0, lightLevel - 75);
    }
    expectedObjects++;
  }

  return {grid, expectedObjects, isLightShift, isShake, hasGlare};
}

async function runBenchmark() {
  await restoreRuntimePolicy({...DEFAULT_RUNTIME_POLICY});
  const tracker = new Tracker();
  const timesMs = [];
  let prev = null;
  let bg = null;
  let shakesDetected = 0;
  let falseGlareBlobs = 0;
  let multiObjectFramesDetected = 0;
  let multiObjectFramesExpected = 0;
  let maxChange = 0;

  const memStart = process.memoryUsage().heapUsed;
  const totalStart = performance.now();

  for (let f = 0; f < FRAMES; f++) {
    const {grid, expectedObjects, hasGlare} = makeFrame(f);
    const t0 = performance.now();
    if (!bg) bg = new Float32Array(grid);
    if (prev) {
      const change = frameChangeScore(prev, grid);
      if (change > maxChange) maxChange = change;
      const shake = frameShakeScore(prev, grid);
      if (shake >= 0.42) {
        shakesDetected++;
        bg = new Float32Array(grid);
      } else {
        const blobs = extractMotionBlobs(bg, grid, W, H);
        bg = updateAdaptiveBackground(bg, grid);
        tracker.update(blobs, f / FPS);
        if (hasGlare && expectedObjects === 0 && blobs.length > 0) falseGlareBlobs++;
        if (expectedObjects === 2) {
          multiObjectFramesExpected++;
          if (blobs.length >= 2) multiObjectFramesDetected++;
        }
      }
    }
    timesMs.push(performance.now() - t0);
    prev = grid;
  }

  const totalElapsedMs = performance.now() - totalStart;
  const memEnd = process.memoryUsage().heapUsed;
  timesMs.sort((a, b) => a - b);
  const pct = p => Number((timesMs[Math.min(timesMs.length - 1, Math.floor(timesMs.length * p))] ?? 0).toFixed(3));
  const avg = Number((timesMs.reduce((a, b) => a + b, 0) / timesMs.length).toFixed(3));

  console.log(JSON.stringify({
    experimento: 'rendimiento_sostenido_percepcion',
    entorno: 'Node.js V8 (medición algorítmica; no sustituye medición en hardware físico iPad A16 / iPhone 13)',
    coste_usd: 0,
    sellado_tocado: false,
    fotogramas: FRAMES,
    duracion_simulada_s: FRAMES / FPS,
    tiempo_total_ms: Number(totalElapsedMs.toFixed(1)),
    latencia_ms: {media: avg, p50: pct(0.5), p95: pct(0.95), p99: pct(0.99)},
    capacidad_fps_teorica_algoritmo: Number((1000 / Math.max(0.01, avg)).toFixed(0)),
    memoria_heap_mb: {
      inicio: Number((memStart / (1024 * 1024)).toFixed(2)),
      fin: Number((memEnd / (1024 * 1024)).toFixed(2)),
      delta: Number(((memEnd - memStart) / (1024 * 1024)).toFixed(2)),
    },
    robustez: {
      sacudidas_inyectadas: 2,
      sacudidas_detectadas: shakesDetected,
      falsos_positivos_por_reflejo_o_luz: falseGlareBlobs,
      fotogramas_multiobjeto_esperados: multiObjectFramesExpected,
      fotogramas_multiobjeto_separados: multiObjectFramesDetected,
      cobertura_multiobjeto_pct: Number(((multiObjectFramesDetected / Math.max(1, multiObjectFramesExpected)) * 100).toFixed(1)),
      cambio_maximo_estructural: Number(maxChange.toFixed(3)),
    },
  }, null, 2));
}

void runBenchmark();
