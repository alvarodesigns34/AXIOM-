// Análisis local de vídeos importados con el mismo motor de movimiento, zonas, cambios y física multimétodo.
// Permite elegir un tramo [startSec, endSec], re-analizar con otro método (observar, rampa, péndulo, agregado)
// y revisar fotograma a fotograma en el espacio de trabajo del iPad sin subir el vídeo a ningún servidor.
import type {SessionEvent, SessionRecord, TrajectoryPoint, TrajectoryRecord, ZoneDef} from './types.ts';
import {analyzePendulum, analyzeRamp, countLineCrossings, frameChangeScore, frameShakeScore, pointInBox} from '../lab/physics.ts';
import {finalizeSessionRecord, defaultZones} from './observer.ts';
import {runtimePolicy} from './runtime.ts';

/** Registro efímero en memoria de URLs locales de vídeo para revisión fotograma a fotograma en esta sesión. */
const videoUrls = new Map<string, string>();
const videoFiles = new Map<string, File>();

export function getSessionVideoUrl(sessionId: string): string | null {
  return videoUrls.get(sessionId) ?? null;
}

export function getSessionVideoFile(sessionId: string): File | null {
  return videoFiles.get(sessionId) ?? null;
}

export function attachSessionVideo(sessionId: string, file: File): string {
  const prev = videoUrls.get(sessionId);
  if (prev) URL.revokeObjectURL(prev);
  const url = URL.createObjectURL(file);
  videoUrls.set(sessionId, url);
  videoFiles.set(sessionId, file);
  return url;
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

/** Extrae centroide del movimiento entre dos rejillas 32×24 compensadas por luminancia mediana. */
function motionCentroid(prev: Float32Array, next: Float32Array, w: number, h: number): {x: number; y: number; mass: number} | null {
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
  let sx = 0, sy = 0, mass = 0;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const mag = Math.abs(diffs[y * w + x]! - median);
      if (mag >= 22) {
        sx += ((x + 0.5) / w) * mag;
        sy += ((y + 0.5) / h) * mag;
        mass += mag;
      }
    }
  }
  if (mass < 140) return null;
  return {x: sx / mass, y: sy / mass, mass};
}

/** Analiza un archivo de vídeo localmente fotograma a fotograma y produce una SessionRecord completa. */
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

  const totalDur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 1;
  const startSec = Math.max(0, Math.min(totalDur - 0.2, options.startSec ?? 0));
  const endSec = Math.max(startSec + 0.2, Math.min(totalDur, options.endSec ?? Math.min(totalDur, startSec + 30)));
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

  const points: TrajectoryPoint[] = [];
  const events: SessionEvent[] = [];
  let prevGrid: Float32Array | null = null;
  let maxChange = 0;
  let lastChangeSec = -10;
  let thumbs = 0;
  const inZones = new Set<string>();

  const seekTo = (t: number) => new Promise<void>(resolve => {
    const done = () => resolve();
    video.addEventListener('seeked', done, {once: true});
    video.currentTime = t;
    setTimeout(done, 450);
  });

  const sampleThumb = () => {
    if (privacyMode === 'aggregate' || !thumbCtx || thumbs >= 8) return undefined;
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
    const grid = new Float32Array(W * H);
    for (let p = 0; p < grid.length; p++) {
      grid[p] = 0.299 * rgba[p * 4]! + 0.587 * rgba[p * 4 + 1]! + 0.114 * rgba[p * 4 + 2]!;
    }
    if (prevGrid) {
      const change = frameChangeScore(prevGrid, grid);
      const shake = frameShakeScore(prevGrid, grid);
      const pol = runtimePolicy.value;
      if (change >= pol.sceneChangeThreshold) {
        if (shake >= pol.cameraShakeThreshold) {
          if (relT - lastChangeSec >= 3) {
            lastChangeSec = relT;
            events.push({
              id: `ev:vshk-${i}`,
              atSec: relT,
              kind: 'camera_moved',
              title: 'Sacudida de cámara en vídeo',
              detail: `Movimiento global del ${Math.round(shake * 100)} % en el segundo ${relT.toFixed(2)} s.`,
              severity: 'notable',
              metricValue: Number(shake.toFixed(2)),
              metricUnit: 'sacudida',
            });
          }
        } else {
          maxChange = Math.max(maxChange, change);
          if (relT - lastChangeSec >= 2.5) {
            lastChangeSec = relT;
            events.push({
              id: `ev:vchg-${i}`,
              atSec: relT,
              kind: 'scene_change',
              title: 'Cambio relevante en vídeo',
              detail: `Variación visual compensada por luz del ${Math.round(change * 100)} %.`,
              severity: change >= 0.38 ? 'anomaly' : 'notable',
              metricValue: Number(change.toFixed(3)),
              metricUnit: 'cambio',
              thumb: sampleThumb(),
            });
          }
        }
      }
      const c = motionCentroid(prevGrid, grid, W, H);
      if (c && shake < pol.cameraShakeThreshold) {
        points.push({t: relT, x: Number(c.x.toFixed(4)), y: Number(c.y.toFixed(4))});
        for (const z of zones) {
          const inside = pointInBox(c.x, c.y, z.box);
          if (inside && !inZones.has(z.id)) {
            inZones.add(z.id);
            events.push({
              id: `ev:vz-${z.id}-${i}`,
              atSec: relT,
              kind: z.kind === 'line' ? 'line_cross' : 'zone_enter',
              title: `Movimiento en ${z.name}`,
              detail: `Detectado en ${z.name} a los ${relT.toFixed(2)} s del tramo.`,
              severity: 'notable',
              zoneId: z.id,
              thumb: sampleThumb(),
            });
          } else if (!inside && inZones.has(z.id)) {
            inZones.delete(z.id);
          }
        }
      }
    }
    prevGrid = grid;
    options.onProgress?.(Math.round(((i + 1) / (totalSteps + 1)) * 100));
  }

  const trajectories: TrajectoryRecord[] = [];
  if (points.length >= 3) {
    const ramp = points.length >= 6 ? analyzeRamp(points) : undefined;
    const pend = points.length >= 12 ? analyzePendulum(points) : undefined;
    trajectories.push({
      id: 'tr:video-main',
      trackId: 1,
      label: options.method === 'pendulum' ? 'péndulo' : 'movimiento',
      conceptId: null,
      startSec: points[0]!.t,
      endSec: points.at(-1)!.t,
      dwellSec: Number((points.at(-1)!.t - points[0]!.t).toFixed(2)),
      points,
      ramp: ramp?.valid ? ramp : undefined,
      pendulum: pend?.valid ? pend : undefined,
    });
    if (options.method === 'pendulum' && pend?.valid) {
      events.push({
        id: 'ev:vpend',
        atSec: points.at(-1)!.t,
        kind: 'measurement',
        title: `Período medido: ${pend.periodZeroCross.toFixed(3)} s`,
        detail: `${pend.cycles} ciclos (${pend.methodAgreement})${pend.equivalentLengthM ? ` · L ≈ ${(pend.equivalentLengthM * 100).toFixed(0)} cm` : ''}.`,
        severity: 'notable',
        metricValue: pend.periodZeroCross,
        metricUnit: 's',
      });
    } else if (options.method === 'ramp' && ramp?.valid) {
      events.push({
        id: 'ev:vramp',
        atSec: points.at(-1)!.t,
        kind: 'measurement',
        title: `Velocidad en imagen: ${ramp.speedOls.toFixed(2)} u/s`,
        detail: `OLS ${ramp.speedOls.toFixed(2)} vs Theil-Sen ${ramp.speedRobust.toFixed(2)} (${ramp.methodAgreement}, unidades de imagen sin calibración métrica).`,
        severity: ramp.driftedBeforeEnd ? 'notable' : 'info',
        metricValue: ramp.speedOls,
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
          detail: `Cruces geométricos verificados en el tramo [${startSec.toFixed(1)}–${endSec.toFixed(1)} s].`,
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
  const record = finalizeSessionRecord({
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
    trimRange: [Number(startSec.toFixed(2)), Number(endSec.toFixed(2))],
  });

  // Conserva la URL local en memoria para permitir revisión fotograma a fotograma en el iPad
  videoUrls.set(record.id, url);
  videoFiles.set(record.id, file);
  return record;
}
