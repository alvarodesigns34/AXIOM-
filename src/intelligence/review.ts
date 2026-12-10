// Revisión temporal exhaustiva de una grabación por Mistral (mandato §4.3).
//
// Mistral no acepta vídeo (documentación oficial, comprobada el 2026-12-10: imágenes JPEG/PNG/WEBP, máximo 8 por
// petición). Por eso AXIOM recorre la grabación entera en tramos consecutivos:
//  1. Muestreo uniforme que garantiza cobertura de toda la duración, más muestreo adaptativo donde la cronología local
//     detecta movimiento o cortes de plano. Los instantes NO dependen de lo que haya visto el detector local.
//  2. Cada tramo viaja como hasta 4 hojas de contacto (4×3 viñetas con su marca de tiempo impresa) con la memoria de los
//     tramos anteriores; Mistral devuelve observaciones fechadas y la memoria actualizada para el siguiente.
//  3. Segunda revisión, con fotogramas más densos, de los intervalos que Mistral marcó como dudosos.
//  4. Síntesis global en el informe, con la cobertura real declarada.
// La cobertura se mide con lo que llegó de verdad a Mistral y se separa en duración, tiempo representado, fotogramas
// vistos, cobertura estimada (±0,5 s) e intervalos no analizados: nunca se presenta como «vídeo visto al 100 %».
// El estado se guarda en la sesión tras cada tramo: una grabación larga se puede continuar por fases sin perder contexto.
import type {SessionRecord, VideoScanSample} from './types.ts';
import type {ReviewAnswer} from '../cloud/client.ts';

export const CELLS = {cols: 4, rows: 3};
export const SHEETS_PER_BATCH = 4;
export const FRAMES_PER_BATCH = CELLS.cols * CELLS.rows * SHEETS_PER_BATCH;
/** Coste medio estimado por petición (µUSD) con las tarifas del servidor para Large 4: ~17 000 tokens de entrada y ~2 500 de salida. */
export const EST_BATCH_MICROUSD = 34_000;
export const EST_SYNTH_MICROUSD = 60_000;

export interface ReviewBatch {
  index: number;
  startSec: number;
  endSec: number;
  times: number[];
  /** Instantes que llegaron de verdad a Mistral (descontados los fotogramas que no se pudieron extraer o anonimizar). */
  sent?: number[];
  status: 'pendiente' | 'hecho' | 'fallido';
  result?: ReviewAnswer;
  costMicroUsd?: number;
  ms?: number;
  error?: string;
  /** Segunda pasada sobre un intervalo dudoso. */
  pass?: 2;
}

export interface ReviewState {
  version: 1;
  createdAt: number;
  updatedAt: number;
  durationSec: number;
  stepSec: number;
  radiusSec: number;
  adaptiveFrames: number;
  /** Fotogramas uniformes que no se envían porque la cronología local midió un tramo sin cambios (ahorro de coste). */
  staticSkipped?: number;
  batches: ReviewBatch[];
  /** Memoria temporal entre tramos: estado de escena que Mistral actualiza en cada uno. */
  memory: string;
  status: 'pendiente' | 'en_curso' | 'pausada' | 'completa';
}

/**
 * Cobertura de una revisión, separada en medidas que no se deben confundir:
 * - duración del vídeo;
 * - tiempo representado: los tramos revisados, cada fotograma «representa» medio paso a cada lado (no es lo visto);
 * - fotogramas vistos de verdad por Mistral;
 * - cobertura estimada: tiempo a menos de ±0,5 s de un fotograma visto (lo que un evento breve no puede esquivar);
 * - intervalos no analizados: lo que ningún tramo revisado representa (pendientes, fallidos o huecos).
 */
export interface Coverage {
  durationSec: number;
  segments: number;
  segmentsDone: number;
  /** Tiempo representado por los tramos revisados (s) y su fracción de la duración. */
  representedSec: number;
  representedFraction: number;
  /** Cobertura estimada: tiempo a menos de `radiusSec` de un fotograma visto. */
  coveredSec: number;
  fraction: number;
  radiusSec: number;
  framesPlanned: number;
  framesSent: number;
  framesDiscarded: number;
  /** Separación media y máxima entre fotogramas vistos (incluidos los bordes del vídeo). */
  meanSpacingSec: number;
  maxGapSec: number;
  /** Intervalos que ningún tramo revisado representa (≥ 0,5 s). */
  gaps: [number, number][];
  reviewedIntervals: [number, number][];
  costMicroUsd: number;
  processingMs: number;
}

const r2 = (x: number) => Number(x.toFixed(2));

/** Paso uniforme según la duración: denso en vídeos cortos, más espaciado en los largos (coste acotado). */
export function stepFor(durationSec: number) {
  return durationSec <= 60 ? 1 : durationSec <= 300 ? 1.5 : durationSec <= 900 ? 2 : Math.max(2, durationSec / 450);
}

/**
 * Plan de revisión: instantes uniformes cada `stepSec` (centrados) más instantes adaptativos en el punto medio de los
 * huecos con movimiento o corte de plano según la cronología local (hasta un 20 % extra), agrupados en tramos de
 * FRAMES_PER_BATCH viñetas consecutivas.
 */
export function planReview(durationSec: number, samples: VideoScanSample[] = [], opts: {stepSec?: number; radiusSec?: number; adaptiveShare?: number; thinStatic?: boolean} = {}): ReviewState {
  const d = Math.max(0.5, durationSec);
  const step = opts.stepSec ?? stepFor(d);
  const n = Math.max(1, Math.round(d / step));
  const times = new Set<number>();
  for (let i = 0; i < n; i++) times.add(r2(((i + 0.5) / n) * d));
  const uniform = [...times].sort((a, b) => a - b);
  // Adaptativo: puntos medios entre muestras uniformes vecinas con más movimiento en la cronología local.
  const motionAt = (t: number) => {
    let best = 0;
    for (const s of samples) if (Math.abs(s.t - t) <= step) best = Math.max(best, s.motion + (s.cut ? 1 : 0));
    return best;
  };
  const budget = Math.floor(uniform.length * (opts.adaptiveShare ?? 0.2));
  let adaptive = 0;
  if (samples.length && budget > 0) {
    const motions = samples.map(s => s.motion).sort((a, b) => a - b);
    const active = Math.max(0.015, (motions[Math.floor(motions.length * 0.3)] ?? 0) * 2.5);
    const mids = uniform.slice(1).map((t, i) => ({t: r2((t + uniform[i]!) / 2), score: motionAt((t + uniform[i]!) / 2)}))
      .filter(m => m.score >= active).sort((a, b) => b.score - a.score).slice(0, budget);
    for (const m of mids) if (!times.has(m.t)) { times.add(m.t); adaptive++; }
  }
  // Tramos sin cambios: si la cronología local mide, alrededor de varios instantes seguidos, movimiento de fondo, ningún
  // corte y los mismos objetos, se envía uno de cada tres. Ver un fotograma idéntico tres veces no aporta nada a Mistral.
  let staticSkipped = 0;
  if (samples.length >= 6 && opts.thinStatic !== false) {
    const motions = samples.map(s => s.motion).sort((a, b) => a - b);
    const calm = Math.min(0.01, Math.max(0.002, (motions[Math.floor(motions.length * 0.3)] ?? 0) * 1.5));
    const near = (t: number) => samples.filter(s => Math.abs(s.t - t) <= step);
    const key = (t: number) => near(t).map(s => s.objects.map(([l]) => l).sort().join('|')).join('/');
    const quiet = (t: number) => { const ns = near(t); return ns.length > 0 && ns.every(s => s.motion <= calm && !s.cut); };
    let run: number[] = [];
    const flush = () => {
      if (run.length >= 3) run.forEach((t, k) => { if (k % 3 !== 0 && k !== run.length - 1) { times.delete(t); staticSkipped++; } });
      run = [];
    };
    for (const t of uniform) {
      if (quiet(t) && (!run.length || key(t) === key(run[0]!))) run.push(t);
      else { flush(); if (quiet(t)) run.push(t); }
    }
    flush();
  }
  const all = [...times].sort((a, b) => a - b);
  const batches: ReviewBatch[] = [];
  for (let i = 0; i * FRAMES_PER_BATCH < all.length; i++) {
    const slice = all.slice(i * FRAMES_PER_BATCH, (i + 1) * FRAMES_PER_BATCH);
    batches.push({index: i, startSec: slice[0]!, endSec: slice.at(-1)!, times: slice, status: 'pendiente'});
  }
  const now = Date.now();
  return {version: 1, createdAt: now, updatedAt: now, durationSec: r2(d), stepSec: r2(step), radiusSec: opts.radiusSec ?? 1,
    adaptiveFrames: adaptive, ...(staticSkipped ? {staticSkipped} : {}), batches, memory: '', status: 'pendiente'};
}

/** Une intervalos solapados. */
function union(intervals: [number, number][]): [number, number][] {
  const sorted = intervals.filter(([a, b]) => b > a).sort((x, y) => x[0] - y[0]);
  const out: [number, number][] = [];
  for (const [a, b] of sorted) {
    const last = out.at(-1);
    if (last && a <= last[1] + 1e-6) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

/** Radio de la cobertura estimada: un fotograma visto solo «cubre» medio segundo a cada lado. */
export const COVER_RADIUS_SEC = 0.5;

/** Cobertura medida con lo que llegó de verdad a Mistral; los tramos pendientes o fallidos cuentan como no analizados. */
export function coverageOf(state: ReviewState): Coverage {
  const d = state.durationSec, r = COVER_RADIUS_SEC;
  const done = state.batches.filter(b => b.status === 'hecho');
  const sent = [...new Set(done.flatMap(b => b.sent ?? b.times))].sort((a, b) => a - b);
  const covered = union(sent.map(t => [Math.max(0, t - r), Math.min(d, t + r)] as [number, number]));
  const coveredSec = covered.reduce((a, [x, y]) => a + (y - x), 0);
  // Representado: cada fotograma visto vale la mitad del hueco con sus vecinos, como mucho 2 pasos del plan (un tramo
  // aclarado por no tener cambios sigue representado; un tramo pendiente o fallido, no).
  const cap = Math.max(r, state.stepSec * 2);
  const represented = union(sent.map((t, i) => {
    const left = i > 0 ? (t - sent[i - 1]!) / 2 : state.stepSec / 2, right = i < sent.length - 1 ? (sent[i + 1]! - t) / 2 : state.stepSec / 2;
    return [Math.max(0, t - Math.min(cap, Math.max(r, left))), Math.min(d, t + Math.min(cap, Math.max(r, right)))] as [number, number];
  }));
  const representedSec = represented.reduce((a, [x, y]) => a + (y - x), 0);
  const gaps: [number, number][] = [];
  let cursor = 0;
  for (const [a, b] of represented) { if (a - cursor >= 0.5) gaps.push([r2(cursor), r2(a)]); cursor = b; }
  if (d - cursor >= 0.5) gaps.push([r2(cursor), r2(d)]);
  const spacings = sent.length ? [sent[0]!, ...sent.slice(1).map((t, i) => t - sent[i]!), d - sent.at(-1)!] : [d];
  const first = state.batches.filter(b => !b.pass);
  return {
    durationSec: d,
    segments: first.length,
    segmentsDone: first.filter(b => b.status === 'hecho').length,
    representedSec: r2(representedSec),
    representedFraction: d ? Number(Math.min(1, representedSec / d).toFixed(3)) : 0,
    coveredSec: r2(coveredSec),
    fraction: d ? Number(Math.min(1, coveredSec / d).toFixed(3)) : 0,
    radiusSec: r,
    framesPlanned: state.batches.reduce((a, b) => a + b.times.length, 0),
    framesSent: sent.length,
    framesDiscarded: done.reduce((a, b) => a + (b.sent ? b.times.length - b.sent.length : 0), 0),
    meanSpacingSec: sent.length ? r2(d / sent.length) : r2(d),
    maxGapSec: r2(Math.max(...spacings)),
    gaps,
    reviewedIntervals: covered.map(([a, b]) => [r2(a), r2(b)] as [number, number]),
    costMicroUsd: state.batches.reduce((a, b) => a + (b.costMicroUsd ?? 0), 0),
    processingMs: state.batches.reduce((a, b) => a + (b.ms ?? 0), 0),
  };
}

/** Coste estimado de lo que falta (µUSD), para pedir confirmación antes de gastar. */
export function estimateRemaining(state: ReviewState, includeSynthesis = true) {
  const pending = state.batches.filter(b => b.status !== 'hecho').length;
  return pending * EST_BATCH_MICROUSD + (includeSynthesis ? EST_SYNTH_MICROUSD : 0);
}

const sec = (raw: string, max: number) => {
  const n = Number(String(raw ?? '').replace(',', '.').replace(/[^\d.-]/g, ''));
  return Number.isFinite(n) && n >= 0 && n <= max + 0.05 ? r2(Math.min(max, n)) : undefined;
};

/** Cronología local del tramo, compacta, para que Mistral contraste lo que ve con lo que detectó el dispositivo. */
function localSlice(session: SessionRecord, a: number, b: number) {
  return (session.videoScan?.samples ?? []).filter(s => s.t >= a - 0.5 && s.t <= b + 0.5).slice(0, 60).map(s => ({
    t: s.t, mov: s.motion, luz: s.luma,
    ...(s.objects.length ? {obj: s.objects.map(([l, c]) => (c > 1 ? `${l}×${c}` : l)).join(', ')} : {}),
    ...(s.scene?.length ? {escena: s.scene.join(', ')} : {}),
    ...(s.people ? {personas: s.people} : {}), ...(s.rel?.length ? {rel: s.rel.join('; ')} : {}), ...(s.cut ? {corte: true} : {}),
  }));
}

export interface ReviewDeps {
  /** Hojas de contacto con los instantes pedidos (personas ya tapadas). */
  sheets: (session: SessionRecord, times: number[]) => Promise<{dataUrl: string; times: number[]}[]>;
  call: (question: string, context: unknown, images: string[]) => Promise<{answer: ReviewAnswer; cost: number | null}>;
  save: (state: ReviewState) => Promise<void>;
  onProgress?: (state: ReviewState, label: string) => void;
  /** Se consulta antes de cada petición; si devuelve false, la revisión queda en pausa y puede continuarse. */
  shouldContinue?: () => boolean;
}

async function runBatch(session: SessionRecord, state: ReviewState, batch: ReviewBatch, deps: ReviewDeps) {
  const t0 = Date.now();
  const d = state.durationSec;
  try {
    const sheets = await deps.sheets(session, batch.times);
    const sent = sheets.flatMap(s => s.times);
    if (!sheets.length || !sent.length) throw new Error('No se pudieron extraer fotogramas de este tramo.');
    const total = state.batches.filter(b => !b.pass).length;
    const context = {
      sesion: {titulo: session.title, duracion_s: d, privacidad: session.privacyMode ?? 'personal'},
      tramo: {
        numero: batch.pass ? `segunda revisión de un intervalo dudoso` : `${batch.index + 1} de ${total}`,
        inicio_s: batch.startSec, fin_s: batch.endSec,
        vinetas_por_hoja: CELLS.cols * CELLS.rows,
        hojas: sheets.map((s, i) => ({imagen: i + 1, instantes_s: s.times})),
        cronologia_local: localSlice(session, batch.startSec, batch.endSec),
      },
      memoria: state.memory || 'Primer tramo: aún no hay memoria.',
    };
    const question = batch.pass
      ? `Revisa de nuevo con más detalle el intervalo ${batch.startSec}–${batch.endSec} s, que quedó dudoso: resuelve la duda si las viñetas lo permiten y actualiza la memoria.`
      : `Revisa el tramo ${batch.startSec}–${batch.endSec} s de la grabación (tramo ${batch.index + 1} de ${total}) y actualiza la memoria.`;
    const res = await deps.call(question, context, sheets.map(s => s.dataUrl));
    const a = res.answer;
    // Instantes fuera del tramo se anulan: Mistral solo puede afirmar sobre lo que recibió.
    const lo = batch.startSec - state.radiusSec, hi = batch.endSec + state.radiusSec;
    const inRange = (raw: string) => { const v = sec(raw, d); return v !== undefined && v >= lo && v <= hi ? String(v) : ''; };
    batch.result = {
      ...a,
      observations: a.observations.map(o => ({...o, start_sec: inRange(o.start_sec), end_sec: inRange(o.end_sec)})),
      objects: a.objects.map(o => ({...o, first_sec: inRange(o.first_sec), last_sec: inRange(o.last_sec)})),
      changes: a.changes.map(c => ({...c, at_sec: inRange(c.at_sec)})),
      uncertain_intervals: a.uncertain_intervals.map(u => ({...u, start_sec: inRange(u.start_sec), end_sec: inRange(u.end_sec)})),
    };
    batch.sent = sent;
    batch.status = 'hecho';
    batch.costMicroUsd = res.cost ?? 0;
    if (a.scene_state.trim()) state.memory = a.scene_state.trim();
  } catch (err) {
    batch.status = 'fallido';
    batch.error = (err as Error).message?.slice(0, 200) || 'Error';
  }
  batch.ms = Date.now() - t0;
  state.updatedAt = Date.now();
  await deps.save(state);
}

/** Intervalos dudosos para la segunda pasada: los que Mistral marcó, fusionados, hasta `max`. */
export function ambiguousIntervals(state: ReviewState, max = 3): [number, number][] {
  const raw = state.batches.filter(b => b.status === 'hecho' && !b.pass).flatMap(b => b.result?.uncertain_intervals ?? [])
    .filter(u => u.start_sec !== '' && u.end_sec !== '')
    .map(u => [Number(u.start_sec), Number(u.end_sec)] as [number, number])
    .filter(([a, b]) => Number.isFinite(a) && Number.isFinite(b) && b >= a);
  return union(raw.map(([a, b]) => [a, Math.max(b, a + 0.5)] as [number, number])).slice(0, max);
}

/** Recorre los tramos pendientes en orden; después, segunda pasada sobre lo dudoso. Reanudable. */
export async function runReview(session: SessionRecord, state: ReviewState, deps: ReviewDeps, opts: {secondPass?: number} = {}) {
  state.status = 'en_curso';
  for (const batch of state.batches) {
    if (batch.status === 'hecho' || batch.pass) continue;
    if (deps.shouldContinue && !deps.shouldContinue()) { state.status = 'pausada'; await deps.save(state); return state; }
    deps.onProgress?.(state, `Mistral revisa el tramo ${batch.index + 1} de ${state.batches.filter(b => !b.pass).length}`);
    await runBatch(session, state, batch, deps);
    if (batch.status === 'fallido') { state.status = 'pausada'; await deps.save(state); return state; }
  }
  const maxSecond = opts.secondPass ?? 2;
  const already = state.batches.filter(b => b.pass).length;
  if (already < maxSecond) {
    for (const [a, b] of ambiguousIntervals(state, maxSecond - already)) {
      if (deps.shouldContinue && !deps.shouldContinue()) break;
      const span = Math.max(0.5, b - a);
      const count = Math.min(CELLS.cols * CELLS.rows * 2, Math.max(8, Math.round(span / 0.25)));
      const times = Array.from({length: count}, (_, i) => r2(Math.min(state.durationSec - 0.05, a + (span * (i + 0.5)) / count)));
      const batch: ReviewBatch = {index: state.batches.length, startSec: r2(a), endSec: r2(b), times, status: 'pendiente', pass: 2};
      state.batches.push(batch);
      deps.onProgress?.(state, `Segunda revisión de ${r2(a)}–${r2(b)} s`);
      await runBatch(session, state, batch, deps);
    }
  }
  state.status = state.batches.every(b => b.status === 'hecho' || b.pass) ? 'completa' : 'pausada';
  await deps.save(state);
  return state;
}

/** Resumen compacto de toda la revisión para la síntesis global del informe. */
export function reviewDigest(state: ReviewState) {
  const cov = coverageOf(state);
  return {
    cobertura: {
      duracion_s: cov.durationSec, representado_s: cov.representedSec, cobertura_estimada_pct: Math.round(cov.fraction * 100),
      nota: `Mistral vio ${cov.framesSent} fotogramas sueltos (uno cada ${cov.meanSpacingSec} s de media, hueco máximo ${cov.maxGapSec} s). Lo que dure menos que ese hueco puede no aparecer en ninguno.`,
      radio_s: cov.radiusSec, tramos: `${cov.segmentsDone}/${cov.segments}`, fotogramas_enviados: cov.framesSent,
      intervalos_sin_evidencia: cov.gaps,
    },
    tramos: state.batches.filter(b => b.status === 'hecho').map(b => ({
      intervalo_s: [b.startSec, b.endSec], ...(b.pass ? {segunda_revision: true} : {}),
      resumen: b.result!.segment_summary,
      observaciones: b.result!.observations.slice(0, 10).map(o => ({desde_s: o.start_sec, hasta_s: o.end_sec, tipo: o.kind, novedad: o.novelty, texto: o.description})),
      objetos: b.result!.objects.slice(0, 12).map(o => ({nombre: o.name, desde_s: o.first_sec, hasta_s: o.last_sec, detector_local: o.local_detector})),
      cambios: b.result!.changes, contradicciones: b.result!.contradictions, dudas: b.result!.uncertain_intervals,
    })),
    memoria_final: state.memory,
  };
}

/** Objetos que Mistral vio y el detector local no recogió (mandato §4.5: «qué elementos no detectó el sistema local»). */
export function missedByLocal(state: ReviewState) {
  const map = new Map<string, {name: string; first?: number; last?: number; note: string}>();
  for (const b of state.batches) for (const o of b.result?.objects ?? []) {
    if (o.local_detector !== 'no_lo_vio') continue;
    const key = o.name.trim().toLowerCase();
    const f = o.first_sec === '' ? undefined : Number(o.first_sec), l = o.last_sec === '' ? undefined : Number(o.last_sec);
    const cur = map.get(key);
    if (!cur) map.set(key, {name: o.name, first: f, last: l, note: o.note});
    else { if (f !== undefined) cur.first = Math.min(cur.first ?? f, f); if (l !== undefined) cur.last = Math.max(cur.last ?? l, l); }
  }
  return [...map.values()];
}
