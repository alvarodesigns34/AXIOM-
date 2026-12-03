// Motor de aprendizaje de AXIOM 1.0. Réplica exacta del método elegido en el benchmark CORe50
// (experiments/core50_eval.py, protocolo 1.1): prototipos sobre rasgos centrados (CL2N con la media de todo
// lo enseñado más el fondo) y umbral calibrado por aceptación de positivos en validación cruzada por sesión.
// Sin dependencias: funciona en la página, en un worker y en Node (pruebas de paridad).
import {dot, normalize, subtract, type Vec} from './vec.ts';

export type Kind = 'category' | 'instance';
export interface Sample {vector: Vec; conceptId: string; group: string; negative?: boolean; kind?: Kind;
  /** Vista aumentada (espejo): entrena, pero no se usa como prueba. */ aug?: boolean; /** Momento en que se aprendió. */ at?: number}
export interface EngineConfig {
  /** 'proto': un prototipo por concepto. 'multiproto': hasta 4 (una por perspectiva). */
  method: 'proto' | 'multiproto';
  /** Aceptación objetivo de vistas nuevas de lo enseñado (0-1), por tipo de concepto. Más alta = más atrevido.
   *  Medido en CORe50 (protocolo 1.2): categorías 0,7 y objetos concretos 0,5 (rechazan mejor los parecidos). */
  accept: Record<Kind, number>;
  /** Umbral cuando aún no hay dos sesiones para calibrar. */
  fallbackThreshold: number;
  /** Un negativo enseñado descarta la respuesta si se parece a la vista más que el prototipo + este margen.
   *  0 = regla original; negativo = más estricto (descarta antes). Lo ajusta el motor de mejora. */
  negativeMargin?: number;
}

export const defaultConfig: EngineConfig = {method: 'proto', accept: {category: 0.7, instance: 0.5}, fallbackThreshold: 0.3};
export const methodId = (config: EngineConfig) => `${config.method}-call-c${Math.round(config.accept.category * 100)}-i${Math.round(config.accept.instance * 100)}` +
  (config.negativeMargin ? `-n${Math.round(config.negativeMargin * 100)}` : '');

export interface Model {
  dimension: number;
  mu: Vec;
  classes: string[];
  protos: Vec[];
  owner: number[]; // índice de clase de cada prototipo
  negatives: Vec[][]; // por clase: vistas marcadas como "esto NO es"
  negativeMargin: number;
  /** Umbral por clase (depende del tipo de concepto). */
  thresholds: number[];
  threshold: number; // umbral de las categorías (informativo)
  calibrated: boolean;
  positives: number; // puntuaciones usadas para calibrar
}

export interface Decision {
  conceptId: string | null;
  /** Mejor concepto aunque no supere el umbral (para preguntas del tipo "¿es X?"). */
  best: string | null;
  score: number;
  margin: number;
  second: string | null;
  threshold: number;
  reason: 'accepted' | 'below-threshold' | 'negative-match' | 'empty';
}

const l2 = normalize;

function center(v: Vec, mu: Vec) { return l2(subtract(l2(v), mu)); }

function meanOf(vectors: Vec[], dimension: number): Vec {
  const out = new Float32Array(dimension);
  for (const v of vectors) for (let i = 0; i < dimension; i++) out[i]! += v[i]!;
  for (let i = 0; i < dimension; i++) out[i]! /= Math.max(1, vectors.length);
  return out;
}

function sphericalKMeans(Z: Vec[], k: number): Vec[] {
  // Inicialización determinista repartida a lo largo de la secuencia enseñada, como en Python.
  let C = Array.from({length: k}, (_, j) => Z[Math.floor(j * (Z.length - 1) / Math.max(1, k - 1))]!);
  if (k === 1) C = [Z[0]!];
  for (let iter = 0; iter < 8; iter++) {
    const assign = Z.map(z => { let best = 0, bs = -Infinity; C.forEach((c, j) => { const s = dot(z, c); if (s > bs) { bs = s; best = j; } }); return best; });
    C = C.map((c, j) => { const members = Z.filter((_, i) => assign[i] === j); return members.length ? l2(meanOf(members, c.length)) : c; });
  }
  return C;
}

function fitCore(samples: Sample[], mu: Vec, config: EngineConfig, dimension: number) {
  const positives = samples.filter(s => !s.negative);
  const classes = [...new Set(positives.map(s => s.conceptId))].sort();
  const protos: Vec[] = [];
  const owner: number[] = [];
  classes.forEach((c, ci) => {
    const Z = positives.filter(s => s.conceptId === c).map(s => center(s.vector, mu));
    if (config.method === 'multiproto') {
      const k = Math.min(4, Math.max(1, Math.floor(Z.length / 3)));
      for (const p of sphericalKMeans(Z, k)) { protos.push(p); owner.push(ci); }
    } else {
      protos.push(l2(meanOf(Z, dimension))); owner.push(ci);
    }
  });
  const negatives = classes.map(c => samples.filter(s => s.negative && s.conceptId === c).map(s => center(s.vector, mu)));
  return {classes, protos, owner, negatives};
}

function classScores(core: {classes: string[]; protos: Vec[]; owner: number[]}, z: Vec) {
  const scores = new Array<number>(core.classes.length).fill(-Infinity);
  core.protos.forEach((p, i) => { const s = dot(z, p); const c = core.owner[i]!; if (s > scores[c]!) scores[c] = s; });
  return scores;
}

function quantile(values: number[], q: number) {
  // Igual que numpy.quantile (interpolación lineal).
  const sorted = [...values].sort((a, b) => a - b);
  const pos = (sorted.length - 1) * q;
  const lo = Math.floor(pos), hi = Math.ceil(pos);
  return sorted[lo]! + (sorted[hi]! - sorted[lo]!) * (pos - lo);
}

export function train(samples: Sample[], background: Vec[], config: EngineConfig = defaultConfig): Model {
  const dimension = samples[0]?.vector.length ?? background[0]?.length ?? 0;
  const usable = samples.filter(s => s.vector.length === dimension);
  const mu = meanOf([...usable.map(s => l2(s.vector)), ...background.map(l2)], dimension);
  const core = fitCore(usable, mu, config, dimension);
  // Calibración: cada sesión de captura se puntúa con un modelo que no la ha visto.
  const pos: number[] = [];
  const posKind: Kind[] = [];
  const positives = usable.filter(s => !s.negative);
  const groups = [...new Set(positives.map(s => s.group))];
  for (const group of groups) {
    const rest = usable.filter(s => s.group !== group);
    const restCore = fitCore(rest, mu, config, dimension);
    if (restCore.classes.length < core.classes.length) continue; // algún concepto solo existe en esta sesión
    for (const s of positives.filter(s => s.group === group)) {
      const scores = classScores(restCore, center(s.vector, mu));
      pos.push(scores[restCore.classes.indexOf(s.conceptId)]!);
      posKind.push(s.kind ?? 'category');
    }
  }
  const calibrated = pos.length >= 2;
  const kindOf = new Map(positives.map(s => [s.conceptId, s.kind ?? 'category' as Kind]));
  const thresholdFor = (kind: Kind) => {
    if (!calibrated) return config.fallbackThreshold;
    const own = pos.filter((_, i) => posKind[i] === kind);
    // Con pocos datos de ese tipo se usa la distribución de todos los positivos con su objetivo de aceptación.
    return quantile(own.length >= 4 ? own : pos, 1 - config.accept[kind]);
  };
  const byKind = {category: thresholdFor('category'), instance: thresholdFor('instance')};
  const thresholds = core.classes.map(c => byKind[kindOf.get(c) ?? 'category']);
  return {dimension, mu, ...core, thresholds, threshold: byKind.category, calibrated, positives: pos.length, negativeMargin: config.negativeMargin ?? 0};
}

export function classify(model: Model, vector: Vec): Decision {
  if (!model.classes.length || vector.length !== model.dimension)
    return {conceptId: null, best: null, score: 0, margin: 0, second: null, threshold: model.threshold, reason: 'empty'};
  const thresholdOf = (i: number) => model.thresholds[i] ?? model.threshold;
  const z = center(vector, model.mu);
  const scores = classScores(model, z);
  const order = scores.map((s, i) => [s, i] as const).sort((a, b) => b[0] - a[0]);
  const [score, bi] = order[0]!;
  const second = order[1];
  const best = model.classes[bi]!;
  const margin = second ? score - second[0] : score;
  const base = {best, score, margin, second: second ? model.classes[second[1]]! : null, threshold: thresholdOf(bi)};
  // Un negativo enseñado más parecido a la vista que el propio concepto descarta la respuesta.
  const negativeHit = model.negatives[bi]!.some(n => dot(z, n) > score + model.negativeMargin);
  if (negativeHit) return {...base, conceptId: null, reason: 'negative-match'};
  if (score < thresholdOf(bi)) return {...base, conceptId: null, reason: 'below-threshold'};
  return {...base, conceptId: best, reason: 'accepted'};
}

export interface HeldOut {
  correct: number; total: number; wrong: number; abstained: number;
  backgroundRejected: number; backgroundTotal: number;
  perConcept: {conceptId: string; correct: number; total: number}[];
  confusions: {expected: string; predicted: string; count: number}[];
  groups: number;
}

/** Evaluación honesta: cada sesión de captura se reconoce con lo aprendido en las demás. */
export function evaluate(samples: Sample[], background: Vec[], config: EngineConfig = defaultConfig, backgroundTest: Vec[] = []): HeldOut {
  const positives = samples.filter(s => !s.negative);
  const groups = [...new Set(positives.map(s => s.group))];
  const per = new Map<string, {correct: number; total: number}>();
  const conf = new Map<string, number>();
  let correct = 0, total = 0, wrong = 0, abstained = 0;
  for (const group of groups) {
    const rest = samples.filter(s => s.group !== group);
    const test = positives.filter(s => s.group === group);
    const known = new Set(rest.filter(s => !s.negative).map(s => s.conceptId));
    const model = train(rest, background, config);
    for (const s of test) {
      if (!known.has(s.conceptId)) continue; // sin otras sesiones de ese concepto no hay nada que evaluar
      const d = classify(model, s.vector);
      const entry = per.get(s.conceptId) ?? {correct: 0, total: 0};
      entry.total++; total++;
      if (d.conceptId === s.conceptId) { entry.correct++; correct++; }
      else if (d.conceptId === null) abstained++;
      else { wrong++; const key = s.conceptId + '\u0000' + d.conceptId; conf.set(key, (conf.get(key) ?? 0) + 1); }
      per.set(s.conceptId, entry);
    }
  }
  let backgroundRejected = 0;
  if (backgroundTest.length) {
    const model = train(samples, background, config);
    backgroundRejected = backgroundTest.filter(v => classify(model, v).conceptId === null).length;
  }
  return {correct, total, wrong, abstained, backgroundRejected, backgroundTotal: backgroundTest.length, groups: groups.length,
    perConcept: [...per].map(([conceptId, v]) => ({conceptId, ...v})),
    confusions: [...conf].map(([k, count]) => { const [expected, predicted] = k.split('\u0000') as [string, string]; return {expected, predicted, count}; })
      .sort((a, b) => b.count - a.count)};
}
