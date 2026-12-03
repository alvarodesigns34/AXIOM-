// Conocimiento de AXIOM: conceptos, ejemplos, hechos y versiones, con guía automática de aprendizaje.
// Todo cambio pasa por aquí para que la memoria local, la cola de sincronización y el modelo estén de acuerdo.
import {computed, signal} from '@preact/signals';
import type {Concept, ConceptKind, Evaluation, Example, ExperienceRecord, Fact, FactStatus, FeedbackVerdict, KnowledgeVersion, PolicyEvent, Provenance, RelationKind} from '../core/types.ts';
import {all, put, journal} from './db.ts';
import {decode, encode, dot, normalize, type Vec} from '../learning/vec.ts';
import {train, classify, evaluate, defaultConfig, methodId, type Decision, type Sample, type Model, type HeldOut, type EngineConfig} from '../learning/engine.ts';
import {planFeedback, feedbackTuning, type FeedbackPlan} from '../learning/feedback.ts';
import {improve, monitor, inSpace, assess, type AssessData} from '../learning/improve.ts';

export const extractor = 'dinov2s-q8-cls-v1';
export const flipKey = extractor + '-flip';
/** Dos vistas más parecidas que esto aportan casi lo mismo (en CORe50, dos vistas distintas de la misma
 *  sesión tienen mediana 0,74 y percentil 95 de 0,89). */
export const redundantAbove = 0.93;
export const limits = {concepts: 300, examplesPerConcept: 60, facts: 2000, nameLength: 60};

export const concepts = signal<Concept[]>([]);
export const examples = signal<Example[]>([]);
export const facts = signal<Fact[]>([]);
export const versions = signal<KnowledgeVersion[]>([]);
export const experiences = signal<ExperienceRecord[]>([]);
export const evaluations = signal<Evaluation[]>([]);
export const policyEvents = signal<PolicyEvent[]>([]);
export const loaded = signal(false);

const live = <T extends {deleted?: boolean}>(list: T[]) => list.filter(item => !item.deleted);
export const liveConcepts = computed(() => live(concepts.value).sort((a, b) => a.name.localeCompare(b.name, 'es')));
export const liveExamples = computed(() => live(examples.value));

let background: Vec[] = [];
export async function loadBackground(base = document.baseURI) {
  try {
    const response = await fetch(new URL('models/background-dinov2s-cls.bin', base));
    const buffer = await response.arrayBuffer();
    const dim = 384;
    const data = new Float32Array(buffer);
    background = Array.from({length: data.length / dim}, (_, i) => data.slice(i * dim, (i + 1) * dim));
  } catch {
    background = []; // sin fondo el motor centra solo con lo enseñado
  }
}

export async function load() {
  const [c, e, f, v, x, p, ev] = await Promise.all([all('concepts'), all('examples'), all('facts'), all('versions'), all('experiences'), all('policies'), all('evaluations')]);
  evaluations.value = ev.sort((a, b) => a.at - b.at);
  const latest = evaluations.value.at(-1);
  // La última evaluación guardada alimenta la guía por concepto también tras recargar.
  if (latest && !lastEvaluation) lastEvaluation = {correct: latest.heldOutCorrect, total: latest.heldOutTotal, wrong: 0, abstained: 0, backgroundRejected: latest.backgroundRejected,
    backgroundTotal: latest.backgroundTotal, perConcept: latest.perConcept, confusions: latest.confusions, groups: 0};
  concepts.value = c; examples.value = e; facts.value = f; versions.value = v.sort((a, b) => b.at - a.at);
  experiences.value = x.sort((a, b) => a.at - b.at); policyEvents.value = p.sort((a, b) => a.at - b.at);
  invalidate();
  loaded.value = true;
}

/** Recarga tras cambios llegados por sincronización. */
export const reload = load;

const now = () => Date.now();
const newId = (prefix: string) => prefix + ':' + crypto.randomUUID();

function cleanName(name: string) {
  const value = name.normalize('NFC').replace(/[\u0000-\u001f\u007f]/g, '').replace(/\s+/g, ' ').trim();
  if (!value || value.length > limits.nameLength) throw new Error('El nombre debe tener entre 1 y ' + limits.nameLength + ' caracteres.');
  return value;
}

export function findConcept(name: string) {
  const key = name.trim().toLocaleLowerCase('es');
  return liveConcepts.value.find(c => c.name.toLocaleLowerCase('es') === key);
}

export function conceptName(id: string | null | undefined) {
  return concepts.value.find(c => c.id === id)?.name ?? null;
}

async function saveConcepts(list: Concept[]) {
  await put('concepts', list);
  const ids = new Set(list.map(c => c.id));
  concepts.value = [...concepts.value.filter(c => !ids.has(c.id)), ...list];
}
async function saveExamples(list: Example[]) {
  await put('examples', list);
  const ids = new Set(list.map(e => e.id));
  examples.value = [...examples.value.filter(e => !ids.has(e.id)), ...list];
}
async function saveFacts(list: Fact[]) {
  await put('facts', list);
  const ids = new Set(list.map(f => f.id));
  facts.value = [...facts.value.filter(f => !ids.has(f.id)), ...list];
}

export async function ensureConcept(name: string, kind: ConceptKind, parentId: string | null = null): Promise<Concept> {
  const existing = findConcept(name);
  if (existing) return existing;
  if (liveConcepts.value.length >= limits.concepts) throw new Error('Has alcanzado el máximo de ' + limits.concepts + ' conceptos.');
  const concept: Concept = {id: newId('c'), name: cleanName(name), kind, parentId, createdAt: now(), updatedAt: now()};
  await saveConcepts([concept]);
  return concept;
}

export async function renameConcept(id: string, name: string) {
  const concept = concepts.value.find(c => c.id === id);
  if (!concept) return;
  const clash = findConcept(name);
  if (clash && clash.id !== id) throw new Error('Ya existe un concepto con ese nombre. Usa "fusionar" si son lo mismo.');
  await saveConcepts([{...concept, name: cleanName(name), updatedAt: now()}]);
}

/** Fusiona dos conceptos que el usuario declara iguales: los ejemplos y hechos pasan al destino. */
export async function mergeConcepts(fromId: string, intoId: string) {
  if (fromId === intoId) return;
  await snapshot('Antes de fusionar conceptos');
  await saveExamples(liveExamples.value.filter(e => e.conceptId === fromId).map(e => ({...e, conceptId: intoId})));
  await saveFacts(live(facts.value).filter(f => f.subject === fromId).map(f => ({...f, subject: intoId, updatedAt: now()})));
  await deleteConcept(fromId, false);
}

export async function deleteConcept(id: string, withSnapshot = true) {
  const concept = concepts.value.find(c => c.id === id);
  if (!concept) return;
  if (withSnapshot) await snapshot('Antes de borrar «' + concept.name + '»');
  await saveExamples(liveExamples.value.filter(e => e.conceptId === id).map(e => ({...e, deleted: true})));
  await saveFacts(live(facts.value).filter(f => f.subject === id).map(f => ({...f, deleted: true, updatedAt: now()})));
  await saveConcepts([{...concept, deleted: true, updatedAt: now()}]);
}

export async function deleteExample(id: string) {
  const example = examples.value.find(e => e.id === id);
  if (example) await saveExamples([{...example, deleted: true}]);
}

// ---------------- enseñar ----------------

export interface TeachView {vector: Vec; flipped?: Vec; thumb?: string}
export interface TeachResult {
  added: number;
  redundant: number;
  concept: Concept;
  /** Otros conceptos con los que estas vistas se confunden (posible contradicción o caso difícil). */
  conflicts: {conceptId: string; name: string; similarity: number}[];
  advice: string[];
}

function vectorOf(example: Example, key = extractor) {
  const text = example.vectors[key];
  return text ? decode(text) : undefined;
}

/**
 * Añade vistas verificadas por el usuario. Descarta vistas casi idénticas a otras del mismo concepto,
 * avisa si se parecen más a otro concepto y crea un punto de restauración cada cierto número de cambios.
 */
export async function teach(name: string, kind: ConceptKind, views: TeachView[], options: {group: string; negative?: boolean; source?: Provenance; parentId?: string | null}): Promise<TeachResult> {
  const concept = await ensureConcept(name, kind, options.parentId ?? null);
  const own = liveExamples.value.filter(e => e.conceptId === concept.id && Boolean(e.negative) === Boolean(options.negative));
  const ownVectors = own.map(e => vectorOf(e)).filter((v): v is Vec => Boolean(v)).map(normalize);
  const room = limits.examplesPerConcept - own.length;
  const fresh: Example[] = [];
  let redundant = 0;
  for (const view of views) {
    const v = normalize(view.vector);
    if ([...ownVectors].some(o => dot(o, v) >= redundantAbove)) { redundant++; continue; }
    if (fresh.length >= room) break;
    ownVectors.push(v);
    const vectors: Record<string, string> = {[extractor]: encode(view.vector)};
    if (view.flipped) vectors[flipKey] = encode(view.flipped);
    fresh.push({id: newId('e'), conceptId: concept.id, group: options.group, source: options.source ?? 'user', createdAt: now(), vectors,
      ...(options.negative ? {negative: true} : {}), ...(view.thumb ? {thumb: view.thumb} : {})});
  }
  // Contradicciones: vistas nuevas que el modelo actual atribuye con seguridad a OTRO concepto.
  const conflicts = new Map<string, number>();
  if (!options.negative && fresh.length) {
    const model = currentModel();
    for (const view of views) {
      const d = classify(model, view.vector);
      if (d.conceptId && d.conceptId !== concept.id) conflicts.set(d.conceptId, Math.max(conflicts.get(d.conceptId) ?? 0, d.score));
    }
  }
  await saveExamples(fresh);
  await journal({kind: 'teach', conceptId: concept.id, detail: {added: fresh.length, redundant, negative: Boolean(options.negative)}});
  invalidate();
  await maybeSnapshot();
  const result: TeachResult = {added: fresh.length, redundant, concept, advice: [],
    conflicts: [...conflicts].map(([id, similarity]) => ({conceptId: id, name: conceptName(id) ?? '?', similarity}))};
  result.advice = coverage(concept.id).advice;
  if (result.conflicts.length) result.advice.unshift('Estas vistas se parecen mucho a «' + result.conflicts[0]!.name +
    '». Si son cosas distintas, enseña también vistas de «' + result.conflicts[0]!.name + '» y marca como «no es» las que se confunden.');
  if (fresh.length >= room) result.advice.push('Este concepto ya tiene el máximo de vistas: borra las peores antes de añadir más.');
  return result;
}

// ---------------- modelo ----------------

let cache: {key: string; model: Model} | undefined;
export const modelVersion = signal(0);
function invalidate() { cache = undefined; modelVersion.value++; }

export function samples(): Sample[] {
  const out: Sample[] = [];
  const kinds = new Map(liveConcepts.value.map(c => [c.id, c.kind]));
  for (const e of liveExamples.value) {
    const kind = kinds.get(e.conceptId);
    if (!kind) continue;
    const v = vectorOf(e);
    if (!v || v.length !== 384) continue;
    out.push({vector: v, conceptId: e.conceptId, group: e.group, kind, at: e.createdAt, ...(e.negative ? {negative: true} : {})});
    const f = vectorOf(e, flipKey);
    if (f && !e.negative) out.push({vector: f, conceptId: e.conceptId, group: e.group, kind, at: e.createdAt, aug: true});
  }
  return out;
}

/** Política de decisión vigente: la última adoptada por el motor de mejora (o restaurada), o la de fábrica. */
export const policy = computed<EngineConfig>(() => {
  const last = live(policyEvents.value).filter(e => e.kind !== 'rejected' && e.kind !== 'proposed').at(-1);
  return last && inSpace(last.config) ? last.config : defaultConfig;
});
export const policyId = () => methodId(policy.value);

export function currentModel(): Model {
  const key = modelVersion.value + '|' + policyId();
  if (cache?.key === key) return cache.model;
  const model = train(samples(), background, policy.value);
  cache = {key, model};
  return model;
}

export function recognize(vector: Vec): Decision & {name: string | null; bestName: string | null} {
  const d = classify(currentModel(), vector);
  return {...d, name: conceptName(d.conceptId), bestName: conceptName(d.best)};
}

// ---------------- guía de aprendizaje ----------------

export interface Coverage {conceptId: string; views: number; sessions: number; negatives: number; needsMigration: number;
  heldOut?: {correct: number; total: number}; status: 'empty' | 'weak' | 'fair' | 'good'; advice: string[]}

let lastEvaluation: HeldOut | undefined;

export function coverage(conceptId: string): Coverage {
  const list = liveExamples.value.filter(e => e.conceptId === conceptId);
  const positives = list.filter(e => !e.negative);
  const usable = positives.filter(e => e.vectors[extractor]);
  const sessions = new Set(usable.map(e => e.group)).size;
  const negatives = list.filter(e => e.negative).length;
  const needsMigration = positives.length - usable.length;
  const held = lastEvaluation?.perConcept.find(p => p.conceptId === conceptId);
  const advice: string[] = [];
  if (!usable.length) advice.push('Aún no tiene vistas utilizables: enséñalo con la cámara.');
  else if (usable.length < 5) advice.push('Con ' + usable.length + (usable.length === 1 ? ' vista' : ' vistas') + ' reconocerá poco: enseña al menos 5 desde ángulos distintos.');
  if (usable.length && sessions < 2) advice.push('Todas las vistas son de la misma sesión: enséñalo otro día, con otra luz o en otro sitio. Así AXIOM puede medir si de verdad lo reconoce.');
  if (held && held.total >= 3 && held.correct / held.total < 0.7) advice.push('En la última evaluación solo reconoció ' + held.correct + ' de ' + held.total + ' vistas nuevas: necesita más variedad.');
  if (needsMigration) advice.push(needsMigration + (needsMigration === 1 ? ' vista antigua no tiene recorte guardado y no sirve' : ' vistas antiguas no tienen recorte guardado y no sirven') + ' para el motor nuevo: vuelve a enseñarlas.');
  const confused = lastEvaluation?.confusions.filter(c => c.expected === conceptId)[0];
  if (confused) advice.push('Se confunde con «' + (conceptName(confused.predicted) ?? '?') + '»: enseña vistas que los distingan o márcalas como «no es».');
  const status: Coverage['status'] = !usable.length ? 'empty' : usable.length < 5 || sessions < 2 ? 'weak'
    : held && held.total >= 3 && held.correct / held.total < 0.8 ? 'fair' : 'good';
  return {conceptId, views: usable.length, sessions, negatives, needsMigration, status, advice,
    ...(held ? {heldOut: {correct: held.correct, total: held.total}} : {})};
}

/** Evaluación honesta de toda la memoria (cada sesión se reconoce con lo aprendido en las demás). */
export async function runEvaluation() {
  const s = samples();
  const result = evaluate(s, background, policy.value);
  lastEvaluation = result;
  const evaluation = {id: newId('v'), at: now(), extractor, method: methodId(policy.value), knowledgeHash: hashKnowledge(),
    concepts: new Set(s.map(x => x.conceptId)).size, examples: liveExamples.value.length,
    heldOutCorrect: result.correct, heldOutTotal: result.total, backgroundRejected: result.backgroundRejected, backgroundTotal: result.backgroundTotal,
    perConcept: result.perConcept, confusions: result.confusions.slice(0, 20)};
  await put('evaluations', [evaluation]);
  evaluations.value = [...evaluations.value, evaluation];
  await journal({kind: 'evaluation', detail: {correct: result.correct, total: result.total, wrong: result.wrong, abstained: result.abstained}});
  modelVersion.value++;
  return {...evaluation, wrong: result.wrong, abstained: result.abstained, groups: result.groups};
}

function hashKnowledge() {
  let h = 2166136261;
  for (const e of liveExamples.value.map(e => e.id).sort()) for (let i = 0; i < e.length; i++) { h ^= e.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0).toString(16);
}

// ---------------- hechos (memoria semántica) ----------------

export async function addFact(subject: string, relation: RelationKind, object: string, status: FactStatus, source: Provenance, evidence?: string) {
  const text = object.replace(/[\u0000-\u001f\u007f]/g, '').trim().slice(0, 120);
  if (!text) return null;
  const same = live(facts.value).find(f => f.subject === subject && f.relation === relation && f.object.toLocaleLowerCase('es') === text.toLocaleLowerCase('es'));
  if (same) {
    if (status === 'confirmed' && same.status !== 'confirmed') { const next = {...same, status, updatedAt: now()}; await saveFacts([next]); return next; }
    return same;
  }
  if (live(facts.value).length >= limits.facts) throw new Error('Memoria semántica llena.');
  const fact: Fact = {id: newId('f'), subject, relation, object: text, status, source, createdAt: now(), updatedAt: now(), ...(evidence ? {evidence: evidence.slice(0, 300)} : {})};
  await saveFacts([fact]);
  return fact;
}

export async function setFactStatus(id: string, status: FactStatus) {
  const fact = facts.value.find(f => f.id === id);
  if (fact) await saveFacts([{...fact, status, updatedAt: now()}]);
}

export async function deleteFact(id: string) {
  const fact = facts.value.find(f => f.id === id);
  if (fact) await saveFacts([{...fact, deleted: true, updatedAt: now()}]);
}

/** Lo que AXIOM sabe de un concepto, separando lo confirmado de lo que solo es hipótesis. */
export function factsAbout(conceptId: string) {
  const list = live(facts.value).filter(f => f.subject === conceptId && f.status !== 'rejected');
  return {confirmed: list.filter(f => f.status === 'confirmed'), hypotheses: list.filter(f => f.status === 'hypothesis')};
}

// ---------------- versiones ----------------

let changesSinceSnapshot = 0;
async function maybeSnapshot() {
  if (++changesSinceSnapshot >= 5) await snapshot('Automático');
}

export async function snapshot(reason: string) {
  changesSinceSnapshot = 0;
  const version: KnowledgeVersion & {concepts: Concept[]; facts: Fact[]; localOnly?: boolean} = {id: newId('k'), at: now(), reason,
    conceptIds: liveConcepts.value.map(c => c.id), exampleIds: liveExamples.value.map(e => e.id), factIds: live(facts.value).map(f => f.id),
    concepts: liveConcepts.value, facts: live(facts.value)};
  // El servidor acepta registros de hasta 120 kB: una versión mayor se guarda solo en este dispositivo.
  if (JSON.stringify(version).length > 100000) version.localOnly = true;
  // Solo se conservan las 20 más recientes.
  const old = versions.value.slice(19);
  await put('versions', [version, ...old.map(v => ({...v, deleted: true}) as KnowledgeVersion)]);
  versions.value = [version, ...versions.value.slice(0, 19)];
  return version;
}

/** Restaura una versión: lo que no estaba se marca como borrado y lo que estaba vuelve (con sus nombres de entonces). */
export async function restore(id: string) {
  const version = versions.value.find(v => v.id === id) as (KnowledgeVersion & {concepts?: Concept[]; facts?: Fact[]}) | undefined;
  if (!version) throw new Error('Versión no encontrada.');
  await snapshot('Antes de restaurar');
  const keepE = new Set(version.exampleIds), keepC = new Set(version.conceptIds), keepF = new Set(version.factIds);
  const t = now();
  const savedConcepts = new Map((version.concepts ?? []).map(c => [c.id, c]));
  await saveConcepts(concepts.value.flatMap((c): Concept[] => keepC.has(c.id) ? [{...(savedConcepts.get(c.id) ?? c), deleted: false, updatedAt: t}]
    : c.deleted ? [] : [{...c, deleted: true, updatedAt: t}]));
  await saveExamples(examples.value.filter(e => keepE.has(e.id) === Boolean(e.deleted)).map(e => ({...e, deleted: !keepE.has(e.id)})));
  const savedFacts = new Map((version.facts ?? []).map(f => [f.id, f]));
  await saveFacts(facts.value.flatMap((f): Fact[] => keepF.has(f.id) ? [{...(savedFacts.get(f.id) ?? f), deleted: false, updatedAt: t}]
    : f.deleted ? [] : [{...f, deleted: true, updatedAt: t}]));
  invalidate();
}

// ---------------- migración de vectores (extractor nuevo) ----------------

/** Ejemplos con recorte guardado pero sin vector del extractor actual: se pueden regenerar sin volver a enseñar. */
export function pendingReembed() {
  return liveExamples.value.filter(e => !e.vectors[extractor] && e.thumb);
}

export async function reembed(embedThumbs: (thumbs: string[]) => Promise<{vector: Vec; flipped?: Vec}[]>, batch = 8, onProgress?: (done: number, total: number) => void) {
  const pending = pendingReembed();
  for (let i = 0; i < pending.length; i += batch) {
    const slice = pending.slice(i, i + batch);
    const out = await embedThumbs(slice.map(e => e.thumb!));
    await saveExamples(slice.map((e, j) => ({...e, vectors: {...e.vectors, [extractor]: encode(out[j]!.vector),
      ...(out[j]!.flipped ? {[flipKey]: encode(out[j]!.flipped!)} : {})}})));
    onProgress?.(Math.min(pending.length, i + batch), pending.length);
  }
  invalidate();
  return pending.length;
}

// ---------------- retroalimentación (memoria episódica) ----------------

export interface Observation {vector: Vec; flipped?: Vec; thumb?: string; group: string}
export interface FeedbackResult {plan: FeedbackPlan; experience: ExperienceRecord; created: Example[]; truthName: string | null}

async function saveExperiences(list: ExperienceRecord[]) {
  await put('experiences', list);
  const ids = new Set(list.map(e => e.id));
  experiences.value = [...experiences.value.filter(e => !ids.has(e.id)), ...list].sort((a, b) => a.at - b.at);
}

function viewsOf(conceptId: string, negative: boolean) {
  return liveExamples.value.filter(e => e.conceptId === conceptId && Boolean(e.negative) === negative).map(e => vectorOf(e)).filter((v): v is Vec => Boolean(v));
}

/**
 * El usuario responde a una interpretación. Se decide qué aprender (feedback.ts), se guarda la experiencia
 * completa con su procedencia y, si hay datos nuevos suficientes, se intenta una mejora controlada en reposo.
 * `corrected`: nombre de lo que realmente es (para «Es otra cosa»).
 */
export async function giveFeedback(observation: Observation, decision: Decision, verdict: FeedbackVerdict,
  corrected?: {name: string; kind: ConceptKind; parentId?: string | null}): Promise<FeedbackResult> {
  let correctedId: string | null = null;
  if (verdict === 'corrected') {
    if (!corrected?.name.trim()) throw new Error('Escribe qué es.');
    correctedId = (await ensureConcept(corrected.name, corrected.kind, corrected.parentId ?? null)).id;
  }
  const parentOf = (id: string) => concepts.value.find(c => c.id === id)?.parentId ?? null;
  const plan = planFeedback(observation.vector, decision, verdict, correctedId, {
    views: viewsOf, parentOf, concepts: () => [...new Set(liveExamples.value.filter(e => !e.negative).map(e => e.conceptId))]
  });
  const created: Example[] = [];
  for (const action of plan.learn) {
    const vectors: Record<string, string> = {[extractor]: encode(observation.vector)};
    if (observation.flipped && !action.negative) vectors[flipKey] = encode(observation.flipped);
    created.push({id: newId('e'), conceptId: action.conceptId, group: observation.group, source: 'user', createdAt: now(), vectors,
      ...(action.negative ? {negative: true} : {}), ...(observation.thumb ? {thumb: observation.thumb} : {})});
  }
  // Para cada contradicción se guardan los ejemplos concretos que chocan, para poder resolverla después.
  const v = normalize(observation.vector);
  const contradictions = plan.contradictions.map(c => ({...c, exampleIds: liveExamples.value
    .filter(e => e.conceptId === c.conceptId && Boolean(e.negative) === c.negative)
    .filter(e => { const x = vectorOf(e); return x ? dot(v, normalize(x)) >= feedbackTuning.contradictionAbove : false; }).map(e => e.id).slice(0, 4)}));
  const experience: ExperienceRecord = {id: newId('x'), at: now(), group: observation.group, verdict, truth: plan.truth, outcome: plan.outcome,
    predicted: {conceptId: decision.conceptId, best: decision.best, score: round(decision.score), margin: round(decision.margin), threshold: round(decision.threshold), reason: decision.reason, policy: policyId()},
    vectors: {[extractor]: encode(observation.vector)}, learned: created.map(e => e.id), explanation: plan.explanation,
    ...(observation.thumb ? {thumb: observation.thumb} : {}), ...(contradictions.length ? {contradictions, resolved: false} : {})};
  if (created.length) await saveExamples(created);
  await saveExperiences([experience]);
  await journal({kind: 'correction', conceptId: plan.truth, detail: {verdict, outcome: plan.outcome, learned: created.length}});
  if (created.length) { invalidate(); await maybeSnapshot(); }
  scheduleImprovement();
  return {plan, experience, created, truthName: conceptName(plan.truth)};
}

const round = (x: number) => Math.round(x * 1000) / 1000;

/** Contradicción pendiente: el usuario decide cuál de las dos etiquetas es correcta. */
export async function resolveContradiction(experienceId: string, keep: 'new' | 'old') {
  const exp = experiences.value.find(e => e.id === experienceId);
  if (!exp?.contradictions) return;
  await snapshot('Antes de resolver una contradicción');
  if (keep === 'new') {
    // Las vistas antiguas que chocan se retiran y la nueva se aprende como se pidió.
    const old = new Set(exp.contradictions.filter(c => c.kind === 'opposite-label').flatMap(c => c.exampleIds));
    await saveExamples(liveExamples.value.filter(e => old.has(e.id)).map(e => ({...e, deleted: true})));
    const vector = vectorOf({vectors: exp.vectors} as Example);
    const fresh: Example[] = [];
    if (vector && exp.truth) fresh.push({id: newId('e'), conceptId: exp.truth, group: exp.group, source: 'user', createdAt: now(), vectors: exp.vectors, ...(exp.thumb ? {thumb: exp.thumb} : {})});
    if (vector && exp.predicted.conceptId && exp.predicted.conceptId !== exp.truth && exp.verdict !== 'correct')
      fresh.push({id: newId('e'), conceptId: exp.predicted.conceptId, group: exp.group, source: 'user', createdAt: now(), vectors: exp.vectors, negative: true});
    await saveExamples(fresh);
    await saveExperiences([{...exp, resolved: true, learned: [...exp.learned, ...fresh.map(e => e.id)].slice(0, 4)}]);
  } else {
    await saveExperiences([{...exp, resolved: true}]);
  }
  invalidate();
}

export const pendingContradictions = computed(() => live(experiences.value).filter(e => e.contradictions?.some(c => c.kind === 'opposite-label') && !e.resolved));

// ---------------- mejora controlada ----------------

export const improving = signal(false);
let improvementTimer: ReturnType<typeof setTimeout> | undefined;
const minNewExperiences = 8;

function assessData(): AssessData {
  const exps = live(experiences.value).filter(e => e.verdict !== 'unsure').flatMap(e => {
    const v = vectorOf({vectors: e.vectors} as Example);
    return v && v.length === 384 ? [{vector: v, truth: e.truth, group: e.group, at: e.at}] : [];
  });
  // El fondo distribuido centra los vectores y también sirve como sonda de rechazo (aproximada: ver docs/mejora.md).
  return {samples: samples(), experiences: exps, background, unknowns: background};
}

export function scheduleImprovement(delay = 4000) {
  clearTimeout(improvementTimer);
  improvementTimer = setTimeout(() => {
    const idle = (globalThis as {requestIdleCallback?: (cb: () => void, o?: {timeout: number}) => void}).requestIdleCallback;
    if (idle) idle(() => void maybeImprove(), {timeout: 20000}); else void maybeImprove();
  }, delay);
}

/** Intenta mejorar la política si hay suficientes experiencias nuevas desde el último intento. */
export async function maybeImprove(force = false) {
  if (improving.value) return null;
  const events = live(policyEvents.value);
  const lastAttempt = events.at(-1)?.at ?? 0;
  const fresh = live(experiences.value).filter(e => e.at > lastAttempt && e.verdict !== 'unsure').length;
  if (!force && fresh < minNewExperiences) return null;
  improving.value = true;
  try {
    await new Promise(r => setTimeout(r, 0));
    const data = assessData();
    const current = policy.value;
    // 1. Vigilancia de la última adopción con datos posteriores: si la anterior era mejor, se vuelve atrás.
    const adopted = events.filter(e => e.kind === 'adopted').at(-1);
    if (adopted?.previous && adopted === events.filter(e => e.kind !== 'rejected' && e.kind !== 'proposed').at(-1)) {
      const m = monitor(current, adopted.previous, data, adopted.at);
      if (m.rollback) {
        const event: PolicyEvent = {id: newId('p'), at: now(), kind: 'rollback', config: adopted.previous, previous: current,
          reason: `Con ${m.items} experiencias posteriores, la política anterior acierta más (${pct(m.previous)} frente a ${pct(m.current)}).`};
        await savePolicy(event);
        return event;
      }
    }
    // 2. Ciclo de mejora sobre la partición de selección.
    const {next, attempt} = improve(current, data);
    const chosen = attempt.chosen !== null ? attempt.candidates[attempt.chosen]! : null;
    // Lo pide el usuario («Intentar mejorar ahora») o lo autorizó en Ajustes: se adopta. Si no, queda como propuesta.
    const kind = force || autoAdoptPolicy ? 'adopted' as const : 'proposed' as const;
    const event: PolicyEvent = next && chosen ? {id: newId('p'), at: now(), kind, config: next, previous: current, reason: chosen.reason,
      select: [round(attempt.baseline.select), round(chosen.select)], audit: [nullRound(attempt.baseline.audit), nullRound(attempt.audit)], candidates: attempt.candidates.length}
      : {id: newId('p'), at: now(), kind: 'rejected', config: current, reason: attempt.candidates.length ? 'Ningún candidato cumplió los criterios' : 'Sin errores que sugieran un cambio',
        select: [round(attempt.baseline.select), round(attempt.baseline.select)], audit: [nullRound(attempt.baseline.audit), null], candidates: attempt.candidates.length,
        rejectedReasons: attempt.candidates.map(c => c.reason + ': ' + c.comparison.reasons.join('; ')).slice(0, 6)};
    await savePolicy(event);
    return event;
  } finally {
    improving.value = false;
  }
}

const pct = (x: number) => Math.round(x * 100) + ' %';
const nullRound = (x: number | null) => x === null ? null : round(x);

async function savePolicy(event: PolicyEvent) {
  // Los intentos rechazados solo se conservan los 30 últimos.
  const rejected = live(policyEvents.value).filter(e => e.kind === 'rejected');
  const prune = event.kind === 'rejected' ? rejected.slice(0, Math.max(0, rejected.length - 29)).map(e => ({...e, deleted: true})) : [];
  await put('policies', [event, ...prune]);
  const ids = new Set([event.id, ...prune.map(e => e.id)]);
  policyEvents.value = [...policyEvents.value.filter(e => !ids.has(e.id)), event, ...prune].sort((a, b) => a.at - b.at);
  if (event.kind !== 'rejected') invalidate();
}

/**
 * Adopción automática de políticas: desactivada por defecto. En el protocolo CORe50 2.0 (conjunto final, 5 semillas)
 * la búsqueda de política no mejoró de media y en una semilla redujo el rechazo de objetos nunca vistos; por eso,
 * sin autorización expresa en Ajustes, AXIOM solo propone y el usuario decide. La vuelta atrás sí es automática.
 */
let autoAdoptPolicy = false;
export function setAutoAdoptPolicy(value: boolean) { autoAdoptPolicy = value; }

/** La propuesta pendiente, si la última decisión registrada es una propuesta. */
export const pendingProposal = computed(() => {
  const last = live(policyEvents.value).at(-1);
  return last?.kind === 'proposed' ? last : null;
});

export async function answerProposal(id: string, accept: boolean) {
  const p = pendingProposal.value;
  if (!p || p.id !== id) throw new Error('La propuesta ya no está vigente.');
  if (!accept) {
    await savePolicy({id: newId('p'), at: now(), kind: 'rejected', config: policy.value, reason: 'Propuesta descartada por el usuario: ' + p.reason});
    return;
  }
  // Solo si sigue partiendo de la política vigente; si no, sus medidas ya no valen.
  if (JSON.stringify(p.previous) !== JSON.stringify(policy.value) || !inSpace(p.config)) throw new Error('La política cambió desde la propuesta: vuelve a evaluarla.');
  await savePolicy({...p, id: newId('p'), at: now(), kind: 'adopted', reason: 'Adoptada por el usuario: ' + p.reason});
}

/** Vuelve manualmente a una política anterior (o a la de fábrica). */
export async function restorePolicy(config: EngineConfig, reason = 'Restaurada por el usuario') {
  if (!inSpace(config)) throw new Error('Política fuera del espacio permitido.');
  await savePolicy({id: newId('p'), at: now(), kind: 'restored', config, previous: policy.value, reason});
}

/** Medida actual (toda la memoria) de la política vigente: para el panel de evolución. */
export function measurePolicy() {
  const data = assessData();
  return {select: assess(policy.value, data, 'select'), audit: assess(policy.value, data, 'audit')};
}
