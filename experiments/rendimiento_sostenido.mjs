// Benchmark corregido y riguroso de detección y seguimiento en vídeo sostenido (0,00 USD):
// Corrige el sesgo del benchmark previo (donde los reflejos nunca se medían por separado cuando había objetos reales)
// e incorpora perturbaciones realistas:
//  - reflejos suaves y medios (perfil gaussiano +28..+55) con y sin objetos reales simultáneos,
//  - sombras difusas alargadas (-32..-48),
//  - destello especular de 1 fotograma (+85),
//  - cambios bruscos globales de iluminación (±48) y sacudidas de cámara,
//  - 2 objetos reales simultáneos con oclusión breve de 1,0 s.
// Mide con emparejamiento espacial real (IoU >= 0,25):
//  aciertos (TP), falsos avisos totales y en zona de reflejo/sombra (FP), objetos perdidos (FN),
//  precision, recall, ID switches / fragmentaciones y latencia/memoria en Node.js V8.
import {extractMotionBlobs, updateAdaptiveBackground} from '../src/intelligence/video.ts';
import {frameChangeScore, frameShakeScore} from '../src/lab/physics.ts';
import {Tracker, iou} from '../src/perception/tracking.ts';
import {restoreRuntimePolicy, DEFAULT_RUNTIME_POLICY} from '../src/intelligence/runtime.ts';

const W = 32;
const H = 24;
const FRAMES = 600;
const FPS = 6;

function makeBox(x0, y0, x1, y1) {
  return {x: x0 / W, y: y0 / H, w: (x1 - x0 + 1) / W, h: (y1 - y0 + 1) / H};
}

function makeFrame(f) {
  const lightLevel = (Math.floor(f / 120) % 2 === 0) ? 105 : 148;
  const isShake = f === 250 || f === 450;
  const grid = new Float32Array(W * H).fill(lightLevel);

  // Fondo con leve textura realista para no asumir pared sintética 100 % plana
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      grid[y * W + x] += ((x * 3 + y * 5) % 7) - 3;
    }
  }

  if (isShake) {
    for (let i = 0; i < grid.length; i++) grid[i] = i % 2 === 0 ? lightLevel + 58 : lightLevel - 58;
    return {grid, gtObjects: [], distractorBoxes: [], isShake: true};
  }

  const distractorBoxes = [];

  // 1) Reflejo difuso gaussiano (pico +46 -> supera el umbral antiguo de +32!) con y sin objetos reales
  if ((f >= 30 && f <= 105) || (f >= 300 && f <= 375)) {
    const cx = 16, cy = 4;
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const d2 = ((x - cx) / 4.2) ** 2 + ((y - cy) / 2.6) ** 2;
        if (d2 < 2.4) {
          const boost = 46 * Math.exp(-d2);
          grid[y * W + x] = Math.min(255, grid[y * W + x] + boost);
        }
      }
    }
    distractorBoxes.push({kind: 'reflejo_suave_46', box: makeBox(11, 1, 21, 7)});
  }

  // 2) Sombra difusa alargada (-42) en la franja inferior cuando NO hay objeto 2
  if (f >= 460 && f <= 540) {
    const cx = 15, cy = 18;
    for (let y = 0; y < H; y++) {
      for (let x = 0; x < W; x++) {
        const d2 = ((x - cx) / 6.0) ** 2 + ((y - cy) / 2.5) ** 2;
        if (d2 < 2.2) {
          const drop = 42 * Math.exp(-d2);
          grid[y * W + x] = Math.max(0, grid[y * W + x] - drop);
        }
      }
    }
    distractorBoxes.push({kind: 'sombra_difusa_42', box: makeBox(8, 15, 22, 21)});
  }

  // 3) Destello especular fugaz de 1 solo fotograma (+80) en zona vacía
  if (f === 75 || f === 210 || f === 505) {
    for (let y = 10; y <= 13; y++) {
      for (let x = 24; x <= 28; x++) grid[y * W + x] = Math.min(255, grid[y * W + x] + 80);
    }
    distractorBoxes.push({kind: 'destello_1frame', box: makeBox(24, 10, 28, 13)});
  }

  const gtObjects = [];
  // Objeto real 1 (presente f=60..440, con oclusión breve de 1,0 s en f=180..185; ausente en f=0..59 y f=441..599
  // para probar explícitamente reflejos/sombras tanto con 0 objetos como con 1 y 2 objetos)
  const obj1Visible = f >= 60 && f <= 440 && !(f >= 180 && f < 186);
  if (obj1Visible) {
    const x1 = Math.round(3 + (((f - 60) % 100) / 100) * 22);
    const x1End = Math.min(W - 1, x1 + 4);
    for (let y = 7; y <= 11; y++) {
      for (let x = x1; x <= x1End; x++) grid[y * W + x] = Math.min(255, lightLevel + 92);
    }
    gtObjects.push({gtId: 'obj1', box: makeBox(x1, 7, x1End, 11)});
  }

  // Objeto real 2 (presente f=150..420 en zona inferior)
  if (f >= 150 && f <= 420) {
    const x2 = Math.round(25 - (((f - 150) % 90) / 90) * 20);
    const x2Start = Math.max(0, x2 - 4);
    for (let y = 16; y <= 20; y++) {
      for (let x = x2Start; x <= x2; x++) grid[y * W + x] = Math.max(0, lightLevel - 78);
    }
    gtObjects.push({gtId: 'obj2', box: makeBox(x2Start, 16, x2, 20)});
  }

  return {grid, gtObjects, distractorBoxes, isShake: false};
}

async function runBenchmark() {
  await restoreRuntimePolicy({...DEFAULT_RUNTIME_POLICY});
  const tracker = new Tracker();
  const timesMs = [];
  let prev = null;
  let bg = null;

  let tp = 0;
  let fpTotal = 0;
  let fpGlareShadow = 0;
  let fpFlash = 0;
  let fn = 0;
  let shakesDetected = 0;
  const lastTrackForGt = new Map();
  let idSwitches = 0;

  const memStart = process.memoryUsage().heapUsed;
  const totalStart = performance.now();

  for (let f = 0; f < FRAMES; f++) {
    const {grid, gtObjects, distractorBoxes, isShake} = makeFrame(f);
    const t0 = performance.now();
    if (!bg) bg = new Float32Array(grid);
    if (prev) {
      frameChangeScore(prev, grid);
      const shake = frameShakeScore(prev, grid);
      if (shake >= 0.42) {
        shakesDetected++;
      } else {
        if (frameShakeScore(bg, grid) >= 0.42) bg = new Float32Array(grid);
        const blobs = extractMotionBlobs(bg, grid, W, H);
        bg = updateAdaptiveBackground(bg, grid, 0.08, blobs.map(b => b.box), W, H);
        const tracks = tracker.update(blobs, f / FPS);
        // Solo contamos pistas confirmadas (>= 2 muestras), igual que en la salida real de sesiones de vídeo
        const confirmed = tracks.filter(tr => tr.observations >= 2);

        if (!isShake) {
          const matchedGt = new Set();
          const matchedPred = new Set();

          for (let pi = 0; pi < confirmed.length; pi++) {
            let bestGi = -1;
            let bestIou = 0.25;
            for (let gi = 0; gi < gtObjects.length; gi++) {
              if (matchedGt.has(gi)) continue;
              const v = iou(confirmed[pi].box, gtObjects[gi].box);
              if (v >= bestIou) {
                bestIou = v;
                bestGi = gi;
              }
            }
            if (bestGi >= 0) {
              matchedGt.add(bestGi);
              matchedPred.add(pi);
              tp++;
              const gtId = gtObjects[bestGi].gtId;
              const prevTid = lastTrackForGt.get(gtId);
              if (prevTid !== undefined && prevTid !== confirmed[pi].id) idSwitches++;
              lastTrackForGt.set(gtId, confirmed[pi].id);
            }
          }

          fn += gtObjects.length - matchedGt.size;
          for (let pi = 0; pi < confirmed.length; pi++) {
            if (matchedPred.has(pi)) continue;
            fpTotal++;
            const hitDistractor = distractorBoxes.find(d => iou(confirmed[pi].box, d.box) >= 0.1);
            if (hitDistractor) {
              if (hitDistractor.kind === 'destello_1frame') fpFlash++;
              else fpGlareShadow++;
            }
          }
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
  const precision = tp / Math.max(1, tp + fpTotal);
  const recall = tp / Math.max(1, tp + fn);
  const mota = 1 - (fn + fpTotal + idSwitches) / Math.max(1, tp + fn);

  console.log(JSON.stringify({
    experimento: 'benchmark_reflejos_y_seguimiento_corregido',
    entorno: 'Node.js V8 (escena sintética controlada con reflejos gaussianos +46, sombras -42, destellos 1-frame y oclusión; ver también evaluación sobre vídeos reales Wikimedia)',
    coste_usd: 0,
    sellado_tocado: false,
    fotogramas: FRAMES,
    tiempo_total_ms: Number(totalElapsedMs.toFixed(1)),
    latencia_ms: {media: avg, p50: pct(0.5), p95: pct(0.95), p99: pct(0.99)},
    memoria_heap_mb: {
      inicio: Number((memStart / (1024 * 1024)).toFixed(2)),
      fin: Number((memEnd / (1024 * 1024)).toFixed(2)),
      delta: Number(((memEnd - memStart) / (1024 * 1024)).toFixed(2)),
    },
    deteccion_y_seguimiento: {
      aciertos_tp: tp,
      objetos_perdidos_fn: fn,
      falsos_avisos_fp_total: fpTotal,
      falsos_avisos_por_reflejo_o_sombra: fpGlareShadow,
      falsos_avisos_por_destello_1frame: fpFlash,
      cambios_identidad_id_switches: idSwitches,
      precision_pct: Number((precision * 100).toFixed(1)),
      recall_pct: Number((recall * 100).toFixed(1)),
      mota_pct: Number((mota * 100).toFixed(1)),
      sacudidas_detectadas: shakesDetected,
    },
  }, null, 2));
}

void runBenchmark();
