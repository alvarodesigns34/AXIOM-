/// <reference types="node" />
// La retroalimentación tiene consecuencias medibles y la mejora controlada no adopta cambios perjudiciales.
// Vectores reales de CORe50 (DINOv2-S) del fixture de paridad.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {train, classify, defaultConfig, type Sample} from '../../src/learning/engine.ts';
import {planFeedback, type FeedbackContext} from '../../src/learning/feedback.ts';
import {assess, compare, improve, monitor, inSpace, splitOf, type AssessData} from '../../src/learning/improve.ts';
import {decode, type Vec} from '../../src/learning/vec.ts';

const fixture = JSON.parse(readFileSync(new URL('../fixtures/engine-parity.json', import.meta.url), 'utf8'));
const base: Sample[] = fixture.samples.map((s: {vector: string; conceptId: string; group: string}, i: number) => ({...s, vector: decode(s.vector), at: i}));
const background: Vec[] = fixture.background.map(decode);
const queries: Vec[] = fixture.queries.map(decode);

function ctxOf(samples: Sample[], parents: Record<string, string> = {}): FeedbackContext {
  return {
    views: (c, neg) => samples.filter(s => s.conceptId === c && Boolean(s.negative) === neg && !s.aug).map(s => s.vector),
    parentOf: c => parents[c] ?? null,
    concepts: () => [...new Set(samples.filter(s => !s.negative).map(s => s.conceptId))]
  };
}
const apply = (samples: Sample[], vector: Vec, plan: ReturnType<typeof planFeedback>, group: string) =>
  [...samples, ...plan.learn.map(a => ({vector, conceptId: a.conceptId, group, ...(a.negative ? {negative: true} : {})}))];

test('una corrección cambia la decisión siguiente sobre esa vista y no estropea el resto', () => {
  const model = train(base, background, defaultConfig);
  // Buscar una consulta real que AXIOM afirma con un concepto equivocado o no reconoce.
  const truthOf = (i: number) => fixture.expected[Object.keys(fixture.expected)[0]!].decisions[i] as string | null;
  const before = queries.map(q => classify(model, q));
  const i = before.findIndex((d, j) => d.conceptId !== null && truthOf(j) === null);
  const target = i >= 0 ? i : 0;
  const d = before[target]!;
  const claimed = d.conceptId ?? d.best!;
  const other = base.map(s => s.conceptId).find(c => c !== claimed)!;
  const plan = planFeedback(queries[target]!, d, d.conceptId ? 'corrected' : 'corrected', other, ctxOf(base));
  assert.equal(plan.outcome, d.conceptId ? 'confusion' : 'false-unknown');
  assert.ok(plan.learn.some(a => a.conceptId === other && !a.negative), 'aprende la vista como positivo de lo correcto');
  if (d.conceptId) assert.ok(plan.learn.some(a => a.conceptId === claimed && a.negative), 'y como negativo de lo afirmado');
  const after = train(apply(base, queries[target]!, plan, 'fb'), background, defaultConfig);
  assert.equal(classify(after, queries[target]!).conceptId, other, 'la misma vista se decide ahora como la corrección');
  // El resto de vistas enseñadas siguen reconociéndose igual de bien (sin olvido).
  const ok = (m: typeof model) => base.filter(s => classify(m, s.vector).conceptId === s.conceptId).length;
  assert.ok(ok(after) >= ok(model) - 2, `${ok(after)} frente a ${ok(model)}`);
});

test('confirmar algo seguro y repetido no infla la memoria; confirmar en la frontera sí enseña', () => {
  const model = train(base, background, defaultConfig);
  const s = base.find(x => classify(model, x.vector).conceptId === x.conceptId && classify(model, x.vector).score - classify(model, x.vector).threshold > 0.15)!;
  const confident = planFeedback(s.vector, classify(model, s.vector), 'correct', null, ctxOf(base));
  assert.equal(confident.outcome, 'hit');
  assert.equal(confident.learn.length, 0, 'una vista ya enseñada es redundante');
  assert.ok(!confident.informative);
  const near = {...classify(model, s.vector), score: 0.31, threshold: 0.3, margin: 0.02};
  const fresh = planFeedback(queries[0]!, {...near, conceptId: s.conceptId}, 'correct', null, ctxOf(base));
  assert.ok(fresh.learn.some(a => a.why === 'boundary' || a.why === 'novel'), 'una vista nueva cerca del umbral sí se aprende');
});

test('«incorrecto» sobre un objeto ajeno lo convierte en ejemplo difícil y deja de aceptarse', () => {
  const lenient = {...defaultConfig, accept: {category: 0.9, instance: 0.9}};
  const model = train(base, background, lenient);
  const stranger = background.find(b => classify(model, b).conceptId !== null);
  assert.ok(stranger, 'con una política permisiva algún objeto ajeno se acepta');
  const d = classify(model, stranger!);
  const plan = planFeedback(stranger!, d, 'wrong', null, ctxOf(base));
  assert.equal(plan.outcome, 'false-positive');
  assert.deepEqual(plan.learn.map(a => [a.conceptId, a.negative]), [[d.conceptId, true]]);
  const after = train(apply(base, stranger!, plan, 'fb'), background, lenient);
  assert.equal(classify(after, stranger!).conceptId, null);
});

test('«es de este tipo, pero no este objeto»: negativo para el objeto y positivo para su categoría', () => {
  const plan = planFeedback(queries[3]!, {conceptId: '2', best: '2', score: 0.5, margin: 0.1, threshold: 0.3, reason: 'accepted'}, 'category-only', null, ctxOf(base, {'2': '9'}));
  assert.equal(plan.truth, '9');
  assert.ok(plan.learn.some(a => a.conceptId === '2' && a.negative));
  assert.ok(plan.learn.some(a => a.conceptId === '9' && !a.negative));
});

test('una vista casi idéntica con la etiqueta contraria es una contradicción y no se aprende', () => {
  const s = base[0]!;
  const withNegative = [...base, {vector: s.vector, conceptId: '9', group: 'x', negative: true}];
  const plan = planFeedback(s.vector, {conceptId: null, best: '9', score: 0.2, margin: 0.01, threshold: 0.3, reason: 'below-threshold'}, 'corrected', '9', ctxOf(withNegative));
  assert.ok(plan.contradictions.some(c => c.kind === 'opposite-label' && c.conceptId === '9'));
  assert.ok(!plan.learn.some(a => a.conceptId === '9' && !a.negative), 'no aprende hasta que el usuario resuelva');
});

test('«no estoy seguro» no cambia nada', () => {
  const plan = planFeedback(queries[0]!, {conceptId: '1', best: '1', score: 0.4, margin: 0.1, threshold: 0.3, reason: 'accepted'}, 'unsure', null, ctxOf(base));
  assert.equal(plan.learn.length, 0);
  assert.equal(plan.outcome, 'ambiguous');
});

const data: AssessData = {samples: base, experiences: [], background, unknowns: queries.slice(24)};

test('la mejora controlada no adopta una política que acepta objetos ajenos', () => {
  const current = assess(defaultConfig, data, 'all');
  const harmful = assess({...defaultConfig, accept: {category: 0.9, instance: 0.9}, negativeMargin: 0.05}, data, 'all');
  const c = compare(current, harmful, 3, 10);
  assert.ok(!c.adopt, 'rechazada');
  assert.ok(c.reasons.length > 0);
});

test('el espacio de políticas está acotado: nada fuera de él se adopta', () => {
  assert.ok(inSpace(defaultConfig));
  assert.ok(!inSpace({...defaultConfig, accept: {category: 0.99, instance: 0.5}}));
  assert.ok(!inSpace({...defaultConfig, negativeMargin: 0.5}));
  const {next} = improve(defaultConfig, data, 1);
  if (next) assert.ok(inSpace(next));
});

test('la partición de auditoría es estable y nunca vacía en conjunto', () => {
  const groups = Array.from({length: 200}, (_, i) => 'g-' + i);
  const audit = groups.filter(g => splitOf(g) === 'audit').length;
  assert.ok(audit > 30 && audit < 70, String(audit));
  assert.equal(splitOf('g-7'), splitOf('g-7'));
});

test('vigilancia: si los datos posteriores contradicen una adopción, propone volver atrás', () => {
  // Política "nueva" muy permisiva frente a la de fábrica; después llegan objetos ajenos marcados como tales.
  const permissive = {...defaultConfig, accept: {category: 0.9, instance: 0.9}, negativeMargin: 0.05};
  const later = background.slice(0, 40).map((v, i) => ({vector: v, truth: null, group: 'later-' + (i % 5), at: 10_000 + i}));
  const known = base.filter(s => s.group === '6').map((s, i) => ({vector: s.vector, truth: s.conceptId, group: 'later-k', at: 10_100 + i}));
  const m = monitor(permissive, defaultConfig, {...data, experiences: [...later, ...known]}, 9_999);
  assert.ok(m.items >= 16);
  assert.ok(m.previous > m.current, `anterior ${m.previous} > actual ${m.current}`);
  assert.equal(m.rollback, true);
});
