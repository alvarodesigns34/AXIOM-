// Análisis local de vídeos importados con persistencia en IndexedDB v4 (`media`), revinculación fiable,
// seguimiento multiobjeto con filtro anti-reflejos/sombras difusas y re-análisis de sesiones grabadas.
import type {Box} from '../core/types.ts';
import type {SessionEvent, SessionRecord, TrajectoryPoint, TrajectoryRecord, ZoneDef} from './types.ts';
import {analyzePendulum, analyzeRamp, countLineCrossings, frameChangeScore, frameShakeScore, pointInBox} from '../lab/physics.ts';
import {describeCameraMotion, estimateGlobalShift, isCameraMotion, isReliableShift, shiftGrid} from '../perception/egomotion.ts';
import {assessCaptureQuality, finalizeSessionRecord, defaultZones} from './observer.ts';
import {runtimePolicy} from './runtime.ts';
import {Tracker} from '../perception/tracking.ts';
import {deleteMedia, getMedia, putMedia} from '../memory/db.ts';
import {applyEnhancement, measureLuma, normalizeLumaGrid, planEnhancement} from '../perception/lowlight.ts';
import {num} from './es.ts';

/** Tope seguro para persistir un vídeo automáticamente en IndexedDB local (120 MB). */
/** Duración máxima que se analiza al importar un vídeo (s). */
export const MAX_IMPORT_SEC = 600;

export const MAX_PERSIST_VIDEO_BYTES = 120 * 1024 * 1024;

/** Caché en memoria de URLs y Blobs ya hidratados desde IndexedDB `media`. */
const videoUrls = new Map<string, string>();
const videoBlobs = new Map<string, {blob: Blob; name: string; type: string; size: number}>();

export function getSessionVideoUrl(sessionId: string): string | null {
  return videoUrls.get(sessionId) ?? null;
}

export function getSessionVideoFile(sessionId: string): File | null {
  const entry = videoBlobs.get(sessionId);
  if (!entry) return null;
  if (entry.blob instanceof File) return entry.blob;
  return new File([entry.blob], entry.name || 'video.mp4', {type: entry.type || entry.blob.type || 'video/mp4'});
}

/**
 * Adjunta y persiste localmente el vídeo de una sesión en IndexedDB (`media`) para sobrevivir recargas.
 * Devuelve `{url, persisted, reason}` indicando con honestidad si se guardó en IndexedDB o solo en RAM.
 */
export async function persistSessionVideo(
  sessionId: string,
  file: Blob & {name?: string},
  fileName?: string,
): Promise<{url: string; persisted: boolean; sizeBytes: number; reason?: string}> {
  const name = fileName ?? file.name ?? 'video.mp4';
  const type = file.type || 'video/mp4';
  const size = file.size;
  const prev = videoUrls.get(sessionId);
  if (prev) URL.revokeObjectURL(prev);
  const url = URL.createObjectURL(file);
  videoUrls.set(sessionId, url);
  videoBlobs.set(sessionId, {blob: file, name, type, size});

  if (typeof indexedDB === 'undefined') {
    return {url, persisted: false, sizeBytes: size, reason: 'Sin almacenamiento IndexedDB disponible.'};
  }
  if (size > MAX_PERSIST_VIDEO_BYTES) {
    return {
      url,
      persisted: false,
      sizeBytes: size,
      reason: `El vídeo pesa ${num((size / 1e6), 1)} MB (supera el límite automático de 120 MB); podrás volver a vincular el archivo original cuando vuelvas.`,
    };
  }
  try {
    await putMedia({id: sessionId, blob: file, name, type, size, savedAt: Date.now()});
    return {url, persisted: true, sizeBytes: size};
  } catch {
    return {
      url,
      persisted: false,
      sizeBytes: size,
      reason: 'Cuota de almacenamiento del navegador llena; las trayectorias y medidas sí están guardadas.',
    };
  }
}

/** Compatibilidad síncrona: adjunta en RAM y lanza persistencia en segundo plano. */
export function attachSessionVideo(sessionId: string, file: File): string {
  const prev = videoUrls.get(sessionId);
  if (prev) URL.revokeObjectURL(prev);
  const url = URL.createObjectURL(file);
  videoUrls.set(sessionId, url);
  videoBlobs.set(sessionId, {blob: file, name: file.name, type: file.type, size: file.size});
  void persistSessionVideo(sessionId, file, file.name);
  return url;
}

/**
 * Hidrata el reproductor y el archivo de vídeo desde IndexedDB `media` tras recargar la app o volver al día siguiente.
 */
export async function hydrateSessionVideo(sessionId: string): Promise<{url: string | null; sizeBytes: number | null; name: string | null}> {
  const cached = videoUrls.get(sessionId);
  const cachedBlob = videoBlobs.get(sessionId);
  if (cached && cachedBlob) return {url: cached, sizeBytes: cachedBlob.size, name: cachedBlob.name};
  if (typeof indexedDB === 'undefined') return {url: null, sizeBytes: null, name: null};
  const stored = await getMedia(sessionId).catch(() => undefined);
  if (!stored?.blob) return {url: null, sizeBytes: null, name: null};
  const url = URL.createObjectURL(stored.blob);
  videoUrls.set(sessionId, url);
  videoBlobs.set(sessionId, {blob: stored.blob, name: stored.name, type: stored.type, size: stored.size});
  return {url, sizeBytes: stored.size, name: stored.name};
}

/** Libera la copia local del vídeo en IndexedDB y RAM sin tocar la sesión, trayectorias ni hallazgos. */
export async function releaseSessionVideo(sessionId: string): Promise<void> {
  const prev = videoUrls.get(sessionId);
  if (prev) URL.revokeObjectURL(prev);
  videoUrls.delete(sessionId);
  videoBlobs.delete(sessionId);
  if (typeof indexedDB !== 'undefined') await deleteMedia(sessionId).catch(() => {});
}

export interface VideoAnalyzeOptions {
  sceneTag: string;
  zones?: ZoneDef[];
  method: 'observe' | 'ramp' | 'pendulum' | 'aggregate';
  startSec?: number;
  endSec?: number;
  fps?: number;
  onProgress?: (pct: number) => void;
}

/**
 * Actualiza un modelo de fondo adaptativo compensando cambios globales de iluminación (mediana):
 * - Las celdas estáticas del fondo se adaptan suavemente (`alpha`).
 * - Si se pasa `prev`, las celdas que además permanecen estáticas respecto al fotograma anterior se
 *   reabsorben progresivamente (elimina «fantasmas» cuando un objeto estaba presente al inicializar o tras sacudida).
 * - Las celdas activamente en movimiento solo reciben el desplazamiento global de luz.
 */
export function updateAdaptiveBackground(
  bg: Float32Array,
  grid: Float32Array,
  alpha = 0.08,
  foregroundBoxes?: Box[],
  w = 32,
  h = 24,
  prev?: Float32Array,
  /** Fotogramas seguidos sin cambio de cada celda (se actualiza aquí); sin él no se reabsorbe nada protegido. */
  stillCount?: Uint8Array,
): Float32Array {
  const n = Math.min(bg.length, grid.length);
  const diffs = new Array<number>(n);
  for (let i = 0; i < n; i++) diffs[i] = grid[i]! - bg[i]!;
  diffs.sort((a, b) => a - b);
  const mid = Math.floor(n / 2);
  const medianShift = n % 2 === 1 ? diffs[mid]! : (diffs[mid - 1]! + diffs[mid]!) / 2;

  // Máscara de celdas protegidas (pertenecientes a objetos reales detectados):
  // todo lo demás (fondo normal, reflejos/sombras filtrados) se adapta de forma continua sin crear anillos artificiales.
  const protectedCell = new Uint8Array(n);
  if (foregroundBoxes?.length) {
    for (const b of foregroundBoxes) {
      const x0 = Math.max(0, Math.floor(b.x * w) - 1);
      const x1 = Math.min(w - 1, Math.ceil((b.x + b.w) * w));
      const y0 = Math.max(0, Math.floor(b.y * h) - 1);
      const y1 = Math.min(h - 1, Math.ceil((b.y + b.h) * h));
      for (let y = y0; y <= y1; y++) {
        for (let x = x0; x <= x1; x++) protectedCell[y * w + x] = 1;
      }
    }
  }

  const next = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const shiftedBg = bg[i]! + medianShift;
    if (foregroundBoxes !== undefined) {
      // Una celda protegida que no cambia respecto del fotograma anterior (alineado) es un fantasma o un objeto que se
      // detuvo: se reabsorbe despacio (≈ 2 s a 6 fps) en vez de quedar protegida para siempre.
      // Se exige 1 s seguido sin cambio: el interior uniforme de un objeto que se mueve también «no cambia» entre dos
      // fotogramas y no debe confundirse con el fondo.
      let quieta = false;
      if (prev !== undefined && stillCount !== undefined) {
        stillCount[i] = Math.abs(grid[i]! - prev[i]!) < 6 ? Math.min(255, stillCount[i]! + 1) : 0;
        quieta = stillCount[i]! >= 6;
      }
      next[i] = protectedCell[i] ? (quieta ? shiftedBg * 0.9 + grid[i]! * 0.1 : shiftedBg) : shiftedBg * (1 - alpha) + grid[i]! * alpha;
    } else {
      // Modo compatible sin cajas previas: protege celdas de alto contraste residual
      const residual = Math.abs(grid[i]! - shiftedBg);
      next[i] = residual < 22 ? shiftedBg * (1 - alpha) + grid[i]! * alpha : shiftedBg;
    }
  }
  return next;
}

/**
 * Extrae múltiples regiones de movimiento conexas compensadas por luminancia mediana.
 * - Compensa cambios globales de luz (mediana de diferencias).
 * - Filtra sombras difusas y reflejos gaussianos midiendo nitidez de borde real (`borderContrast`)
 *   y salto de gradiente respecto al fondo, no solo amplitud de luminancia.
 */
export function extractMotionBlobs(
  prev: Float32Array,
  next: Float32Array,
  w: number,
  h: number,
  /** Diferencia mínima de primer plano (0..255). Se eleva cuando el fondo se ha realineado con la cámara. */
  minDiff = 24,
): {label: string; score: number; box: Box}[] {
  const n = prev.length;
  const diffs = new Float32Array(n);
  const sorted = new Array<number>(n);
  for (let i = 0; i < n; i++) {
    const d = next[i]! - prev[i]!;
    diffs[i] = d;
    sorted[i] = d;
  }
  sorted.sort((a, b) => a - b);
  const mid = Math.floor(n / 2);
  const median = n % 2 === 1 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;

  const mask = new Uint8Array(n);
  const mag = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const m = Math.abs(diffs[i]! - median);
    mag[i] = m;
    if (m >= minDiff) mask[i] = 1;
  }

  const visited = new Uint8Array(n);
  const blobs: {label: string; score: number; box: Box; mass: number}[] = [];
  const qx = new Int16Array(n);
  const qy = new Int16Array(n);
  const dirs = [[-1, 0], [1, 0], [0, -1], [0, 1]] as const;

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const idx = y * w + x;
      if (!mask[idx] || visited[idx]) continue;
      let head = 0, tail = 0;
      qx[tail] = x; qy[tail] = y; tail++;
      visited[idx] = 1;
      let minX = x, maxX = x, minY = y, maxY = y;
      let cells = 0, mass = 0, peak = 0;
      let borderSteps = 0, borderDiffJump = 0, borderSpatialGrad = 0;

      while (head < tail) {
        const cx = qx[head]!, cy = qy[head]!; head++;
        const ci = cy * w + cx;
        cells++;
        mass += mag[ci]!;
        if (mag[ci]! > peak) peak = mag[ci]!;
        if (cx < minX) minX = cx;
        if (cx > maxX) maxX = cx;
        if (cy < minY) minY = cy;
        if (cy > maxY) maxY = cy;
        for (const [dx, dy] of dirs) {
          const nx = cx + dx, ny = cy + dy;
          if (nx < 0 || nx >= w || ny < 0 || ny >= h) continue;
          const ni = ny * w + nx;
          if (mask[ni]) {
            if (!visited[ni]) {
              visited[ni] = 1;
              qx[tail] = nx; qy[tail] = ny; tail++;
            }
          } else {
            // Frontera entre el blob y el fondo inmediato: los objetos opacos tienen un escalón brusco,
            // mientras que las sombras/reflejos difusos cambian suavemente de celda a celda.
            borderSteps++;
            borderDiffJump += Math.abs((diffs[ci]! - median) - (diffs[ni]! - median));
            const gradNext = Math.abs(next[ci]! - next[ni]!);
            const gradPrev = Math.abs(prev[ci]! - prev[ni]!);
            borderSpatialGrad += Math.abs(gradNext - gradPrev);
          }
        }
      }

      const areaFrac = cells / n;
      if (cells < 3 || areaFrac > 0.6 || peak < 32) continue;
      const meanBorderJump = borderSteps > 0 ? borderDiffJump / borderSteps : peak;
      const meanSpatialDelta = borderSteps > 0 ? borderSpatialGrad / borderSteps : peak;
      const sharpnessRatio = meanBorderJump / Math.max(1, peak);
      // Descarta reflejos y sombras difusas: aunque el pico llegue a 40-55, su transición de borde es gradual
      if (meanBorderJump < 26 || (sharpnessRatio < 0.48 && meanSpatialDelta < 30)) continue;

      const bw = Math.max(0.05, (maxX - minX + 1) / w);
      const bh = Math.max(0.05, (maxY - minY + 1) / h);
      blobs.push({
        label: 'objeto',
        score: Math.min(0.95, 0.55 + (peak / 255) * 0.4),
        box: {x: minX / w, y: minY / h, w: bw, h: bh},
        mass,
      });
    }
  }

  return blobs
    .sort((a, b) => b.mass - a.mass)
    .slice(0, 6)
    .map(({label, score, box}) => ({label, score, box}));
}

function meanLuma(grid: Float32Array): number {
  let s = 0;
  for (let i = 0; i < grid.length; i++) s += grid[i]!;
  return s / Math.max(1, grid.length);
}

/** Analiza un archivo de vídeo localmente fotograma a fotograma (multiobjeto + anti-reflejos + persistencia IndexedDB). */
export async function analyzeImportedVideo(file: File, options: VideoAnalyzeOptions): Promise<SessionRecord> {
  const url = URL.createObjectURL(file);
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.src = url;

  await new Promise<void>((resolve, reject) => {
    video.onloadedmetadata = () => resolve();
    video.onerror = () => reject(new Error('No se pudo leer el vídeo en este navegador.'));
  });

  if (!Number.isFinite(video.duration)) {
    await new Promise<void>(resolve => {
      const done = () => resolve();
      video.addEventListener('seeked', done, {once: true});
      video.currentTime = 1e6;
      setTimeout(done, 500);
    });
    await new Promise<void>(resolve => {
      const done = () => resolve();
      video.addEventListener('seeked', done, {once: true});
      video.currentTime = 0;
      setTimeout(done, 400);
    });
  }

  const totalDur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 1;
  // Antes se analizaban solo los primeros 30 s y la sesión pasaba a durar 30 s sin avisar: el informe, las preguntas y la
  // revisión ignoraban el resto. Ahora se analiza el vídeo entero hasta 10 min (más allá, el recorte queda en trimRange).
  const startSec = Math.max(0, Math.min(totalDur - 0.2, options.startSec ?? 0));
  const endSec = Math.max(startSec + 0.2, Math.min(totalDur, options.endSec ?? Math.min(totalDur, startSec + MAX_IMPORT_SEC)));
  const fps = Math.min(12, Math.max(3, options.fps ?? 6));
  const step = 1 / fps;

  const W = 32, H = 24;
  const canvas = document.createElement('canvas');
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext('2d', {willReadFrequently: true})!;

  const thumbCanvas = document.createElement('canvas');
  thumbCanvas.width = 180;
  thumbCanvas.height = Math.max(96, Math.round(180 * ((video.videoHeight || 9) / (video.videoWidth || 16))));
  const thumbCtx = thumbCanvas.getContext('2d');

  const zones = options.zones?.length ? options.zones : defaultZones;
  const privacyMode: 'personal' | 'aggregate' = options.method === 'aggregate' ? 'aggregate' : 'personal';

  const tracker = new Tracker();
  const trackPoints = new Map<number, {points: TrajectoryPoint[]; inZones: Set<string>; label: string}>();
  const events: SessionEvent[] = [];
  let prevGrid: Float32Array | null = null;
  let bgGrid: Float32Array | null = null;
  // Desplazamiento acumulado de la cámara (fracciones): las trayectorias se guardan en coordenadas de escena.
  let camX = 0, camY = 0;
  const stillCount = new Uint8Array(W * H);
  let maxChange = 0;
  let lastChangeSec = -10;
  let shakeCount = 0;
  let lightShifts = 0;
  let referenceReliable = true;
  let thumbs = 0;
  // Normalización nocturna estable para todo el tramo (se fija con el primer fotograma y se recalcula tras un cambio de luz).
  let normRef: {black: number; gain: number} | null = null;
  let prevRawMean: number | null = null;
  let nightFrames = 0;

  const seekTo = (t: number) => new Promise<void>(resolve => {
    const done = () => resolve();
    video.addEventListener('seeked', done, {once: true});
    video.currentTime = t;
    setTimeout(done, 450);
  });

  const sampleThumb = () => {
    if (privacyMode === 'aggregate' || !thumbCtx || thumbs >= 10) return undefined;
    try {
      thumbCtx.drawImage(video, 0, 0, thumbCanvas.width, thumbCanvas.height);
      const dataUrl = thumbCanvas.toDataURL('image/jpeg', 0.72);
      if (dataUrl.length > 26_000) return undefined;
      thumbs++;
      return dataUrl;
    } catch {
      return undefined;
    }
  };

  const totalSteps = Math.max(2, Math.floor((endSec - startSec) / step));
  for (let i = 0; i <= totalSteps; i++) {
    const absT = Math.min(endSec, startSec + i * step);
    const relT = Number((absT - startSec).toFixed(2));
    await seekTo(absT);
    ctx.drawImage(video, 0, 0, W, H);
    const rgba = ctx.getImageData(0, 0, W, H).data;
    const raw = new Float32Array(W * H);
    for (let p = 0; p < raw.length; p++) {
      raw[p] = 0.299 * rgba[p * 4]! + 0.587 * rgba[p * 4 + 1]! + 0.114 * rgba[p * 4 + 2]!;
    }
    const rawMean = meanLuma(raw);
    const lightJump = prevRawMean !== null && Math.abs(rawMean - prevRawMean) >= 18;
    if (lightJump) normRef = null;
    const norm = normalizeLumaGrid(raw, normRef ?? undefined);
    normRef = {black: norm.black, gain: norm.gain};
    if (norm.gain > 1.02) nightFrames++;
    const grid = norm.grid;
    if (!bgGrid) bgGrid = new Float32Array(grid);
    if (prevGrid) {
      if (lightJump) lightShifts++;
      const change = frameChangeScore(prevGrid, grid);
      const ego = estimateGlobalShift({w: W, h: H, data: prevGrid}, {w: W, h: H, data: grid});
      const camMoving = isCameraMotion(ego, W, H);
      // Alinear el fondo con cualquier desplazamiento fiable, también los de menos de media celda (al frenar un paneo).
      const aligned = isReliableShift(ego) && (ego.dx !== 0 || ego.dy !== 0);
      if (aligned && !camMoving) {
        camX += ego.dx;
        camY += ego.dy;
        bgGrid = shiftGrid(bgGrid, grid, W, H, ego.dx * W, ego.dy * H);
      }
      const pol = runtimePolicy.value;
      if (camMoving) {
        shakeCount++;
        camX += ego.dx;
        camY += ego.dy;
        if (Math.hypot(camX, camY) >= 0.05) referenceReliable = false;
        // El fondo se desplaza con la cámara: la sustracción de fondo sigue funcionando mientras se panea.
        bgGrid = shiftGrid(bgGrid, grid, W, H, ego.dx * W, ego.dy * H);
        if (relT - lastChangeSec >= 2.5) {
          lastChangeSec = relT;
          const moved = Math.hypot(ego.dx, ego.dy);
          events.push({
            id: `ev:vshk-${i}`,
            atSec: relT,
            kind: 'camera_moved',
            title: `Cámara en movimiento: ${describeCameraMotion(ego)}`,
            detail: `El encuadre se desplazó un ${Math.round(moved * 100)} % de la imagen en el segundo ${num(relT, 2)} s. Movimiento de cámara descontado de las trayectorias.`,
            severity: 'notable',
            metricValue: Number(moved.toFixed(3)),
            metricUnit: 'desplazamiento',
          });
        }
      } else if (change >= pol.sceneChangeThreshold) {
        maxChange = Math.max(maxChange, change);
        if (relT - lastChangeSec >= 2.2) {
          lastChangeSec = relT;
          events.push({
            id: `ev:vchg-${i}`,
            atSec: relT,
            kind: 'scene_change',
            title: 'Cambio relevante en vídeo',
            detail: `Variación visual compensada por luz del ${Math.round(change * 100)} % sin desplazamiento de la cámara.`,
            severity: change >= 0.38 ? 'anomaly' : 'notable',
            metricValue: Number(change.toFixed(3)),
            metricUnit: 'cambio',
            thumb: sampleThumb(),
          });
        }
      }

      {
        // Un corte o un cambio que la traslación no explica (zoom, giro, otra escena) reancla el fondo.
        if (!camMoving && frameShakeScore(bgGrid, grid) >= pol.cameraShakeThreshold) {
          bgGrid = new Float32Array(grid);
        }
        // Con el fondo realineado queda un error residual en los bordes de la textura: el umbral lo tiene en cuenta.
        const blobs = extractMotionBlobs(bgGrid, grid, W, H, camMoving || aligned ? Math.max(24, 3 * ego.residual) : 24);
        const prevAligned = camMoving || aligned ? shiftGrid(prevGrid, grid, W, H, ego.dx * W, ego.dy * H) : prevGrid;
        bgGrid = updateAdaptiveBackground(bgGrid, grid, 0.08, blobs.map(b => b.box), W, H, prevAligned, stillCount);
        const activeTracks = tracker.update(blobs, relT);
        for (const tr of activeTracks) {
          const cx = Number((tr.box.x + tr.box.w / 2).toFixed(4));
          const cy = Number((tr.box.y + tr.box.h / 2).toFixed(4));
          const sceneX = Number((cx - camX).toFixed(4));
          const sceneY = Number((cy - camY).toFixed(4));
          let entry = trackPoints.get(tr.id);
          if (!entry) {
            entry = {
              points: [],
              inZones: new Set(),
              label: options.method === 'pendulum' ? 'péndulo' : `objeto ${tr.id}`,
            };
            trackPoints.set(tr.id, entry);
          }
          entry.points.push({t: relT, x: sceneX, y: sceneY});

          // Las zonas están fijas en la imagen: con la cámara en movimiento no se cuentan entradas ni cruces.
          for (const z of camMoving ? [] : zones) {
            const inside = pointInBox(cx, cy, z.box);
            if (inside && !entry.inZones.has(z.id)) {
              entry.inZones.add(z.id);
              events.push({
                id: `ev:vz-${z.id}-${tr.id}-${i}`,
                atSec: relT,
                kind: z.kind === 'line' ? 'line_cross' : 'zone_enter',
                title: privacyMode === 'aggregate' ? `Cruce en ${z.name}` : `${entry.label} en ${z.name}`,
                detail: `Detectado en ${z.name} a los ${num(relT, 2)} s del tramo.`,
                severity: 'notable',
                zoneId: z.id,
                trackId: privacyMode === 'aggregate' ? undefined : tr.id,
                thumb: sampleThumb(),
              });
            } else if (!inside && entry.inZones.has(z.id)) {
              entry.inZones.delete(z.id);
            }
          }
        }
      }
    }
    prevGrid = grid;
    prevRawMean = rawMean;
    options.onProgress?.((i + 1) / (totalSteps + 1));
  }

  const trajectories: TrajectoryRecord[] = [];
  for (const [trackId, entry] of trackPoints) {
    if (entry.points.length < 3) continue;
    const ramp = entry.points.length >= 6 ? analyzeRamp(entry.points) : undefined;
    const pend = entry.points.length >= 12 ? analyzePendulum(entry.points) : undefined;
    trajectories.push({
      id: `tr:video-${trackId}`,
      trackId,
      label: entry.label,
      conceptId: null,
      startSec: entry.points[0]!.t,
      endSec: entry.points.at(-1)!.t,
      dwellSec: Number((entry.points.at(-1)!.t - entry.points[0]!.t).toFixed(2)),
      points: entry.points,
      ramp: ramp?.valid ? ramp : undefined,
      pendulum: pend?.valid ? pend : undefined,
    });
  }

  // Ordenar por duración/muestras para que la pista principal sea la más representativa
  trajectories.sort((a, b) => b.points.length - a.points.length);
  const main = trajectories[0];
  if (main) {
    if (options.method === 'pendulum' && main.pendulum?.valid) {
      events.push({
        id: 'ev:vpend',
        atSec: main.endSec,
        kind: 'measurement',
        title: `Período medido: ${num(main.pendulum.periodZeroCross, 3)} s`,
        detail: `${main.pendulum.cycles} ciclos (${main.pendulum.methodAgreement})${main.pendulum.equivalentLengthM ? ` · L ≈ ${num((main.pendulum.equivalentLengthM * 100), 0)} cm` : ''}.`,
        severity: 'notable',
        metricValue: main.pendulum.periodZeroCross,
        metricUnit: 's',
      });
    } else if (options.method === 'ramp' && main.ramp?.valid) {
      events.push({
        id: 'ev:vramp',
        atSec: main.endSec,
        kind: 'measurement',
        title: `Velocidad en imagen: ${num(main.ramp.speedOls, 2)} u/s`,
        detail: `OLS ${num(main.ramp.speedOls, 2)} vs Theil-Sen ${num(main.ramp.speedRobust, 2)} (${main.ramp.methodAgreement}, unidades de imagen sin calibración métrica).`,
        severity: main.ramp.driftedBeforeEnd ? 'notable' : 'info',
        metricValue: main.ramp.speedOls,
        metricUnit: 'u/s',
      });
    }
    for (const z of zones) {
      const hits = countLineCrossings(trajectories, z);
      if (hits.length) {
        events.push({
          id: `ev:vcross-${z.id}`,
          atSec: hits[0]!.atSec,
          kind: 'line_cross',
          title: `${hits.length} cruce(s) en ${z.name}`,
          detail: `Cruces geométricos verificados en el tramo [${num(startSec, 1)}–${num(endSec, 1)} s].`,
          severity: 'info',
          zoneId: z.id,
          metricValue: hits.length,
          metricUnit: 'cruces',
        });
      }
    }
  }

  const now = Date.now();
  const durMs = Math.round((endSec - startSec) * 1000);
  const quality = assessCaptureQuality({fps, shakeEvents: shakeCount, lightShifts, referenceReliable, lowLightFraction: nightFrames / (totalSteps + 1)});
  const baseRecord = finalizeSessionRecord({
    startedAt: now - durMs,
    endedAt: now,
    sceneTag: options.sceneTag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-') || 'video',
    privacyMode,
    zones,
    trajectories,
    events,
    maxChangeScore: maxChange,
    mode: 'video',
    title: `Vídeo · ${file.name.replace(/\.[^.]+$/, '').slice(0, 28)} (${options.method})`,
    videoName: file.name,
    videoMeta: {
      sizeBytes: file.size,
      mimeType: file.type || 'video/mp4',
      totalDurationSec: Number(totalDur.toFixed(2)),
      persistedLocally: false,
    },
    captureQuality: quality,
    trimRange: [Number(startSec.toFixed(2)), Number(endSec.toFixed(2))],
  });

  URL.revokeObjectURL(url);
  const stored = await persistSessionVideo(baseRecord.id, file, file.name);
  return {
    ...baseRecord,
    videoMeta: {
      sizeBytes: file.size,
      mimeType: file.type || 'video/mp4',
      totalDurationSec: Number(totalDur.toFixed(2)),
      persistedLocally: stored.persisted,
    },
  };
}

/**
 * Re-aplica nuevas zonas y análisis físico (rampa/péndulo/cruces) sobre una sesión ya grabada
 * sin necesitar cámara ni volver a importar el vídeo original.
 */
export function reanalyzeSessionTrajectories(
  session: SessionRecord,
  nextZones: ZoneDef[],
): SessionRecord {
  const zones = nextZones.length ? nextZones : session.zones;
  const reTrajs: TrajectoryRecord[] = session.trajectories.map(tr => {
    const ramp = tr.points.length >= 6 ? analyzeRamp(tr.points) : tr.ramp;
    const pend = tr.points.length >= 12 ? analyzePendulum(tr.points) : tr.pendulum;
    return {
      ...tr,
      ramp: ramp?.valid ? ramp : tr.ramp,
      pendulum: pend?.valid ? pend : tr.pendulum,
    };
  });

  const keepEvents = session.events.filter(e => !e.id.startsWith('ev:re-'));
  const addedEvents: SessionEvent[] = [];
  for (const z of zones) {
    const hits = countLineCrossings(reTrajs, z);
    if (hits.length) {
      const isLine = z.kind === 'line';
      addedEvents.push({
        id: `ev:re-${isLine ? 'cross' : 'zone'}-${z.id}`,
        atSec: Math.min(session.durationSec, Math.max(0, hits[0]!.atSec)),
        kind: isLine ? 'line_cross' : 'zone_enter',
        title: isLine
          ? `${hits.length} cruce(s) en ${z.name} (re-análisis)`
          : `${hits.length} entrada(s) en ${z.name} (re-análisis)`,
        detail: `Recalculado con las zonas actuales sobre la grabación guardada.`,
        severity: 'notable',
        zoneId: z.id,
        metricValue: hits.length,
        metricUnit: isLine ? 'cruces' : 'entradas',
      });
    }
  }
  const merged = [...keepEvents, ...addedEvents].sort((a, b) => a.atSec - b.atSec);
  return {
    ...session,
    zones,
    trajectories: reTrajs,
    events: merged,
    summary: {
      ...session.summary,
      eventCount: merged.length,
      anomalyCount: merged.filter(e => e.severity === 'anomaly').length,
    },
    updatedAt: Date.now(),
  };
}

/**
 * Extrae fotogramas JPEG nítidos del vídeo local de una sesión en los instantes indicados (máx. 2, lado ≤ 640 px),
 * realzados si la escena tiene poca luz. Solo para sesiones personales: el llamante nunca lo usa en Calle agregada.
 * Los JPEG salen de un lienzo, así que no llevan EXIF ni ubicación.
 */
export async function extractVideoKeyframes(sessionId: string, times: number[], side = 640): Promise<string[]> {
  if (typeof document === 'undefined' || !times.length) return [];
  const {url} = await hydrateSessionVideo(sessionId);
  if (!url) return [];
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.src = url;
  const ok = await new Promise<boolean>(resolve => {
    video.onloadeddata = () => resolve(true);
    video.onerror = () => resolve(false);
    setTimeout(() => resolve(video.readyState >= 2), 5000);
  });
  if (!ok || !video.videoWidth) return [];
  const scale = Math.min(1, side / Math.max(video.videoWidth, video.videoHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.max(32, Math.round(video.videoWidth * scale));
  canvas.height = Math.max(32, Math.round(video.videoHeight * scale));
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  if (!ctx) return [];
  const out: string[] = [];
  for (const t of times.slice(0, 2)) {
    const target = Number.isFinite(video.duration) ? Math.min(Math.max(0, t), Math.max(0, video.duration - 0.05)) : Math.max(0, t);
    await new Promise<void>(resolve => {
      const done = () => resolve();
      video.addEventListener('seeked', done, {once: true});
      video.currentTime = target;
      setTimeout(done, 1500);
    });
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const plan = planEnhancement(measureLuma(img.data, canvas.width, canvas.height, 3));
    if (plan.active) { applyEnhancement(img.data, canvas.width, canvas.height, plan); ctx.putImageData(img, 0, 0); }
    out.push(canvas.toDataURL('image/jpeg', 0.82));
  }
  video.removeAttribute('src');
  video.load();
  return out;
}

/** Instantes más informativos de una sesión para mostrárselos a la IA: anomalías, después hitos notables. */
export function pickKeyframeTimes(session: SessionRecord, max = 2): number[] {
  const rank = (s: string) => s === 'anomaly' ? 0 : s === 'notable' ? 1 : 2;
  const picked = [...session.events]
    .filter(e => e.atSec >= 0 && e.atSec <= session.durationSec)
    .sort((a, b) => rank(a.severity) - rank(b.severity) || a.atSec - b.atSec)
    .reduce<number[]>((acc, e) => (acc.some(t => Math.abs(t - e.atSec) < 1) ? acc : [...acc, e.atSec]), [])
    .slice(0, max);
  if (picked.length < max) {
    for (const f of [0.35, 0.7]) {
      const t = Number((session.durationSec * f).toFixed(2));
      if (picked.length < max && !picked.some(x => Math.abs(x - t) < 1)) picked.push(t);
    }
  }
  return picked.sort((a, b) => a - b);
}
