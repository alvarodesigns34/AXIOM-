// Evaluación real sobre VÍDEOS COMPLETOS públicos de Wikimedia Commons (CC0 / Public domain / CC BY / CC BY-SA).
// Decodifica cada vídeo completo con ffmpeg a 4 fps (rejilla 32x24 de luminancia, idéntica a analyzeVideoFile)
// y compara el detector/rastreador ANTERIOR (sin filtro de nitidez de borde ni foreground-gated bg)
// frente al MEJORADO en aciertos continuos, falsos avisos en vídeo de sombras/luz real, pistas, fragmentaciones y latencia.
import {execFileSync} from 'node:child_process';
import {readFileSync, existsSync} from 'node:fs';
import {extractMotionBlobs, updateAdaptiveBackground} from '../src/intelligence/video.ts';
import {frameChangeScore, frameShakeScore, analyzePendulum} from '../src/lab/physics.ts';
import {Tracker} from '../src/perception/tracking.ts';
import {restoreRuntimePolicy, DEFAULT_RUNTIME_POLICY} from '../src/intelligence/runtime.ts';

const W = 32;
const H = 24;
const FPS = 4;

/** Reproducción fiel del algoritmo anterior (commit 122edc8) para comparación A/B directa sobre los mismos vídeos reales. */
function legacyExtractBlobs(prev, next, w, h) {
  const n = prev.length;
  const diffs = new Float32Array(n);
  const sorted = new Array(n);
  for (let i = 0; i < n; i++) { const d = next[i] - prev[i]; diffs[i] = d; sorted[i] = d; }
  sorted.sort((a, b) => a - b);
  const mid = Math.floor(n / 2);
  const median = n % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  const mask = new Uint8Array(n);
  const mag = new Float32Array(n);
  for (let i = 0; i < n; i++) { const m = Math.abs(diffs[i] - median); mag[i] = m; if (m >= 24) mask[i] = 1; }
  const visited = new Uint8Array(n);
  const blobs = [];
  const qx = new Int16Array(n), qy = new Int16Array(n);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const idx = y * w + x;
      if (!mask[idx] || visited[idx]) continue;
      let head = 0, tail = 0;
      qx[tail] = x; qy[tail] = y; tail++; visited[idx] = 1;
      let minX = x, maxX = x, minY = y, maxY = y, cells = 0, mass = 0, peak = 0;
      while (head < tail) {
        const cx = qx[head], cy = qy[head]; head++;
        const ci = cy * w + cx; cells++; mass += mag[ci];
        if (mag[ci] > peak) peak = mag[ci];
        if (cx < minX) minX = cx; if (cx > maxX) maxX = cx;
        if (cy < minY) minY = cy; if (cy > maxY) maxY = cy;
        for (const [dx, dy] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) {
          const nx = cx + dx, ny = cy + dy;
          if (nx < 0 || nx >= w || ny < 0 || ny >= h) continue;
          const ni = ny * w + nx;
          if (mask[ni] && !visited[ni]) { visited[ni] = 1; qx[tail] = nx; qy[tail] = ny; tail++; }
        }
      }
      if (cells < 3 || cells / n > 0.6 || peak < 32) continue;
      blobs.push({label: 'objeto', score: Math.min(0.95, 0.55 + (peak / 255) * 0.4),
        box: {x: minX / w, y: minY / h, w: Math.max(0.05, (maxX - minX + 1) / w), h: Math.max(0.05, (maxY - minY + 1) / h)}, mass});
    }
  }
  return blobs.sort((a, b) => b.mass - a.mass).slice(0, 6).map(({label, score, box}) => ({label, score, box}));
}

function legacyUpdateBg(bg, grid, alpha = 0.08) {
  const n = bg.length;
  const diffs = new Array(n);
  for (let i = 0; i < n; i++) diffs[i] = grid[i] - bg[i];
  diffs.sort((a, b) => a - b);
  const mid = Math.floor(n / 2);
  const med = n % 2 === 1 ? diffs[mid] : (diffs[mid - 1] + diffs[mid]) / 2;
  const next = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const r = Math.abs((grid[i] - bg[i]) - med);
    next[i] = r < 22 ? (bg[i] + med) * (1 - alpha) + grid[i] * alpha : bg[i] + med;
  }
  return next;
}

function decodeVideoGrids(videoPath) {
  const raw = execFileSync('ffmpeg', [
    '-v', 'error', '-i', videoPath,
    '-vf', `fps=${FPS},scale=${W}:${H}:flags=area,format=gray`,
    '-f', 'rawvideo', 'pipe:1',
  ], {maxBuffer: 50 * 1024 * 1024});
  const frameSize = W * H;
  const nFrames = Math.floor(raw.length / frameSize);
  const grids = [];
  for (let i = 0; i < nFrames; i++) {
    const g = new Float32Array(frameSize);
    const off = i * frameSize;
    for (let p = 0; p < frameSize; p++) g[p] = raw[off + p];
    grids.push(g);
  }
  return grids;
}

function runPipeline(grids, mode) {
  const tracker = new Tracker();
  const trackPts = new Map();
  let prev = null;
  let bg = null;
  let framesWithConfirmed = 0;
  let totalConfirmedBlobs = 0;
  let shakes = 0;
  let lightShifts = 0;
  const t0 = performance.now();

  for (let i = 0; i < grids.length; i++) {
    const grid = grids[i];
    const t = i / FPS;
    if (!bg) bg = new Float32Array(grid);
    if (prev) {
      let m1 = 0, m2 = 0;
      for (let p = 0; p < grid.length; p++) { m1 += prev[p]; m2 += grid[p]; }
      if (Math.abs((m2 - m1) / grid.length) >= 18) lightShifts++;
      frameChangeScore(prev, grid);
      const shake = frameShakeScore(prev, grid);
      if (shake >= 0.42) {
        shakes++;
        if (mode === 'antes') bg = new Float32Array(grid);
      } else {
        if (mode === 'despues' && frameShakeScore(bg, grid) >= 0.42) bg = new Float32Array(grid);
        const blobs = mode === 'antes'
          ? legacyExtractBlobs(bg, grid, W, H)
          : extractMotionBlobs(bg, grid, W, H);
        bg = mode === 'antes'
          ? legacyUpdateBg(bg, grid)
          : updateAdaptiveBackground(bg, grid, 0.08, blobs.map(b => b.box), W, H);
        const tracks = tracker.update(blobs, t);
        const confirmed = tracks.filter(tr => tr.observations >= 2);
        if (confirmed.length > 0) framesWithConfirmed++;
        totalConfirmedBlobs += confirmed.length;
        for (const tr of confirmed) {
          const pts = trackPts.get(tr.id) ?? [];
          pts.push({t, x: tr.box.x + tr.box.w / 2, y: tr.box.y + tr.box.h / 2});
          trackPts.set(tr.id, pts);
        }
      }
    }
    prev = grid;
  }

  const elapsedMs = performance.now() - t0;
  const validTracks = [...trackPts.values()].filter(pts => pts.length >= 3);
  const longestPts = validTracks.reduce((best, pts) => pts.length > best.length ? pts : best, []);
  const pend = longestPts.length >= 12 ? analyzePendulum(longestPts) : null;

  return {
    fotogramas: grids.length,
    frames_con_deteccion_confirmada: framesWithConfirmed,
    cobertura_temporal_pct: Number(((framesWithConfirmed / Math.max(1, grids.length - 1)) * 100).toFixed(1)),
    detecciones_confirmadas_total: totalConfirmedBlobs,
    pistas_validas: validTracks.length,
    pista_mas_larga_frames: longestPts.length,
    pendulo_detectado: pend?.valid ? {periodo_s: pend.periodSec ?? null, ciclos: pend.oscillations ?? null, incertidumbre_s: pend.periodUncertaintySec ?? null} : null,
    sacudidas: shakes,
    cambios_luz: lightShifts,
    ms_por_fotograma: Number((elapsedMs / Math.max(1, grids.length)).toFixed(3)),
  };
}

async function main() {
  await restoreRuntimePolicy({...DEFAULT_RUNTIME_POLICY});
  const manPath = 'local/commons/manifiesto_videos.json';
  if (!existsSync(manPath)) throw new Error('Falta local/commons/manifiesto_videos.json');
  const man = JSON.parse(readFileSync(manPath, 'utf8'));

  const resultados = [];
  for (const v of man.items) {
    const grids = decodeVideoGrids(v.archivo);
    const antes = runPipeline(grids, 'antes');
    const despues = runPipeline(grids, 'despues');
    resultados.push({
      tema: v.tema,
      titulo: v.titulo_commons,
      licencia: v.licencia,
      duracion_s: v.duracion_s,
      expectativa: v.tema === 'sombras_luz'
        ? 'Escena de sombras/nubes lentas sin objetos cercanos (menos falsos avisos es mejor)'
        : 'Escena con movimiento real continuo de objetos/mecanismos (alta continuidad y menos fragmentación es mejor)',
      antes_122edc8: antes,
      despues_mejorado: despues,
    });
  }

  console.log(JSON.stringify({
    experimento: 'evaluacion_videos_reales_completos_wikimedia',
    fps_analisis: FPS,
    coste_usd: 0,
    total_videos: resultados.length,
    resultados,
  }, null, 2));
}

void main();
