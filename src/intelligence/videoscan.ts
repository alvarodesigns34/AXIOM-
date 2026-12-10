// Escáner local de grabaciones: recorre el vídeo guardado en el dispositivo y produce
//  1) una cronología muestreada (luz, movimiento, objetos detectados y, con el motor de precisión, conceptos de escena del
//     vocabulario abierto T6 en cada instante),
//  2) un inventario de objetos con su primera y última aparición,
//  3) tramos (actividad, calma, oscuridad, cambio brusco de plano) y
//  4) hojas de contacto: mosaicos JPEG con la marca de tiempo impresa en cada viñeta, para que Mistral «vea» el vídeo.
// Todo ocurre en el dispositivo (0 USD). Nunca se ejecuta en Calle agregada (allí no existe vídeo). Las personas solo se
// cuentan de forma agregada y anónima (cuántas hay en cada instante) y se tapan en toda imagen que salga hacia Mistral:
// no hay reconocimiento, identificación ni seguimiento de personas.
import type {SessionRecord, VideoScan, VideoScanSample} from './types.ts';
import {hydrateSessionVideo} from './video.ts';
import {liveSessions, updateSessionRecord} from './store.ts';
import {cleanJpegSegments} from './jpeg.ts';
import {applyEnhancement, measureLuma, planEnhancement} from '../perception/lowlight.ts';

export interface ContactSheet {dataUrl: string; times: number[]}

export interface ScanOptions {
  /** Número máximo de muestras de la cronología (por defecto 1 por segundo, hasta 90). */
  maxSamples?: number;
  /** Detectar objetos en cada muestra (más lento; por defecto sí). */
  detectObjects?: boolean;
  onProgress?: (fraction: number, label: string) => void;
  /** Inyectable en pruebas: detector sobre un lienzo → etiquetas en español (y, opcionalmente, cuántas personas hay). */
  detector?: (canvas: HTMLCanvasElement) => Promise<{label: string; score: number}[] | {objects: {label: string; score: number; box?: import('../core/types.ts').Box}[]; people: number}>;
  /** Muestras extra del refinamiento adaptativo (por defecto el 25 % de las uniformes, hasta 30; 0 lo desactiva). */
  refineSamples?: number;
  /** Inyectable en pruebas: conceptos de escena del fotograma completo (vocabulario abierto). Null = sin vocabulario. */
  tagger?: ((canvas: HTMLCanvasElement) => Promise<string[]>) | null;
}

/** Máximo de fotogramas que pasan por SigLIP 2 en un análisis (el resto de muestras hereda la escena más cercana). */
const MAX_TAGGED = 48;

async function defaultTagger(): Promise<((canvas: HTMLCanvasElement) => Promise<string[]>) | null> {
  const exp = await import('../perception/experimental.ts');
  if (!exp.vocabActive()) return null;
  const {embedPrior} = await import('../perception/workers.ts');
  return async canvas => {
    const res = await embedPrior([await createImageBitmap(canvas)]);
    return exp.vocabFor(res.means?.[0], new Set(), 4).map(t => t.name);
  };
}

/** «12,4 s» o «1:05,2»: marca de tiempo legible y compacta para imprimir en viñetas. */
export function stampFor(sec: number) {
  const s = Math.max(0, sec);
  const m = Math.floor(s / 60);
  const rest = (s - m * 60).toFixed(1).replace('.', ',');
  return m ? `${m}:${rest.padStart(4, '0')}` : `${rest} s`;
}

/** Cronología → tramos homogéneos (actividad, calma, oscuro) y cortes de plano, ordenados en el tiempo. */
export function segmentTimeline(samples: VideoScanSample[]): VideoScan['segments'] {
  if (!samples.length) return [];
  const motions = samples.map(s => s.motion).sort((a, b) => a - b);
  // Umbral relativo al «fondo» de la grabación (percentil 30: robusto aunque haya mucha actividad), con un mínimo absoluto.
  const base = motions[Math.floor(motions.length * 0.3)] ?? 0;
  const active = Math.max(0.015, base * 2.5);
  const kindOf = (s: VideoScanSample): 'actividad' | 'calma' | 'oscuro' => s.luma < 0.12 ? 'oscuro' : s.motion >= active ? 'actividad' : 'calma';
  const out: VideoScan['segments'] = [];
  for (const s of samples) {
    const kind = s.cut ? 'corte' : kindOf(s);
    const last = out.at(-1);
    if (last && last.kind === kind && kind !== 'corte') last.endSec = s.t;
    else out.push({startSec: s.t, endSec: s.t, kind});
  }
  return out;
}

/**
 * Tiempo que representa cada muestra: la mitad del hueco con cada vecina. Con muestreo uniforme todas pesan lo mismo;
 * con refinamiento adaptativo las muestras densas de un tramo agitado no inflan la presencia de lo que se ve en él.
 */
export function sampleWeights(samples: VideoScanSample[], durationSec?: number): number[] {
  const n = samples.length;
  if (n <= 1) return samples.map(() => 1);
  const end = durationSec && durationSec >= samples[n - 1]!.t ? durationSec : null;
  return samples.map((s, i) => {
    // Bordes: hasta el inicio y el final del vídeo si se conoce su duración; si no, el reflejo del hueco vecino.
    const left = i > 0 ? (s.t - samples[i - 1]!.t) / 2 : end !== null ? s.t : (samples[1]!.t - s.t) / 2;
    const right = i < n - 1 ? (samples[i + 1]!.t - s.t) / 2 : end !== null ? end - s.t : (s.t - samples[n - 2]!.t) / 2;
    return Math.max(0, left) + Math.max(0, right);
  });
}

/** Inventario: para cada etiqueta, primera y última aparición, presencia (fracción del tiempo muestreado) y máximo simultáneo. */
export function buildInventory(samples: VideoScanSample[], durationSec?: number): VideoScan['inventory'] {
  const map = new Map<string, {label: string; firstSec: number; lastSec: number; frames: number; maxCount: number; time: number}>();
  const weights = sampleWeights(samples, durationSec);
  for (const [i, s] of samples.entries()) {
    const w = weights[i]!;
    const labels: [string, number][] = [...s.objects];
    for (const tag of s.scene ?? []) if (!labels.some(([l]) => l === tag)) labels.push([tag, 1]);
    for (const [label, count] of labels) {
      const cur = map.get(label);
      if (!cur) map.set(label, {label, firstSec: s.t, lastSec: s.t, frames: 1, maxCount: count, time: w});
      else { cur.lastSec = s.t; cur.frames++; cur.maxCount = Math.max(cur.maxCount, count); cur.time += w; }
    }
  }
  const total = weights.reduce((a, b) => a + b, 0) || 1;
  return [...map.values()]
    .map(({time, ...v}) => ({...v, presence: Number(Math.min(1, time / total).toFixed(2))}))
    .sort((a, b) => b.presence - a.presence || b.frames - a.frames || a.firstSec - b.firstSec);
}

/**
 * Instantes para las hojas de contacto: cobertura uniforme del vídeo, más los eventos y los picos de movimiento,
 * sin dos viñetas a menos de `minGap` segundos. Devuelve `count` instantes ordenados.
 */
export function pickContactTimes(durationSec: number, count: number, extra: number[] = [], minGap = 0.6): number[] {
  const d = Math.max(0.1, durationSec);
  const chosen: number[] = [];
  const tryAdd = (t: number) => {
    const c = Math.min(Math.max(0, t), Math.max(0, d - 0.05));
    if (chosen.length < count && !chosen.some(x => Math.abs(x - c) < Math.min(minGap, d / (count * 2)))) chosen.push(Number(c.toFixed(2)));
  };
  const priority = extra.slice(0, Math.floor(count / 3));
  for (const t of priority) tryAdd(t);
  const uniform = Math.max(1, count - chosen.length);
  for (let i = 0; i < uniform; i++) tryAdd(((i + 0.5) / uniform) * d);
  for (const t of extra.slice(priority.length)) tryAdd(t);
  for (let i = 0; chosen.length < count && i < count * 4; i++) tryAdd(((i + 0.25) / (count * 4)) * d);
  return chosen.sort((a, b) => a - b);
}

/**
 * Huecos entre muestras uniformes consecutivas que merecen una muestra más, por prioridad: corte de plano (3),
 * movimiento por encima de 2,5 veces el fondo de la grabación (1) y cambio en el conjunto de objetos detectados (1).
 * Solo huecos de al menos 0,4 s; devuelve como mucho `budget` pares.
 */
export function pickRefinements(samples: VideoScanSample[], budget: number): [VideoScanSample, VideoScanSample][] {
  if (budget <= 0 || samples.length < 2) return [];
  const motions = samples.map(s => s.motion).sort((a, b) => a - b);
  const active = Math.max(0.015, (motions[Math.floor(motions.length * 0.3)] ?? 0) * 2.5);
  const key = (s: VideoScanSample) => s.objects.map(([l]) => l).sort().join('|');
  const scored: {pair: [VideoScanSample, VideoScanSample]; score: number}[] = [];
  for (let i = 1; i < samples.length; i++) {
    const a = samples[i - 1]!, b = samples[i]!;
    if (b.t - a.t < 0.4) continue;
    const score = (b.cut ? 3 : 0) + (b.motion >= active ? 1 : 0) + (key(a) !== key(b) ? 1 : 0);
    if (score > 0) scored.push({pair: [a, b], score: score + b.motion});
  }
  return scored.sort((x, y) => y.score - x.score).slice(0, budget).map(x => x.pair);
}

async function openVideo(url: string) {
  const video = document.createElement('video');
  video.muted = true;
  video.playsInline = true;
  video.preload = 'auto';
  video.src = url;
  const ok = await new Promise<boolean>(resolve => {
    video.onloadeddata = () => resolve(true);
    video.onerror = () => resolve(false);
    setTimeout(() => resolve(video.readyState >= 2), 6000);
  });
  return ok && video.videoWidth ? video : null;
}

/**
 * Lleva el vídeo al instante pedido y espera a que ese fotograma esté pintado. Devuelve false si no llegó: en los WebM de
 * MediaRecorder (sin índice) un salto largo puede tardar varios segundos y, sin esta comprobación, se dibujaba en silencio
 * el fotograma anterior con la marca de tiempo nueva.
 */
async function seek(video: HTMLVideoElement, t: number): Promise<boolean> {
  const target = Number.isFinite(video.duration) ? Math.min(Math.max(0, t), Math.max(0, video.duration - 0.05)) : Math.max(0, t);
  const arrived = () => Math.abs(video.currentTime - target) < 0.25 && video.readyState >= 2 && !video.seeking;
  if (Math.abs(video.currentTime - target) < 0.01 && video.readyState >= 2 && !video.seeking) return true;
  for (let attempt = 0; attempt < 2; attempt++) {
    await new Promise<void>(resolve => {
      let finished = false;
      const done = () => { if (!finished) { finished = true; resolve(); } };
      video.addEventListener('seeked', done, {once: true});
      video.currentTime = target;
      setTimeout(done, attempt === 0 ? 4000 : 8000);
    });
    if (arrived()) {
      await paintedFrame(video);
      return true;
    }
  }
  return false;
}

/** Espera a que el navegador presente el fotograma buscado (requestVideoFrameCallback donde exista; si no, dos cuadros). */
function paintedFrame(video: HTMLVideoElement): Promise<void> {
  const v = video as HTMLVideoElement & {requestVideoFrameCallback?: (cb: () => void) => number};
  return new Promise(resolve => {
    const fallback = () => requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
    if (typeof v.requestVideoFrameCallback === 'function' && video.paused) {
      // Con el vídeo en pausa no siempre llega la llamada: se acota con el cuadro de animación.
      let done = false;
      v.requestVideoFrameCallback(() => { if (!done) { done = true; resolve(); } });
      setTimeout(() => { if (!done) { done = true; fallback(); } }, 120);
    } else fallback();
  });
}

async function defaultDetector(canvas: HTMLCanvasElement) {
  const [{detect}, {spanishLabel}] = await Promise.all([import('../perception/workers.ts'), import('../perception/labels.ts')]);
  const bitmap = await createImageBitmap(canvas);
  const [{detections, people}, {aggregatePeople}] = await Promise.all([detect(bitmap, 8000), import('../perception/people.ts')]);
  return {
    // Todas las detecciones (≥ 0,3): el recuento usa ≥ 0,4 y las relaciones ≥ 0,3 (medido: recupera más pares sin más falsos).
    objects: detections.map(d => ({label: spanishLabel(d.label), score: d.score, box: d.box})),
    people: aggregatePeople(people).count,
  };
}

/**
 * Tapa las personas de `target` antes de que salga del dispositivo. Detecta sobre el fotograma original a 1280 px con mosaicos (en una
 * viñeta pequeña se escapan las personas lejanas) y tapa con las cajas normalizadas. False si no se pudo comprobar.
 */
const probe = typeof document !== 'undefined' ? document.createElement('canvas') : null;
async function maskForRemote(target: HTMLCanvasElement, source?: HTMLVideoElement): Promise<boolean> {
  const {anonymizeCanvas, maskPeople} = await import('../perception/people.ts');
  if (!source || !probe || !source.videoWidth) return Boolean(await anonymizeCanvas(target));
  try {
    const scale = Math.min(1, 1280 / Math.max(source.videoWidth, source.videoHeight));
    probe.width = Math.round(source.videoWidth * scale); probe.height = Math.round(source.videoHeight * scale);
    probe.getContext('2d')!.drawImage(source, 0, 0, probe.width, probe.height);
    const {detectPeopleDense} = await import('../perception/workers.ts');
    maskPeople(target, await detectPeopleDense(await createImageBitmap(probe)));
    return true;
  } catch {
    return false;
  }
}

/**
 * Recorre el vídeo local de la sesión y devuelve la cronología muestreada, el inventario y los tramos.
 * Devuelve null si la sesión es agregada o el vídeo no está en este dispositivo.
 */
export async function scanSessionVideo(session: SessionRecord, options: ScanOptions = {}): Promise<VideoScan | null> {
  if (typeof document === 'undefined' || session.privacyMode === 'aggregate') return null;
  const {url} = await hydrateSessionVideo(session.id);
  if (!url) return null;
  return scanVideoUrl(url, session.durationSec, options);
}

/** Escanea un vídeo ya disponible como URL (de la sesión o, en pruebas, generado en el navegador). */
export async function scanVideoUrl(url: string, durationHint: number, options: ScanOptions = {}): Promise<VideoScan | null> {
  const video = await openVideo(url);
  if (!video) return null;
  const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : durationHint;
  const maxSamples = Math.max(4, Math.min(options.maxSamples ?? 90, 240));
  const n = Math.max(4, Math.min(maxSamples, Math.ceil(duration)));
  const step = duration / n;
  const small = document.createElement('canvas');
  small.width = 64; small.height = Math.max(16, Math.round(64 * video.videoHeight / video.videoWidth));
  const sctx = small.getContext('2d', {willReadFrequently: true})!;
  const det = document.createElement('canvas');
  const scale = Math.min(1, 480 / Math.max(video.videoWidth, video.videoHeight));
  det.width = Math.round(video.videoWidth * scale); det.height = Math.round(video.videoHeight * scale);
  const dctx = det.getContext('2d', {willReadFrequently: true})!;
  const detector = options.detector ?? defaultDetector;
  const samples: VideoScanSample[] = [];
  let detectorBroken = options.detectObjects === false;
  let tagger = options.tagger === undefined ? await defaultTagger().catch(() => null) : options.tagger;
  const tagEvery = Math.max(1, Math.ceil(n / MAX_TAGGED));
  const thumbs = new Map<number, Uint8ClampedArray>();
  // Mide un instante: luz, movimiento respecto a `ref`, objetos y (si toca) conceptos de escena. Null si el salto falla.
  const measure = async (t: number, ref: Uint8ClampedArray | null, tagIt: boolean): Promise<VideoScanSample | null> => {
    if (!(await seek(video, t))) return null; // muestra no verificable: se omite en vez de duplicar la anterior
    sctx.drawImage(video, 0, 0, small.width, small.height);
    const px = sctx.getImageData(0, 0, small.width, small.height).data;
    let luma = 0, diff = 0;
    for (let k = 0; k < px.length; k += 4) {
      const y = (0.2126 * px[k]! + 0.7152 * px[k + 1]! + 0.0722 * px[k + 2]!) / 255;
      luma += y;
      if (ref) diff += Math.abs(y - (0.2126 * ref[k]! + 0.7152 * ref[k + 1]! + 0.0722 * ref[k + 2]!) / 255);
    }
    const count = px.length / 4;
    const motion = ref ? diff / count : 0;
    thumbs.set(t, px.slice());
    const objects: [string, number][] = [];
    let peopleHere: number | undefined;
    let rel: string[] | undefined;
    if (!detectorBroken) {
      try {
        dctx.drawImage(video, 0, 0, det.width, det.height);
        const img = dctx.getImageData(0, 0, det.width, det.height);
        const plan = planEnhancement(measureLuma(img.data, det.width, det.height, 3));
        if (plan.active) { applyEnhancement(img.data, det.width, det.height, plan); dctx.putImageData(img, 0, 0); }
        const raw = await detector(det);
        const found = (Array.isArray(raw) ? raw : raw.objects).filter(f => f.score >= 0.4);
        if (!Array.isArray(raw)) {
          peopleHere = raw.people;
          const boxed = raw.objects.filter((o): o is {label: string; score: number; box: import('../core/types.ts').Box} => Boolean(o.box));
          if (boxed.length >= 2) {
            const {sceneRelations, describeRelation} = await import('../perception/relations.ts');
            const found = sceneRelations(boxed, 4).map(describeRelation);
            if (found.length) rel = found;
          }
        }
        const counts = new Map<string, number>();
        for (const f of found) counts.set(f.label, (counts.get(f.label) ?? 0) + 1);
        objects.push(...[...counts.entries()].sort((a, b) => b[1] - a[1]));
      } catch {
        detectorBroken = true; // sin detector (p. ej. sin WebGL/WASM): la cronología sigue con luz y movimiento.
      }
    }
    let scene: string[] | undefined;
    if (tagger && tagIt) {
      try {
        if (detectorBroken) dctx.drawImage(video, 0, 0, det.width, det.height);
        scene = await tagger(det);
      } catch {
        tagger = null; // sin SigLIP 2: la cronología sigue sin conceptos de escena
      }
    }
    return {t, luma: Number((luma / count).toFixed(3)), motion: Number(motion.toFixed(4)), objects, cut: motion > 0.22,
      ...(scene?.length ? {scene} : {}), ...(peopleHere !== undefined ? {people: peopleHere} : {}), ...(rel ? {rel} : {})};
  };
  const refineBudget = Math.max(0, Math.min(options.refineSamples ?? Math.round(n * 0.25), 30));
  const uniformShare = refineBudget ? 0.7 : 0.8;
  for (let i = 0; i < n; i++) {
    const t = Number(((i + 0.5) * step).toFixed(2));
    const sample = await measure(t, samples.length ? thumbs.get(samples.at(-1)!.t) ?? null : null, i % tagEvery === 0);
    if (sample) samples.push(sample);
    options.onProgress?.((i + 1) / n * uniformShare, `Analizando la grabación ${Math.round((i + 1) / n * 100)} %`);
  }
  // Refinamiento adaptativo: una muestra más en el punto medio de los huecos donde pasa algo (corte de plano, actividad
  // por encima del fondo o cambio en los objetos detectados). Los instantes se miden de verdad, no se interpolan.
  const gaps = pickRefinements(samples, refineBudget);
  let refinedCount = 0;
  for (const [k, [a, b]] of gaps.entries()) {
    const t = Number(((a.t + b.t) / 2).toFixed(2));
    const sample = await measure(t, thumbs.get(a.t) ?? null, false);
    if (sample) { samples.push({...sample, refined: true}); refinedCount++; }
    options.onProgress?.(uniformShare + (k + 1) / gaps.length * (0.8 - uniformShare), 'Afinando los tramos con actividad');
  }
  samples.sort((x, y) => x.t - y.t);
  video.removeAttribute('src');
  video.load();
  return {
    version: 1,
    createdAt: Date.now(),
    durationSec: Number(duration.toFixed(2)),
    stepSec: Number(step.toFixed(3)),
    detector: detectorBroken ? 'ninguno' : 'efficientdet-lite0-coco-personas-anonimas',
    ...(samples.some(x => x.scene) ? {tagger: 't6-vocab-siglip2'} : {}),
    ...(refinedCount ? {refinedCount} : {}),
    samples,
    inventory: buildInventory(samples, duration),
    segments: segmentTimeline(samples),
  };
}

/**
 * Hojas de contacto: `sheets` mosaicos de `cols`×`rows` viñetas con la marca de tiempo impresa.
 * Prioriza eventos y picos de movimiento; mejora la luz de las viñetas oscuras. JPEG sin EXIF (sale de un lienzo).
 */
export async function buildContactSheets(
  session: SessionRecord,
  options: {sheets?: number; cols?: number; rows?: number; width?: number; scan?: VideoScan | null; onProgress?: (f: number) => void;
    /** Instantes exactos de las viñetas (revisión por tramos); sustituye a la selección automática. */
    times?: number[]} = {},
): Promise<ContactSheet[]> {
  if (typeof document === 'undefined' || session.privacyMode === 'aggregate') return [];
  const {url} = await hydrateSessionVideo(session.id);
  if (!url) return [];
  const video = await openVideo(url);
  if (!video) return [];
  const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : session.durationSec;
  const sheets = Math.max(1, Math.min(options.sheets ?? 3, options.times ? 6 : 4));
  const cols = options.cols ?? 4, rows = options.rows ?? 3;
  const per = cols * rows;
  const width = Math.min(1024, options.width ?? 1024); // el servidor acepta JPEG de hasta 1024 px por lado
  // Vídeo vertical (iPhone): la hoja tampoco puede pasar de 1024 px de alto.
  const cellW = Math.floor(Math.min(width / cols, (1024 / rows) * video.videoWidth / video.videoHeight));
  const cellH = Math.min(Math.floor(1024 / rows), Math.round(cellW * video.videoHeight / video.videoWidth));
  const peaks = (options.scan?.samples ?? []).filter(s => s.cut || s.motion > 0).sort((a, b) => b.motion - a.motion).slice(0, per).map(s => s.t);
  const events = session.events.filter(e => e.atSec >= 0 && e.atSec <= duration).sort((a, b) => (a.severity === 'anomaly' ? -1 : 0) - (b.severity === 'anomaly' ? -1 : 0)).map(e => e.atSec);
  const times = options.times
    ? options.times.filter(t => t >= 0 && t <= duration).slice(0, per * sheets).sort((a, b) => a - b)
    : pickContactTimes(duration, Math.min(per * sheets, Math.max(per, Math.ceil(duration * 2))), [...events, ...peaks]);
  const out: ContactSheet[] = [];
  const failed = new Set<number>();
  const cell = document.createElement('canvas');
  cell.width = cellW; cell.height = cellH;
  const cctx = cell.getContext('2d', {willReadFrequently: true})!;
  for (let s = 0; s * per < times.length; s++) {
    const slice = times.slice(s * per, (s + 1) * per);
    const sheet = document.createElement('canvas');
    const usedRows = Math.ceil(slice.length / cols);
    sheet.width = cellW * cols; sheet.height = cellH * usedRows;
    const ctx = sheet.getContext('2d')!;
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, sheet.width, sheet.height);
    for (let i = 0; i < slice.length; i++) {
      const t = slice[i]!;
      if (!(await seek(video, t))) { failed.add(t); continue; }
      cctx.drawImage(video, 0, 0, cellW, cellH);
      const img = cctx.getImageData(0, 0, cellW, cellH);
      const plan = planEnhancement(measureLuma(img.data, cellW, cellH, 3));
      if (plan.active) { applyEnhancement(img.data, cellW, cellH, plan); cctx.putImageData(img, 0, 0); }
      // Personas tapadas antes de componer la hoja; una viñeta que no se pudo comprobar no se envía.
      if (!(await maskForRemote(cell, video))) { failed.add(t); continue; }
      const x = (i % cols) * cellW, y = Math.floor(i / cols) * cellH;
      ctx.drawImage(cell, x, y);
      // Marca de tiempo legible por el modelo: texto blanco sobre caja negra en la esquina superior izquierda.
      const label = stampFor(t);
      ctx.font = `600 ${Math.max(14, Math.round(cellW / 14))}px -apple-system, system-ui, sans-serif`;
      const tw = ctx.measureText(label).width;
      ctx.fillStyle = 'rgba(0,0,0,0.78)';
      ctx.fillRect(x + 4, y + 4, tw + 12, Math.max(20, Math.round(cellW / 10)));
      ctx.fillStyle = '#fff';
      ctx.textBaseline = 'top';
      ctx.fillText(label, x + 10, y + 7);
      ctx.strokeStyle = 'rgba(255,255,255,0.5)'; ctx.lineWidth = 1;
      ctx.strokeRect(x + 0.5, y + 0.5, cellW - 1, cellH - 1);
      options.onProgress?.((s * per + i + 1) / times.length);
    }
    out.push({dataUrl: cleanJpegSegments(sheet.toDataURL('image/jpeg', 0.72)), times: slice.filter(t => !failed.has(t))});
  }
  video.removeAttribute('src');
  video.load();
  return out;
}

/** Fotogramas sueltos para la herramienta «view_frames» del agente (hasta 4, lado ≤ 768 px, con la marca impresa). */
export async function framesAt(session: SessionRecord, seconds: number[], side = 768): Promise<{dataUrl: string; t: number}[]> {
  if (typeof document === 'undefined' || session.privacyMode === 'aggregate') return [];
  const {url} = await hydrateSessionVideo(session.id);
  if (!url) return [];
  const video = await openVideo(url);
  if (!video) return [];
  const scale = Math.min(1, side / Math.max(video.videoWidth, video.videoHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
  const ctx = canvas.getContext('2d', {willReadFrequently: true})!;
  const out: {dataUrl: string; t: number}[] = [];
  // En orden ascendente: avanzar es más barato que retroceder en un WebM sin índice.
  const wanted = [...new Set(seconds.slice(0, 4).map(raw => Number(raw.toFixed(2))))].sort((a, b) => a - b);
  for (const raw of wanted) {
    const t = Math.min(Math.max(0, raw), Math.max(0, (Number.isFinite(video.duration) ? video.duration : session.durationSec) - 0.05));
    if (!(await seek(video, t))) continue; // nunca se envía un fotograma con una marca de tiempo que no le corresponde
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
    const plan = planEnhancement(measureLuma(img.data, canvas.width, canvas.height, 3));
    if (plan.active) { applyEnhancement(img.data, canvas.width, canvas.height, plan); ctx.putImageData(img, 0, 0); }
    if (!(await maskForRemote(canvas, video))) continue;
    const label = stampFor(t);
    ctx.font = '600 20px -apple-system, system-ui, sans-serif';
    ctx.fillStyle = 'rgba(0,0,0,0.78)'; ctx.fillRect(6, 6, ctx.measureText(label).width + 16, 30);
    ctx.fillStyle = '#fff'; ctx.textBaseline = 'top'; ctx.fillText(label, 14, 11);
    out.push({dataUrl: cleanJpegSegments(canvas.toDataURL('image/jpeg', 0.8)), t: Number(t.toFixed(2))});
  }
  video.removeAttribute('src');
  video.load();
  return out;
}

/** Resumen compacto de la cronología para enviar a Mistral (≤ ~90 filas, sin imágenes). */
export function scanForModel(scan: VideoScan) {
  return {
    duracion_s: scan.durationSec,
    paso_s: scan.stepSec,
    ...(scan.refinedCount ? {muestras_refinadas: `${scan.refinedCount} instantes extra medidos entre muestras con corte, actividad o cambio de objetos`} : {}),
    detector: scan.detector,
    tramos: scan.segments.slice(0, 40).map(s => ({desde_s: s.startSec, hasta_s: s.endSec, tipo: s.kind})),
    inventario: scan.inventory.slice(0, 25).map(i => ({objeto: i.label, primera_s: i.firstSec, ultima_s: i.lastSec, presencia: i.presence, max_simultaneos: i.maxCount})),
    cronologia: scan.samples.map(s => ({t: s.t, luz: s.luma, mov: s.motion, ...(s.objects.length ? {obj: s.objects.map(([l, c]) => c > 1 ? `${l}×${c}` : l).join(', ')} : {}),
      ...(s.scene?.length ? {escena: s.scene.join(', ')} : {}), ...(s.people ? {personas: s.people} : {}), ...(s.rel?.length ? {rel: s.rel.join('; ')} : {}), ...(s.cut ? {corte: true} : {})})),
  };
}

/** Analiza la grabación en el dispositivo (si aún no lo está) y guarda la cronología en la sesión. */
export async function ensureVideoScan(session: SessionRecord, onProgress?: (f: number, label: string) => void): Promise<SessionRecord> {
  if (session.videoScan || session.privacyMode === 'aggregate' || !session.videoName) return session;
  const scan = await scanSessionVideo(session, {onProgress});
  if (!scan) return session;
  // Se parte de la versión más reciente de la sesión: el análisis puede durar y la sesión pudo cambiar mientras tanto.
  const latest = liveSessions.value.find(x => x.id === session.id) ?? session;
  if (latest.videoScan) return latest;
  const next = {...latest, videoScan: scan, updatedAt: Date.now()};
  await updateSessionRecord(next);
  return next;
}
