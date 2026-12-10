// Bucle de percepción en vivo con planificador adaptativo.
// - Detección: el intervalo se adapta a la latencia medida y se relaja cuando la escena está quieta.
// - Reconocimiento: solo del foco (el objeto tocado o lo que hay en el visor central), con caché temporal.
// - Se pausa al ocultar la app y nunca acumula trabajo: si el dispositivo va lento, simplemente hace menos.
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {record, timing} from '../core/diagnostics.ts';
import {draw, bitmap} from '../camera/camera.ts';
import {detect, embed, embedPrior} from './workers.ts';
import {aggregatePeople, type PeopleFrame} from './people.ts';
import {Tracker, iou, type Track} from './tracking.ts';
import {filterDetectionLabel, cropHasStructure} from './quality.ts';
import {recognize, modelVersion, liveConcepts, conceptName} from '../memory/knowledge.ts';
import {priorActive, priorFor, priorNeedsDedicatedExtractor, priorName, vocabFor} from './experimental.ts';
import type {VocabTag} from './vocab.ts';
import type {PriorSuggestion} from './prior.ts';
import {LowLightStabilizer, applyEnhancement, measureLuma, type EnhancePlan} from './lowlight.ts';
import {recordHardCase} from '../intelligence/store.ts';

export interface Recognition {
  conceptId: string | null; name: string | null; bestName: string | null; score: number; margin: number; threshold: number;
  reason: string; stable: boolean; at: number; second: string | null; best: string | null;
  /** Observaciones del mismo foco que apoyan la interpretación mostrada, de las últimas consideradas. */
  votes?: number; observations?: number;
  /** Hipótesis del conocimiento previo experimental (T1), si el ajuste está activo. */
  prior?: PriorSuggestion | null;
  /** Conceptos del vocabulario abierto (T6) que superan su umbral: «también veo…». Solo con el motor de precisión. */
  tags?: VocabTag[];
}

/** Etiquetas abiertas sin repetir la hipótesis principal. */
function openTags(media: Float32Array | undefined, prior: PriorSuggestion | null): VocabTag[] {
  if (media) lastMedia = {vec: media, at: Date.now()};
  const exclude = new Set<string>();
  if (prior?.classId) exclude.add(priorName(prior.classId));
  return vocabFor(media, exclude, 5);
}
/** Lo que se observó para esa interpretación: permite aprender de la respuesta del usuario sin volver a capturar. */
export interface Observed {vector: Float32Array; crop: HTMLCanvasElement; at: number}
export let lastObserved: Observed | null = null;
/** Último vector de escena de SigLIP 2 (vocabulario abierto), para pedir a Mistral que verifique candidatos. */
export let lastMedia: {vec: Float32Array; at: number} | null = null;
export interface FocusState {box: Box; trackId: number | null; label: string | null; recognition: Recognition | null}

export const tracks = signal<(Track & {name: string})[]>([]);
/** Presencia humana agregada del último fotograma (solo cifras; las cajas de personas se descartan al agregarlas). */
export const people = signal<PeopleFrame & {at: number}>({count: 0, coverage: 0, thirds: [0, 0, 0], at: 0});
export const focus = signal<FocusState | null>(null);
export const perf = signal({detectMs: 0, embedMs: 0, interval: 0, mode: 'parado' as 'activo' | 'reposo' | 'ahorro' | 'parado', error: ''});
export const saver = signal(false);
/** Realce con poca luz: 'auto' lo activa solo cuando la escena es oscura (noche, farolas). */
export const lowLightMode = signal<'auto' | 'off'>('auto');
/** Estado visible del realce nocturno (para el aviso del visor y el diagnóstico). */
export const lowLight = signal({active: false, darkness: 0, gain: 1});
const lowLightStabilizer = new LowLightStabilizer(0.3);
let lowLightPlan: EnhancePlan | null = null;

/** Realza en el sitio un lienzo con el plan nocturno vigente (fotograma completo o recorte). */
function enhanceCanvas(canvas: HTMLCanvasElement, plan: EnhancePlan | null, denoise: boolean) {
  if (!plan?.active) return;
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  if (!ctx) return;
  const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
  applyEnhancement(img.data, canvas.width, canvas.height, {...plan, denoise: denoise && plan.denoise});
  ctx.putImageData(img, 0, 0);
}

/** Mide la luz del fotograma y actualiza el plan estable; devuelve el plan a aplicar (o null de día). */
function updateLowLight(frame: HTMLCanvasElement, singleShot: boolean): EnhancePlan | null {
  if (lowLightMode.value === 'off') {
    if (lowLight.value.active) lowLight.value = {active: false, darkness: 0, gain: 1};
    lowLightPlan = null;
    return null;
  }
  const ctx = frame.getContext('2d', {willReadFrequently: true});
  if (!ctx) return null;
  const stats = measureLuma(ctx.getImageData(0, 0, frame.width, frame.height).data, frame.width, frame.height, 4);
  if (singleShot) lowLightStabilizer.reset();
  const plan = lowLightStabilizer.update(stats);
  lowLightPlan = plan.active ? plan : null;
  const next = {active: plan.active, darkness: Number(plan.darkness.toFixed(2)), gain: Number(plan.gain.toFixed(2))};
  const prev = lowLight.value;
  if (prev.active !== next.active || Math.abs(prev.darkness - next.darkness) > 0.05) lowLight.value = next;
  return lowLightPlan;
}

/** Realza un lienzo cualquiera (Preguntar, Escena, OCR) con el plan nocturno vigente; no hace nada de día. */
export function enhanceForNight(canvas: HTMLCanvasElement): boolean {
  if (!lowLightPlan?.active) return false;
  enhanceCanvas(canvas, lowLightPlan, true);
  return true;
}

/** Recorte del foco con el mismo realce que el fotograma (si hay poca luz). */
function focusCrop(source: Source, box: Box) {
  const crop = draw(source, box, 256, true);
  enhanceCanvas(crop, lowLightPlan, true);
  return crop;
}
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
let history: {key: string; conceptId: string | null; score: number}[] = [];
let priorHistory: {key: string; suggestion: PriorSuggestion}[] = [];
let quietSince = 0;

export function select(trackId: number | null, box: Box | null = null) {
  selectedTrack = trackId; selectedBox = box; history = []; priorHistory = []; lastEmbed = 0;
}

/** Recalcula el foco cuando cambia la memoria (enseñar, borrar...). */
modelVersion.subscribe(() => { history = []; priorHistory = []; lastEmbed = 0; });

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
  priorHistory = [];
  lowLightStabilizer.reset();
  lowLightPlan = null;
  lowLight.value = {active: false, darkness: 0, gain: 1};
  tracks.value = [];
  people.value = {count: 0, coverage: 0, thirds: [0, 0, 0], at: 0};
  focus.value = null;
  perf.value = {...perf.value, mode: 'parado'};
}

async function cycle(video: Source, my: number, force = false) {
  const frame = draw(video, null, 640);
  // De noche el detector y el observador ven el fotograma realzado (ganancia, gamma y balance de farola).
  enhanceCanvas(frame, updateLowLight(frame, force), false);
  latestFrame = frame;
  const t0 = performance.now();
  let detections: Awaited<ReturnType<typeof detect>>['detections'] = [];
  try {
    const res = await detect(await bitmap(frame), force ? 5000 : 15000);
    if (my !== token) return;
    detections = res.detections;
    people.value = {...aggregatePeople(res.people), at: Date.now()};
    detectAvg = detectAvg * 0.7 + res.ms * 0.3;
    timing('detect', res.ms);
    perf.value = {...perf.value, detectMs: Math.round(detectAvg)};
  } catch (error) {
    if (my !== token) return;
    // Si el detector auxiliar falla o agota tiempo (p. ej. en WebKit sin WebGL), la memoria personal y T4 siguen funcionando sobre el visor.
    record('detect-fallback', {message: (error as Error).message});
  }
  const current = tracker.update(detections, video instanceof HTMLVideoElement ? video.currentTime || t0 / 1000 : t0 / 1000);
  tracks.value = current.map(t => ({...t, name: filterDetectionLabel(t.label, t.score) ?? ''}));
  await recognizeFocus(video, current, my, force);
}

function chooseFocus(current: Track[]): {box: Box; trackId: number | null; label: string | null} {
  if (selectedTrack !== null) {
    const t = current.find(t => t.id === selectedTrack);
    if (t) { selectedBox = t.box; return {box: t.box, trackId: t.id, label: filterDetectionLabel(t.label, t.score)}; }
    // El objeto tocado se perdió: se mantiene su última caja un momento.
    if (selectedBox) return {box: selectedBox, trackId: null, label: null};
  }
  if (selectedBox) return {box: selectedBox, trackId: null, label: null};
  // Por defecto: el objeto detectado que más ocupa el visor central, o el propio visor.
  // Cuenta lo que solapa el visor (IoU) y también lo que lo cubre casi entero: un objeto mucho mayor que el visor (un gato que
  // llena la foto) tiene un IoU pequeño y antes se ignoraba, sin etiqueta.
  const covers = (t: Track) => {
    const w = Math.min(t.box.x + t.box.w, reticle.x + reticle.w) - Math.max(t.box.x, reticle.x);
    const h = Math.min(t.box.y + t.box.h, reticle.y + reticle.h) - Math.max(t.box.y, reticle.y);
    return Math.max(0, w) * Math.max(0, h) / Math.max(1e-6, reticle.w * reticle.h);
  };
  const fit = (t: Track) => Math.max(iou(t.box, reticle), covers(t) >= 0.6 ? 0.16 + covers(t) * 0.1 : 0);
  const inside = current.filter(t => fit(t) > 0.15).sort((a, b) => fit(b) - fit(a))[0];
  return inside ? {box: inside.box, trackId: inside.id, label: filterDetectionLabel(inside.label, inside.score)} : {box: reticle, trackId: null, label: null};
}

/** Estabiliza las sugerencias del conocimiento previo en vídeo en vivo votando las últimas 3 observaciones del mismo foco. */
function stabilizePrior(key: string, current: PriorSuggestion | null, singleShot: boolean): PriorSuggestion | null {
  if (!current) return null;
  if (singleShot) { priorHistory = []; return current; }
  // De noche hay más ruido entre fotogramas: se vota sobre más observaciones (5 en vez de 3) para una etiqueta estable.
  priorHistory = [...priorHistory.filter(h => h.key === key), {key, suggestion: current}].slice(lowLightPlan?.active ? -5 : -3);
  if (priorHistory.length === 1) return current;
  const counts = new Map<string, {n: number; best: PriorSuggestion}>();
  for (const h of priorHistory) {
    const id = h.suggestion.classId ?? (h.suggestion.confidence >= 0.68 ? '~' + h.suggestion.best : '');
    const entry = counts.get(id) ?? {n: 0, best: h.suggestion};
    entry.n++;
    if (h.suggestion.score >= entry.best.score) entry.best = h.suggestion;
    counts.set(id, entry);
  }
  const winner = [...counts.entries()].sort((a, b) => b[1].n - a[1].n)[0];
  return winner ? winner[1].best : current;
}

async function recognizeFocus(video: Source, current: Track[], my: number, force = false) {
  const target = chooseFocus(current);
  const key = target.trackId !== null ? 't' + target.trackId : 'r';
  const previous = focus.value;
  focus.value = {...target, recognition: previous && previous.trackId === target.trackId ? previous.recognition : null};
  const learned = liveConcepts.value.length > 0;
  if ((!learned && !priorActive()) || boost.value) return; // nada que reconocer o laboratorio midiendo: no gasta tiempo en vectores
  const now = performance.now();
  if (!force && now - lastEmbed < Math.max(450, embedAvg * 2.2) * (saver.value ? 2 : 1)) return;
  lastEmbed = now;
  const crop = focusCrop(video, target.box);
  const structured = cropHasStructure(crop);
  if (!learned) {
    // Si es una sombra plana o una pared uniforme, se abstiene sin gastar inferencia ni emitir etiquetas absurdas.
    if (!structured) {
      focus.value = {...target, label: null, recognition: {conceptId: null, name: null, bestName: null, score: 0, margin: 0, threshold: 1,
        reason: 'prior-only', stable: false, at: Date.now(), second: null, best: null, prior: null}};
      return;
    }
    // Solo el conocimiento previo: no hay conceptos del usuario con los que comparar.
    const res = priorNeedsDedicatedExtractor()
      ? await embedPrior([await bitmap(crop)])
      : await embed([await bitmap(crop)]);
    if (my !== token) return;
    embedAvg = embedAvg * 0.7 + res.ms * 0.3;
    timing('embed', res.ms);
    perf.value = {...perf.value, embedMs: Math.round(embedAvg)};
    const prior = stabilizePrior(key, priorFor(res.vectors[0]!, res.means?.[0]), force);
    const pMargin = prior?.margin ?? 0;
    if (prior && !prior.classId && prior.confidence >= 0.35 && prior.confidence < 0.68 && pMargin < 0.8) {
      void recordHardCase({kind: 'low_margin', detectorLabel: target.label, priorBest: prior.best, priorScore: prior.score, priorMargin: pMargin});
    }
    focus.value = {...target, recognition: {conceptId: null, name: null, bestName: null, score: 0, margin: 0, threshold: 1,
      reason: 'prior-only', stable: false, at: Date.now(), second: null, best: null, prior, tags: openTags(res.means?.[0], prior)}};
    return;
  }
  const runPriorParallel = force && structured && priorActive() && priorNeedsDedicatedExtractor();
  const mainTask = embed([await bitmap(crop)]);
  const priorTask = runPriorParallel ? embedPrior([await bitmap(crop)]).catch(() => null) : null;
  const {vectors, means, ms} = await mainTask;
  if (my !== token) return;
  embedAvg = embedAvg * 0.7 + ms * 0.3;
  timing('embed', ms);
  perf.value = {...perf.value, embedMs: Math.round(embedAvg)};
  lastObserved = {vector: vectors[0]!, crop, at: Date.now()};
  const d = recognize(vectors[0]!);
  history = [...history.filter(h => h.key === key), {key, conceptId: d.conceptId, score: d.score}].slice(-5);
  // Fusión temporal por voto: la interpretación mostrada es la mayoritaria en las últimas 5 observaciones del mismo
  // foco. En CORe50 (experiments/core50_temporal.ts) votar 3-5 fotogramas sube el reconocimiento de lo conocido
  // de 0,76 a 0,87-0,89 sin empeorar el rechazo; promediar vectores lo sube más pero hunde el rechazo.
  const fused = vote(history);
  const stable = fused.count >= 2 && fused.count * 2 > history.length;
  const shown = fused.conceptId === d.conceptId ? d : {...d, conceptId: fused.conceptId, reason: fused.conceptId ? 'accepted' as const : d.reason,
    score: fused.score, name: fused.conceptId ? conceptName(fused.conceptId) : null};
  const baseRec = {conceptId: shown.conceptId, name: shown.name, bestName: d.bestName, score: shown.score, margin: d.margin,
    threshold: d.threshold, reason: shown.reason, stable, at: Date.now(), second: d.second, best: d.best, votes: fused.count, observations: history.length};
  let prior: PriorSuggestion | null = null;
  let tags: VocabTag[] = [];
  if (structured && priorActive() && !shown.conceptId) {
    if (priorNeedsDedicatedExtractor()) {
      // Publica primero la decisión personal para que la interfaz responda al instante sin esperar al segundo worker.
      focus.value = {...target, recognition: {...baseRec, prior: null}};
      const resT3 = priorTask ? await priorTask : await embedPrior([await bitmap(crop)]).catch(() => null);
      if (my !== token) return;
      if (resT3) {
        prior = stabilizePrior(key, priorFor(resT3.vectors[0]!, resT3.means?.[0]), force);
        tags = openTags(resT3.means?.[0], prior);
      }
    } else {
      prior = stabilizePrior(key, priorFor(vectors[0]!, means?.[0]), force);
    }
    const pMargin = prior?.margin ?? 0;
    if (prior && !prior.classId && prior.confidence >= 0.35 && prior.confidence < 0.68 && pMargin < 0.8) {
      void recordHardCase({kind: 'low_margin', detectorLabel: target.label, priorBest: prior.best, priorScore: prior.score, priorMargin: pMargin});
    }
  }
  focus.value = {...target, recognition: {...baseRec, prior, tags}};
}

/** Mayoría entre observaciones (null también vota: «no lo conozco»). Empate: la más reciente. */
export function vote(list: {conceptId: string | null; score: number}[]) {
  const tally = new Map<string | null, {count: number; score: number; last: number}>();
  list.forEach((h, i) => { const t = tally.get(h.conceptId) ?? {count: 0, score: 0, last: 0}; t.count++; t.score += h.score; t.last = i; tally.set(h.conceptId, t); });
  const [conceptId, t] = [...tally].sort((a, b) => b[1].count - a[1].count || b[1].last - a[1].last)[0] ?? [null, {count: 0, score: 0, last: 0}];
  return {conceptId, count: t.count, score: t.count ? t.score / t.count : 0};
}

/** Imagen fija: detección única y reconocimiento del foco (se repite al tocar otra región). */
let stillSource: HTMLCanvasElement | null = null;
export async function analyzeStill(canvas: HTMLCanvasElement) {
  stop();
  stillSource = canvas;
  const my = ++token;
  tracker.reset();
  await cycle(canvas, my, true);
}
export async function refreshStill() {
  if (!stillSource || running) return;
  const my = token;
  await recognizeFocus(stillSource, tracker.tracks, my, true);
}
export function clearStill() { stillSource = null; }

/** Vector del foco actual (o de una región) para enseñar: varias vistas con su espejo. */
export async function embedRegion(source: HTMLVideoElement | HTMLCanvasElement, box: Box, flip = true) {
  const crop = focusCrop(source, box);
  const {vectors} = await embed([await bitmap(crop)], flip);
  return {vector: vectors[0]!, flipped: vectors[1], crop};
}
