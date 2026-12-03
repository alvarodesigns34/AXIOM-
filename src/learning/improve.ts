// Motor de mejora controlada. AXIOM puede cambiar SOLO su política de decisión (aceptación por tipo, método de
// prototipos y peso de los ejemplos «no es»), dentro de un espacio acotado y declarado aquí. Nunca toca código,
// permisos, seguridad ni gasto.
//
// Ciclo: diagnosticar errores → generar candidatos limitados → evaluarlos con datos que el modelo no ha visto
// (validación por sesiones y repetición cronológica de experiencias) solo en la partición de SELECCIÓN →
// adoptar si mejora de forma consistente sin olvidar conceptos ni aceptar más desconocidos → vigilar con datos
// posteriores y volver atrás si empeora. La partición de AUDITORÍA nunca decide nada: solo se informa.
import type {Vec} from './vec.ts';
import {train, classify, type EngineConfig, type Kind, type Sample, type Model} from './engine.ts';

export interface Experience {vector: Vec; truth: string | null; group: string; at: number}
export interface AssessData {
  samples: Sample[];
  experiences: Experience[];
  /** Vectores para centrar (se distribuyen con la app). */
  background: Vec[];
  /** Objetos ajenos para medir el rechazo (fondo reservado, nunca usado para centrar). */
  unknowns: Vec[];
}
export interface Item {key: string; known: boolean; ok: boolean; concept: string | null; kind: Kind}
export interface Assessment {items: Item[]; knownAcc: number; unknownRej: number; utility: number; known: number; unknown: number}

export type Split = 'select' | 'audit';
/** Partición estable por sesión de captura: una de cada cuatro sesiones queda para auditoría. */
export function splitOf(group: string): Split {
  let h = 2166136261;
  for (let i = 0; i < group.length; i++) { h ^= group.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0) % 4 === 0 ? 'audit' : 'select';
}

export const rules = {
  /** Datos mínimos de la partición de selección para considerar un cambio. */
  minItems: 24,
  /** Mejora mínima de la utilidad (media de reconocimiento de lo conocido y rechazo de lo desconocido). */
  minGain: 0.02,
  /** Probabilidad de mejora (remuestreo emparejado) exigida. */
  minConfidence: 0.95,
  /** Pérdida máxima permitida en el rechazo de desconocidos. */
  maxRejectionDrop: 0.03,
  /** Un concepto con al menos 4 pruebas no puede perder más de esto (olvido). */
  maxConceptDrop: 0.25,
  /** Datos nuevos necesarios tras adoptar antes de juzgar si hay que volver atrás. */
  monitorItems: 16,
  rollbackGain: 0.03,
  /** Límite de experiencias repetidas por evaluación (coste en el iPhone). */
  maxExperiences: 160,
  bootstrap: 400
};

/** Espacio de búsqueda declarado. Cualquier política fuera de él se rechaza. */
export const space = {accept: [0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9], method: ['proto', 'multiproto'] as const, negativeMargin: [-0.05, 0, 0.05]};

export function inSpace(c: EngineConfig) {
  const near = (v: number, list: number[]) => list.some(x => Math.abs(x - v) < 1e-9);
  return near(c.accept.category, space.accept) && near(c.accept.instance, space.accept) && (space.method as readonly string[]).includes(c.method) &&
    near(c.negativeMargin ?? 0, space.negativeMargin) && c.fallbackThreshold >= 0.2 && c.fallbackThreshold <= 0.5;
}

/** Evalúa una política. Mismo orden de pruebas para cualquier política: permite comparaciones emparejadas. */
export function assess(config: EngineConfig, data: AssessData, split: Split | 'all', parts = {sessions: true, experiences: true, unknowns: true}): Assessment {
  const items: Item[] = [];
  const take = (group: string) => split === 'all' || splitOf(group) === split;
  const kindOf = new Map(data.samples.map(s => [s.conceptId, s.kind ?? 'category' as Kind]));
  // 1. Validación por sesiones: cada sesión elegida se reconoce con lo aprendido en las demás.
  const groups = parts.sessions ? [...new Set(data.samples.filter(s => !s.negative && !s.aug).map(s => s.group))].filter(take).sort() : [];
  for (const g of groups) {
    const rest = data.samples.filter(s => s.group !== g);
    const known = new Set(rest.filter(s => !s.negative).map(s => s.conceptId));
    const tests = data.samples.filter(s => s.group === g && !s.negative && !s.aug && known.has(s.conceptId));
    if (!tests.length) continue;
    const model = train(rest, data.background, config);
    tests.forEach((s, i) => items.push({key: 'l' + g + i, known: true, ok: classify(model, s.vector).conceptId === s.conceptId, concept: s.conceptId, kind: s.kind ?? 'category'}));
  }
  // 2. Experiencias en orden cronológico: cada una se decide con lo aprendido ANTES y en OTRAS sesiones.
  const exps = data.experiences.filter(e => parts.experiences && take(e.group)).sort((a, b) => a.at - b.at).slice(-rules.maxExperiences);
  const cache = new Map<string, Model>();
  for (const [i, e] of exps.entries()) {
    const rest = data.samples.filter(s => (s.at ?? 0) < e.at && s.group !== e.group);
    const key = rest.length + '|' + e.group;
    let model = cache.get(key);
    if (!model) { model = train(rest, data.background, config); cache.set(key, model); }
    if (e.truth !== null && !model.classes.includes(e.truth)) continue; // aún no se había enseñado: no es medible
    const d = classify(model, e.vector).conceptId;
    items.push({key: 'e' + i, known: e.truth !== null, ok: d === e.truth, concept: e.truth, kind: e.truth ? kindOf.get(e.truth) ?? 'category' : 'category'});
  }
  // 3. Objetos ajenos reservados (uno de cada cuatro para auditoría).
  if (parts.unknowns && data.unknowns.length && data.samples.length) {
    const model = train(data.samples, data.background, config);
    data.unknowns.forEach((u, i) => {
      if (split !== 'all' && (i % 4 === 0) !== (split === 'audit')) return;
      items.push({key: 'u' + i, known: false, ok: classify(model, u).conceptId === null, concept: null, kind: 'category'});
    });
  }
  return summarize(items);
}

export function summarize(items: Item[]): Assessment {
  const k = items.filter(i => i.known), u = items.filter(i => !i.known);
  const rate = (list: Item[]) => list.filter(i => i.ok).length / list.length;
  const knownAcc = k.length ? rate(k) : 0;
  // Protocolo 2.1: los objetos ajenos NUEVOS (sondas «u») pesan la mitad del rechazo. Los desconocidos que el
  // usuario ya marcó se aprenden como negativos y son fáciles; optimizar solo con ellos empeoraba el rechazo de
  // objetos nunca vistos (visto en la prueba final 2.0, semilla 1).
  const probes = u.filter(i => i.key.startsWith('u')), seen = u.filter(i => !i.key.startsWith('u'));
  const unknownRej = probes.length && seen.length ? (rate(probes) + rate(seen)) / 2 : u.length ? rate(u) : 0;
  const utility = k.length && u.length ? (knownAcc + unknownRej) / 2 : k.length ? knownAcc : unknownRej;
  return {items, knownAcc, unknownRej, utility, known: k.length, unknown: u.length};
}

const probeRejection = (a: Assessment) => { const p = a.items.filter(i => i.key.startsWith('u')); return p.length ? p.filter(i => i.ok).length / p.length : null; };

export interface Diagnosis {falseUnknown: Record<Kind, number>; known: Record<Kind, number>; falsePositive: number; unknown: number; confusion: number}

/** Patrones de error de la política actual (a partir de sus propias pruebas de selección). */
export function diagnose(a: Assessment, data: AssessData, config: EngineConfig): Diagnosis {
  const d: Diagnosis = {falseUnknown: {category: 0, instance: 0}, known: {category: 0, instance: 0}, falsePositive: 0, unknown: 0, confusion: 0};
  for (const i of a.items) {
    if (i.known) { d.known[i.kind]++; if (!i.ok) d.falseUnknown[i.kind]++; }
    else { d.unknown++; if (!i.ok) d.falsePositive++; }
  }
  // Separar «no lo reconoció» de «lo confundió» requiere la decisión concreta: se recalcula sobre las experiencias.
  const model = data.samples.length ? train(data.samples, data.background, config) : null;
  if (model) for (const e of data.experiences) if (e.truth) { const c = classify(model, e.vector).conceptId; if (c && c !== e.truth) d.confusion++; }
  return d;
}

export interface Candidate {config: EngineConfig; reason: string}
const step = (v: number, delta: number) => Math.round(Math.min(0.9, Math.max(0.3, v + delta)) * 10) / 10;

/** Actualizaciones candidatas derivadas de los errores observados (no una búsqueda a ciegas). */
export function propose(config: EngineConfig, d: Diagnosis): Candidate[] {
  const out: Candidate[] = [];
  const add = (c: EngineConfig, reason: string) => {
    if (!inSpace(c) || JSON.stringify(c) === JSON.stringify(config) || out.some(o => JSON.stringify(o.config) === JSON.stringify(c))) return;
    out.push({config: c, reason});
  };
  const fpRate = d.unknown ? d.falsePositive / d.unknown : 0;
  for (const kind of ['category', 'instance'] as const) {
    if (!d.known[kind]) continue;
    const fu = d.falseUnknown[kind] / d.known[kind];
    // Rechaza demasiado lo conocido y acepta poco lo desconocido: puede ser más atrevido con este tipo.
    if (fu > fpRate) add({...config, accept: {...config.accept, [kind]: step(config.accept[kind], 0.1)}}, `Rechaza el ${Math.round(fu * 100)} % de lo conocido (${kind === 'category' ? 'categorías' : 'objetos'}): aceptar más`);
    // Acepta desconocidos: más prudente.
    if (fpRate > 0.05) add({...config, accept: {...config.accept, [kind]: step(config.accept[kind], -0.1)}}, `Acepta el ${Math.round(fpRate * 100)} % de lo desconocido: ser más prudente con ${kind === 'category' ? 'categorías' : 'objetos'}`);
  }
  if (d.confusion > 0) {
    add({...config, method: config.method === 'proto' ? 'multiproto' : 'proto'}, `${d.confusion} confusiones entre conceptos: ${config.method === 'proto' ? 'varios prototipos por concepto (una por perspectiva)' : 'un prototipo por concepto'}`);
    add({...config, negativeMargin: Math.max(-0.05, (config.negativeMargin ?? 0) - 0.05)}, 'Confusiones: dar más peso a los ejemplos «no es»');
  }
  if ((config.negativeMargin ?? 0) < 0 && d.falseUnknown.category + d.falseUnknown.instance > d.confusion)
    add({...config, negativeMargin: Math.min(0.05, (config.negativeMargin ?? 0) + 0.05)}, 'Los ejemplos «no es» descartan demasiado: suavizarlos');
  return out.slice(0, 6);
}

export interface Comparison {gain: number; confidence: number; rejectionDrop: number; forgotten: string[]; adopt: boolean; reasons: string[]}

/** Remuestreo emparejado sobre las mismas pruebas: probabilidad de que el candidato sea mejor. */
export function compare(current: Assessment, candidate: Assessment, seed = 1, minItems = rules.minItems): Comparison {
  const gain = candidate.utility - current.utility;
  let rnd = seed >>> 0 || 1;
  const rand = () => { rnd ^= rnd << 13; rnd ^= rnd >>> 17; rnd ^= rnd << 5; return (rnd >>> 0) / 4294967296; };
  const pair = current.items.map((it, i) => [it, candidate.items[i]!] as const).filter(([a, b]) => a.key === b.key);
  const known = pair.filter(([a]) => a.known), unknown = pair.filter(([a]) => !a.known);
  let better = 0;
  for (let b = 0; b < rules.bootstrap; b++) {
    const sample = (list: typeof pair) => { let ca = 0, cb = 0; for (let i = 0; i < list.length; i++) { const [x, y] = list[Math.floor(rand() * list.length)]!; ca += +x.ok; cb += +y.ok; } return [ca / Math.max(1, list.length), cb / Math.max(1, list.length)]; };
    const [ka, kb] = sample(known);
    // Mismo peso que en summarize(): sondas nuevas y desconocidos ya vistos, por separado.
    const probesU = unknown.filter(([a]) => a.key.startsWith('u')), seenU = unknown.filter(([a]) => !a.key.startsWith('u'));
    let ua: number, ub: number;
    if (probesU.length && seenU.length) { const [pa, pb] = sample(probesU), [sa, sb] = sample(seenU); ua = (pa! + sa!) / 2; ub = (pb! + sb!) / 2; }
    else [ua, ub] = sample(unknown) as [number, number];
    const ua_ = known.length && unknown.length ? (ka! + ua) / 2 : known.length ? ka! : ua;
    const ub_ = known.length && unknown.length ? (kb! + ub) / 2 : known.length ? kb! : ub;
    if (ub_ > ua_) better++;
  }
  const confidence = better / rules.bootstrap;
  const pc = probeRejection(current), pd = probeRejection(candidate);
  // La caída de rechazo cuenta tanto en general como en los objetos ajenos nuevos por separado.
  const rejectionDrop = Math.max(current.unknown ? current.unknownRej - candidate.unknownRej : 0, pc !== null && pd !== null ? pc - pd : 0);
  // Olvido: ningún concepto bien medido puede empeorar mucho.
  const per = (a: Assessment) => { const m = new Map<string, [number, number]>(); for (const it of a.items) if (it.known && it.concept) { const e = m.get(it.concept) ?? [0, 0]; e[0] += +it.ok; e[1]++; m.set(it.concept, e); } return m; };
  const pa = per(current), pb = per(candidate);
  const forgotten = [...pa].filter(([c, [ok, n]]) => n >= 4 && ok / n - (pb.get(c)?.[0] ?? 0) / n > rules.maxConceptDrop).map(([c]) => c);
  const reasons: string[] = [];
  if (pair.length < minItems) reasons.push(`Pocos datos para decidir (${pair.length} de ${minItems})`);
  if (gain < rules.minGain) reasons.push(`Mejora insuficiente (${(gain * 100).toFixed(1)} puntos; se exigen ${rules.minGain * 100})`);
  if (confidence < rules.minConfidence) reasons.push(`Mejora poco consistente (${Math.round(confidence * 100)} % de los remuestreos)`);
  if (rejectionDrop > rules.maxRejectionDrop) reasons.push(`Aceptaría más objetos desconocidos (−${Math.round(rejectionDrop * 100)} puntos de rechazo)`);
  if (forgotten.length) reasons.push(`Olvidaría ${forgotten.length} concepto(s)`);
  return {gain, confidence, rejectionDrop, forgotten, adopt: !reasons.length, reasons};
}

export interface Attempt {at: number; from: EngineConfig; candidates: {config: EngineConfig; reason: string; select: number; comparison: Comparison}[];
  chosen: number | null; baseline: {select: number; audit: number | null}; audit: number | null}

/** Un ciclo de mejora. Devuelve la nueva política (o null) y el registro completo del intento. */
export function improve(config: EngineConfig, data: AssessData, at = Date.now()): {next: EngineConfig | null; attempt: Attempt} {
  const base = assess(config, data, 'select');
  const diag = diagnose(base, data, config);
  const cands = propose(config, diag).map(c => {
    const a = assess(c.config, data, 'select');
    return {...c, select: a.utility, comparison: compare(base, a)};
  });
  const ranked = cands.map((c, i) => [c, i] as const).filter(([c]) => c.comparison.adopt).sort((a, b) => b[0].select - a[0].select);
  const chosen = ranked[0]?.[1] ?? null;
  const auditBase = assess(config, data, 'audit');
  const audit = chosen !== null ? assess(cands[chosen]!.config, data, 'audit') : null;
  return {next: chosen !== null ? cands[chosen]!.config : null,
    attempt: {at, from: config, candidates: cands, chosen, baseline: {select: base.utility, audit: auditBase.items.length ? auditBase.utility : null},
      audit: audit && audit.items.length ? audit.utility : null}};
}

/** Tras adoptar: con datos POSTERIORES (nunca usados para elegir), ¿la política anterior lo habría hecho mejor? */
export function monitor(current: EngineConfig, previous: EngineConfig, data: AssessData, since: number) {
  // Solo cuentan las experiencias posteriores: la validación por sesiones ya se usó para elegir.
  const later: AssessData = {...data, experiences: data.experiences.filter(e => e.at > since)};
  const only = {sessions: false, experiences: true, unknowns: false};
  const cur = assess(current, later, 'all', only), prev = assess(previous, later, 'all', only);
  const c = compare(cur, prev, 7, rules.monitorItems);
  const rollback = cur.items.length >= rules.monitorItems && prev.utility - cur.utility >= rules.rollbackGain && c.confidence >= 0.9;
  return {rollback, items: cur.items.length, current: cur.utility, previous: prev.utility};
}
