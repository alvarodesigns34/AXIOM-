// Bucle de percepción en vivo con planificador adaptativo.
// - Detección: el intervalo se adapta a la latencia medida y se relaja cuando la escena está quieta.
// - Reconocimiento: solo del foco (el objeto tocado o lo que hay en el visor central), con caché temporal.
// - Se pausa al ocultar la app y nunca acumula trabajo: si el dispositivo va lento, simplemente hace menos.
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {record, timing} from '../core/diagnostics.ts';
import {draw, bitmap} from '../camera/camera.ts';
import {detect, embed} from './workers.ts';
import {Tracker, iou, type Track} from './tracking.ts';
import {spanishLabel} from './labels.ts';
import {recognize, modelVersion, liveConcepts} from '../memory/knowledge.ts';

export interface Recognition {
  conceptId: string | null; name: string | null; bestName: string | null; score: number; margin: number; threshold: number;
  reason: string; stable: boolean; at: number; second: string | null; best: string | null;
}
/** Lo que se observó para esa interpretación: permite aprender de la respuesta del usuario sin volver a capturar. */
export interface Observed {vector: Float32Array; crop: HTMLCanvasElement; at: number}
export let lastObserved: Observed | null = null;
export interface FocusState {box: Box; trackId: number | null; label: string | null; recognition: Recognition | null}

export const tracks = signal<(Track & {name: string})[]>([]);
export const focus = signal<FocusState | null>(null);
export const perf = signal({detectMs: 0, embedMs: 0, interval: 0, mode: 'parado' as 'activo' | 'reposo' | 'ahorro' | 'parado', error: ''});
export const saver = signal(false);
/** El laboratorio necesita más frecuencia de muestreo mientras registra. */
export const boost = signal(false);
/** Último fotograma analizado (para comprobar que las marcas del laboratorio no se han movido). */
export let latestFrame: HTMLCanvasElement | null = null;
export const reticle: Box = {x: 0.25, y: 0.2, w: 0.5, h: 0.6};
/** La interfaz fija el visor en coordenadas normalizadas del fotograma (depende del encuadre de la pantalla). */
export function setReticle(box: Box) { Object.assign(reticle, box); }
type Source = HTMLVideoElement | HTMLCanvasElement;

const tracker = new Tracker();
let running = false;
let token = 0;
let selectedTrack: number | null = null;
let selectedBox: Box | null = null;
let lastEmbed = 0;
let detectAvg = 150, embedAvg = 250;
let history: {key: string; conceptId: string | null}[] = [];
let quietSince = 0;

export function select(trackId: number | null, box: Box | null = null) {
  selectedTrack = trackId; selectedBox = box; history = []; lastEmbed = 0;
}

/** Recalcula el foco cuando cambia la memoria (enseñar, borrar...). */
modelVersion.subscribe(() => { history = []; lastEmbed = 0; });

export function start(video: HTMLVideoElement) {
  if (running) return;
  running = true;
  const my = ++token;
  tracker.reset();
  let nextDetect = 0;
  let busy = false;
  const step = async () => {
    if (my !== token) return;
    const now = performance.now();
    if (document.hidden) { perf.value = {...perf.value, mode: 'parado'}; return schedule(400); }
    if (!busy && video.readyState >= 2 && now >= nextDetect) {
      busy = true;
      try { await cycle(video, my); perf.value = {...perf.value, error: ''}; }
      catch (error) { perf.value = {...perf.value, error: (error as Error).message}; record('live-error', {message: (error as Error).message}); }
      finally { busy = false; }
      const still = tracks.value.every(t => t.motion < 0.04);
      quietSince = still ? quietSince || now : 0;
      const resting = !boost.value && quietSince && now - quietSince > 3000;
      // Intervalo: proporcional a la latencia real; más largo en reposo o en modo ahorro.
      const base = boost.value ? Math.max(40, detectAvg * 1.05) : Math.max(120, detectAvg * 1.6);
      const interval = Math.min(2000, base * (saver.value ? 2.5 : 1) * (resting ? 2 : 1));
      nextDetect = performance.now() + interval;
      perf.value = {...perf.value, interval: Math.round(interval), mode: saver.value ? 'ahorro' : resting ? 'reposo' : 'activo'};
    }
    schedule(30);
  };
  const schedule = (ms: number) => { setTimeout(() => {
    if (my !== token) return;
    if ('requestVideoFrameCallback' in video) video.requestVideoFrameCallback(() => void step()); else requestAnimationFrame(() => void step());
  }, ms); };
  schedule(0);
}

export function stop() {
  running = false;
  token++;
  tracker.reset();
  tracks.value = [];
  focus.value = null;
  perf.value = {...perf.value, mode: 'parado'};
}

async function cycle(video: Source, my: number) {
  const frame = draw(video, null, 640);
  latestFrame = frame;
  const t0 = performance.now();
  const {detections, ms} = await detect(await bitmap(frame));
  if (my !== token) return;
  detectAvg = detectAvg * 0.7 + ms * 0.3;
  timing('detect', ms);
  const current = tracker.update(detections, video instanceof HTMLVideoElement ? video.currentTime || t0 / 1000 : t0 / 1000);
  tracks.value = current.map(t => ({...t, name: spanishLabel(t.label)}));
  perf.value = {...perf.value, detectMs: Math.round(detectAvg)};
  await recognizeFocus(video, current, my);
}

function chooseFocus(current: Track[]): {box: Box; trackId: number | null; label: string | null} {
  if (selectedTrack !== null) {
    const t = current.find(t => t.id === selectedTrack);
    if (t) { selectedBox = t.box; return {box: t.box, trackId: t.id, label: spanishLabel(t.label)}; }
    // El objeto tocado se perdió: se mantiene su última caja un momento.
    if (selectedBox) return {box: selectedBox, trackId: null, label: null};
  }
  if (selectedBox) return {box: selectedBox, trackId: null, label: null};
  // Por defecto: el objeto detectado que más ocupa el visor central, o el propio visor.
  const inside = current.filter(t => iou(t.box, reticle) > 0.15).sort((a, b) => iou(b.box, reticle) - iou(a.box, reticle))[0];
  return inside ? {box: inside.box, trackId: inside.id, label: spanishLabel(inside.label)} : {box: reticle, trackId: null, label: null};
}

async function recognizeFocus(video: Source, current: Track[], my: number, force = false) {
  const target = chooseFocus(current);
  const key = target.trackId !== null ? 't' + target.trackId : 'r';
  const previous = focus.value;
  focus.value = {...target, recognition: previous && previous.trackId === target.trackId ? previous.recognition : null};
  if (!liveConcepts.value.length || boost.value) return; // nada aprendido o laboratorio midiendo: no gasta tiempo en vectores
  const now = performance.now();
  if (!force && now - lastEmbed < Math.max(450, embedAvg * 2.2) * (saver.value ? 2 : 1)) return;
  lastEmbed = now;
  const crop = draw(video, target.box, 256, true);
  const {vectors, ms} = await embed([await bitmap(crop)]);
  if (my !== token) return;
  embedAvg = embedAvg * 0.7 + ms * 0.3;
  timing('embed', ms);
  perf.value = {...perf.value, embedMs: Math.round(embedAvg)};
  const d = recognize(vectors[0]!);
  lastObserved = {vector: vectors[0]!, crop, at: Date.now()};
  history = [...history.filter(h => h.key === key), {key, conceptId: d.conceptId}].slice(-3);
  // Estable: las dos últimas observaciones del mismo foco coinciden.
  const stable = history.length >= 2 && history.at(-1)!.conceptId === history.at(-2)!.conceptId;
  focus.value = {...target, recognition: {conceptId: d.conceptId, name: d.name, bestName: d.bestName, score: d.score, margin: d.margin,
    threshold: d.threshold, reason: d.reason, stable, at: Date.now(), second: d.second, best: d.best}};
}

/** Imagen fija: detección única y reconocimiento del foco (se repite al tocar otra región). */
let stillSource: HTMLCanvasElement | null = null;
export async function analyzeStill(canvas: HTMLCanvasElement) {
  stop();
  stillSource = canvas;
  const my = ++token;
  tracker.reset();
  await cycle(canvas, my);
  await recognizeFocus(canvas, tracker.tracks, my, true);
}
export async function refreshStill() {
  if (!stillSource || running) return;
  const my = token;
  await recognizeFocus(stillSource, tracker.tracks, my, true);
}
export function clearStill() { stillSource = null; }

/** Vector del foco actual (o de una región) para enseñar: varias vistas con su espejo. */
export async function embedRegion(source: HTMLVideoElement | HTMLCanvasElement, box: Box) {
  const crop = draw(source, box, 256, true);
  const {vectors} = await embed([await bitmap(crop)], true);
  return {vector: vectors[0]!, flipped: vectors[1]!, crop};
}
