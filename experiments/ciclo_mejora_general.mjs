// Experimento reproducible (0,00 USD) de mejora general de extremo a extremo en AXIOM.
// Recorre: fallo repetido -> diagnóstico automático -> ajuste acotado en RuntimePolicy ->
// evaluación en 2 escenas hold-out NUNCA vistas (midiendo falsas alertas eliminadas Y aciertos
// verdaderos conservados/perdidos) -> comprobación de reversión no destructiva.
// Nunca toca conjuntos sellados (fabrica/evaluacion/sellado/, local/, CORe50 3/7/10/11 ni Open Images test).
import {Tracker} from '../src/perception/tracking.ts';
import {priorDisplay} from '../src/perception/prior.ts';
import {proposeLearningCycle} from '../src/intelligence/learning.ts';
import {adoptLearningCycle, learnings, revertLearningCycle, hardCases, sessions} from '../src/intelligence/store.ts';
import {DEFAULT_RUNTIME_POLICY, restoreRuntimePolicy, runtimePolicy} from '../src/intelligence/runtime.ts';

function runTrackingScenario(frames) {
  // Sin opciones: lee directamente runtimePolicy.value en vivo (trackMaxAgeSec y trackDuplicateIou)
  const tracker = new Tracker();
  const seenIdsByObject = new Map();
  let duplicateBoxesKept = 0;
  let falseMergesOfDistinct = 0;

  for (const frame of frames) {
    const tracks = tracker.update(frame.dets, frame.tSec);
    if (frame.expectMaxTracks && tracks.length > frame.expectMaxTracks) {
      duplicateBoxesKept += tracks.length - frame.expectMaxTracks;
    }
    if (frame.expectDistinctMin && tracks.length < frame.expectDistinctMin) {
      falseMergesOfDistinct += frame.expectDistinctMin - tracks.length;
    }
    for (const obj of frame.groundTruth ?? []) {
      const match = tracks.find(tr => Math.hypot(tr.box.x - obj.box.x, tr.box.y - obj.box.y) < 0.08);
      if (match) {
        const set = seenIdsByObject.get(obj.name) ?? new Set();
        set.add(match.id);
        seenIdsByObject.set(obj.name, set);
      }
    }
  }
  let fragmentations = 0;
  for (const ids of seenIdsByObject.values()) {
    if (ids.size > 1) fragmentations += ids.size - 1;
  }
  return {fragmentations, duplicateBoxesKept, falseMergesOfDistinct};
}

// 1) Escenas de DESCUBRIMIENTO (donde se detecta el patrón de fallo)
const discoverySessions = [
  {
    id: 'exp-disc-1', title: 'Descubrimiento pasillo 1', sceneTag: 'pasillo-descubrimiento', mode: 'observe',
    startedAt: 1000, endedAt: 11000, durationSec: 10, calibrated: false, zones: [],
    trajectories: [
      {id: 't1', trackId: 1, label: 'caja', conceptId: null, startSec: 1.0, endSec: 3.0, dwellSec: 2.0, points: [{t: 1, x: 0.2, y: 0.5}, {t: 3, x: 0.45, y: 0.5}]},
      {id: 't2', trackId: 2, label: 'caja', conceptId: null, startSec: 4.3, endSec: 6.5, dwellSec: 2.2, points: [{t: 4.3, x: 0.52, y: 0.5}, {t: 6.5, x: 0.8, y: 0.5}]},
    ],
    events: [],
    summary: {objectCount: 2, eventCount: 0, anomalyCount: 0, changeScore: 0.12, headline: 'Descubrimiento 1'},
    updatedAt: 11000,
  },
  {
    id: 'exp-disc-2', title: 'Descubrimiento mesa 2', sceneTag: 'mesa-descubrimiento', mode: 'observe',
    startedAt: 20000, endedAt: 30000, durationSec: 10, calibrated: false, zones: [],
    trajectories: [
      {id: 't3', trackId: 3, label: 'botella', conceptId: null, startSec: 1.5, endSec: 3.2, dwellSec: 1.7, points: [{t: 1.5, x: 0.3, y: 0.4}, {t: 3.2, x: 0.48, y: 0.42}]},
      {id: 't4', trackId: 4, label: 'botella', conceptId: null, startSec: 4.5, endSec: 6.8, dwellSec: 2.3, points: [{t: 4.5, x: 0.54, y: 0.43}, {t: 6.8, x: 0.72, y: 0.44}]},
    ],
    events: [],
    summary: {objectCount: 2, eventCount: 0, anomalyCount: 0, changeScore: 0.14, headline: 'Descubrimiento 2'},
    updatedAt: 30000,
  },
];

// 2) Dos escenas HOLD-OUT NUNCA VISTAS durante el diagnóstico
// Hold-out A: Taller (pieza que pasa 1,35 s tras una columna + caja duplicada solapada IoU ≈ 0,74 + dos objetos distintos que NO deben fusionarse)
const holdoutTallerFrames = [
  {tSec: 0.0, dets: [{label: 'pieza', score: 0.88, box: {x: 0.15, y: 0.4, w: 0.14, h: 0.18}}], groundTruth: [{name: 'pieza-A', box: {x: 0.15, y: 0.4}}]},
  {tSec: 0.3, dets: [
    {label: 'pieza', score: 0.90, box: {x: 0.20, y: 0.4, w: 0.14, h: 0.18}},
    {label: 'pieza', score: 0.71, box: {x: 0.214, y: 0.412, w: 0.14, h: 0.18}},
  ], expectMaxTracks: 1, groundTruth: [{name: 'pieza-A', box: {x: 0.20, y: 0.4}}]},
  {tSec: 1.65, dets: [{label: 'pieza', score: 0.86, box: {x: 0.34, y: 0.4, w: 0.14, h: 0.18}}], groundTruth: [{name: 'pieza-A', box: {x: 0.34, y: 0.4}}]},
  {tSec: 2.1, dets: [
    {label: 'pieza', score: 0.87, box: {x: 0.36, y: 0.4, w: 0.14, h: 0.18}},
    {label: 'pieza', score: 0.85, box: {x: 0.68, y: 0.4, w: 0.14, h: 0.18}},
  ], expectDistinctMin: 2},
];

// Hold-out B: Entrada (paquete con oclusión breve de 1,35 s por puerta + caja duplicada solapada IoU ≈ 0,74 + control de dos objetos distintos)
const holdoutEntradaFrames = [
  {tSec: 0.0, dets: [{label: 'paquete', score: 0.84, box: {x: 0.72, y: 0.5, w: 0.16, h: 0.16}}], groundTruth: [{name: 'paq-1', box: {x: 0.72, y: 0.5}}]},
  {tSec: 0.4, dets: [
    {label: 'paquete', score: 0.86, box: {x: 0.66, y: 0.5, w: 0.16, h: 0.16}},
    {label: 'paquete', score: 0.68, box: {x: 0.676, y: 0.51, w: 0.16, h: 0.16}},
  ], expectMaxTracks: 1, groundTruth: [{name: 'paq-1', box: {x: 0.66, y: 0.5}}]},
  {tSec: 1.75, dets: [{label: 'paquete', score: 0.85, box: {x: 0.50, y: 0.5, w: 0.16, h: 0.16}}], groundTruth: [{name: 'paq-1', box: {x: 0.50, y: 0.5}}]},
  {tSec: 2.2, dets: [
    {label: 'paquete', score: 0.85, box: {x: 0.47, y: 0.5, w: 0.16, h: 0.16}},
    {label: 'paquete', score: 0.83, box: {x: 0.15, y: 0.5, w: 0.16, h: 0.16}},
  ], expectDistinctMin: 2},
];

// 3) Casos difíciles de T4 (descubrimiento vs hold-out para falsas sugerencias suaves y aciertos verdaderos)
const t4DiscoveryHardCases = [
  {id: 'hc1', at: 1000, kind: 'low_margin', detectorLabel: 'taza', priorBest: 'taza', priorScore: 0.70, priorMargin: 0.76},
  {id: 'hc2', at: 2000, kind: 'low_margin', detectorLabel: 'taza', priorBest: 'taza', priorScore: 0.71, priorMargin: 0.79},
  {id: 'hc3', at: 3000, kind: 'low_margin', detectorLabel: 'taza', priorBest: 'taza', priorScore: 0.69, priorMargin: 0.82},
  {id: 'hc4', at: 4000, kind: 'low_margin', detectorLabel: 'taza', priorBest: 'taza', priorScore: 0.72, priorMargin: 0.84},
];

const t4HoldoutSamples = [
  // Falsos positivos dudosos de 'taza' en escena nueva (deben suprimirse)
  {expected: 'reject', prior: {classId: null, best: 'taza', score: 0.71, confidence: 0.72, margin: 0.85}},
  {expected: 'reject', prior: {classId: null, best: 'taza', score: 0.70, confidence: 0.71, margin: 0.82}},
  // Aciertos verdaderos fuertes y de otras clases (deben conservarse)
  {expected: 'keep', prior: {classId: 'taza', best: 'taza', score: 1.45, confidence: 0.92, margin: 1.65}},
  {expected: 'keep', prior: {classId: null, best: 'botella', score: 0.85, confidence: 0.76, margin: 1.05}},
  {expected: 'keep', prior: {classId: 'teclado', best: 'teclado', score: 1.70, confidence: 0.95, margin: 1.90}},
  // Caso límite verdadero de otra clase con margen 0,88 (evidencia el compromiso real al subir margen suave a 0,95)
  {expected: 'keep', prior: {classId: null, best: 'cuaderno', score: 0.74, confidence: 0.72, margin: 0.88}},
];

function evalT4Holdout() {
  const pol = runtimePolicy.value;
  let falseAlerts = 0;
  let trueHitsKept = 0;
  let trueHitsTotal = 0;
  for (const s of t4HoldoutSamples) {
    const pen = pol.priorClassPenalty[s.prior.best] ?? 0;
    const adj = pen === 0 ? s.prior : {...s.prior, margin: Math.max(0, s.prior.margin + pen), score: s.prior.score + pen};
    const out = priorDisplay(true, {conceptId: null}, adj, id => id, {
      softConfidence: pol.priorSoftConfidence,
      softMargin: pol.priorSoftMargin,
    });
    if (s.expected === 'reject') {
      if (out !== null) falseAlerts++;
    } else {
      trueHitsTotal++;
      if (out !== null) trueHitsKept++;
    }
  }
  return {falseAlerts, trueHitsKept, trueHitsTotal, trueHitsLost: trueHitsTotal - trueHitsKept};
}

async function main() {
  await restoreRuntimePolicy({...DEFAULT_RUNTIME_POLICY});
  sessions.value = discoverySessions;
  hardCases.value = [];
  learnings.value = [];

  // --- Medida ANTES (política por defecto) en las 2 escenas hold-out ---
  const beforeTaller = runTrackingScenario(holdoutTallerFrames);
  const beforeEntrada = runTrackingScenario(holdoutEntradaFrames);
  const beforeT4 = evalT4Holdout();

  // --- Ciclo 1: Seguimiento (Tracker) ---
  const propTrack = proposeLearningCycle([], discoverySessions, [], runtimePolicy.value);
  if (!propTrack) throw new Error('Se esperaba propuesta de estabilidad de seguimiento.');
  const recTrack = {...propTrack, id: 'exp-cyc-track', createdAt: 100, updatedAt: 100};
  learnings.value = [recTrack];
  await adoptLearningCycle(recTrack.id);

  const afterTaller = runTrackingScenario(holdoutTallerFrames);
  const afterEntrada = runTrackingScenario(holdoutEntradaFrames);

  // --- Ciclo 2: Calibración T4 (margen suave + penalización en 'taza') ---
  hardCases.value = t4DiscoveryHardCases;
  const propT4 = proposeLearningCycle(t4DiscoveryHardCases, discoverySessions, [], runtimePolicy.value);
  if (!propT4) throw new Error('Se esperaba propuesta de calibración T4.');
  const recT4 = {...propT4, id: 'exp-cyc-t4', createdAt: 200, updatedAt: 200};
  learnings.value = [...learnings.value, recT4];
  await adoptLearningCycle(recT4.id);

  const afterT4 = evalT4Holdout();

  // --- Comprobación de reversión NO destructiva: revertir Ciclo 1 debe conservar Ciclo 2 ---
  await revertLearningCycle(recTrack.id);
  const afterRevertTrackPolicy = {...runtimePolicy.value};

  console.log(JSON.stringify({
    experimento: 'ciclo_mejora_general_holdout',
    coste_usd: 0,
    sellado_tocado: false,
    ciclo_1_seguimiento: {
      titulo: propTrack.title,
      validacion: propTrack.validationReport,
      holdout_1_taller: {antes: beforeTaller, despues: afterTaller},
      holdout_2_entrada: {antes: beforeEntrada, despues: afterEntrada},
    },
    ciclo_2_calibracion_t4: {
      titulo: propT4.title,
      validacion: propT4.validationReport,
      holdout_t4: {antes: beforeT4, despues: afterT4},
    },
    rollback_no_destructivo: {
      revertido: recTrack.id,
      trackMaxAgeSec_restaurado: afterRevertTrackPolicy.trackMaxAgeSec,
      priorSoftMargin_conservado_de_ciclo_2: afterRevertTrackPolicy.priorSoftMargin,
      priorClassPenalty_conservado_de_ciclo_2: afterRevertTrackPolicy.priorClassPenalty,
    },
  }, null, 2));
}

void main();
