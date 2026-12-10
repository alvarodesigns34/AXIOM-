// Revisión temporal exhaustiva: plan con cobertura total, cobertura medida con lo enviado, memoria entre tramos,
// reanudación por fases y segunda pasada sobre intervalos dudosos.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {planReview, coverageOf, runReview, ambiguousIntervals, missedByLocal, reviewDigest, FRAMES_PER_BATCH, type ReviewState} from '../../src/intelligence/review.ts';
import type {SessionRecord} from '../../src/intelligence/types.ts';

const answer = (over: Record<string, unknown> = {}) => ({
  segment_summary: 'Una calle con coches aparcados.', observations: [{start_sec: '1', end_sec: '2', kind: 'objeto', novelty: 'nuevo', description: 'Coche rojo', evidence: 'viñeta 1'}],
  objects: [{name: 'bicicleta', first_sec: '3', last_sec: '4', local_detector: 'no_lo_vio', note: ''}], changes: [], uncertain_intervals: [],
  contradictions: [], scene_state: 'Calle con coches.', confidence: 'media', ...over,
}) as any;
const session = {id: 's', title: 'Prueba', durationSec: 150, privacyMode: 'personal', events: []} as unknown as SessionRecord;

test('el plan cubre toda la duración con muestreo uniforme y tramos de tamaño acotado', () => {
  const st = planReview(150);
  assert.equal(st.stepSec, 1.5);
  const all = st.batches.flatMap(b => b.times);
  assert.equal(all.length, 100);
  assert.ok(st.batches.every(b => b.times.length <= FRAMES_PER_BATCH));
  for (let i = 1; i < all.length; i++) assert.ok(all[i]! - all[i - 1]! <= 1.51);
  assert.ok(all[0]! <= 1 && 150 - all.at(-1)! <= 1);
});

test('el muestreo adaptativo añade instantes donde la cronología local ve movimiento, no donde hay detecciones', () => {
  const samples = Array.from({length: 60}, (_, i) => ({t: i + 0.5, luma: 0.5, motion: i >= 20 && i < 25 ? 0.2 : 0.001, objects: []}));
  const st = planReview(60, samples);
  assert.ok(st.adaptiveFrames > 0);
  const extra = st.batches.flatMap(b => b.times).filter(t => t % 1 === 0);
  assert.ok(extra.every(t => t >= 19 && t <= 26), String(extra));
});

test('sin revisión la cobertura es 0 y todo el vídeo es un hueco; nunca se declara revisado lo no enviado', () => {
  const cov = coverageOf(planReview(30));
  assert.equal(cov.fraction, 0);
  assert.deepEqual(cov.gaps, [[0, 30]]);
});

test('ejecuta en orden, pasa la memoria al siguiente tramo, mide la cobertura y descuenta fotogramas no enviados', async () => {
  const st = planReview(150);
  const memories: string[] = [];
  let saves = 0;
  await runReview(session, st, {
    sheets: async (_s, times) => [{dataUrl: 'x', times: times.slice(0, times.length - 2)}],
    call: async (_q, ctx: any) => { memories.push(ctx.memoria); return {answer: answer({scene_state: 'memoria ' + memories.length}), cost: 30000}; },
    save: async () => { saves++; },
  });
  assert.equal(st.status, 'completa');
  assert.equal(memories[0], 'Primer tramo: aún no hay memoria.');
  assert.equal(memories[1], 'memoria 1');
  const cov = coverageOf(st);
  assert.equal(cov.segmentsDone, cov.segments);
  assert.equal(cov.framesDiscarded, 2 * st.batches.length);
  // Los fotogramas descartados dejan huecos reales: baja lo representado y los huecos se declaran.
  assert.ok(cov.representedFraction > 0.85 && cov.representedFraction < 1, String(cov.representedFraction));
  assert.ok(cov.gaps.length >= 1);
  assert.ok(cov.fraction < cov.representedFraction);
  assert.equal(cov.costMicroUsd, 30000 * st.batches.length);
  assert.ok(saves >= st.batches.length);
  assert.equal(missedByLocal(st)[0]!.name, 'bicicleta');
  assert.equal(reviewDigest(st).cobertura.cobertura_estimada_pct, Math.round(cov.fraction * 100));
});

test('un fallo pausa la revisión, conserva lo hecho y se puede continuar sin repetir tramos', async () => {
  const st = planReview(150);
  let calls = 0, fail = true;
  const deps = {
    sheets: async (_s: SessionRecord, times: number[]) => [{dataUrl: 'x', times}],
    call: async () => { calls++; if (calls === 2 && fail) throw new Error('red caída'); return {answer: answer(), cost: 1}; },
    save: async () => {},
  };
  await runReview(session, st, deps);
  assert.equal(st.status, 'pausada');
  assert.equal(st.batches[0]!.status, 'hecho');
  assert.equal(st.batches[1]!.status, 'fallido');
  const partial = coverageOf(st);
  assert.ok(partial.fraction < 0.5 && partial.gaps.length >= 1);
  fail = false;
  await runReview(session, st, deps);
  assert.equal(st.status, 'completa');
  assert.equal(calls, 2 + (st.batches.length - 1));
});

test('los instantes fuera del tramo se anulan y lo dudoso tiene segunda revisión densa', async () => {
  const st: ReviewState = planReview(60);
  let n = 0;
  await runReview(session, st, {
    sheets: async (_s, times) => [{dataUrl: 'x', times}],
    call: async () => { n++; return {answer: answer(n === 1 ? {uncertain_intervals: [{start_sec: '10', end_sec: '12', reason: 'borroso'}, {start_sec: '9999', end_sec: '1', reason: 'x'}],
      observations: [{start_sec: '500', end_sec: '', kind: 'objeto', novelty: 'nuevo', description: 'fuera', evidence: ''}]} : {}), cost: 1}; },
    save: async () => {},
  });
  assert.equal(st.batches[0]!.result!.observations[0]!.start_sec, '');
  assert.deepEqual(ambiguousIntervals(st), [[10, 12]]);
  const second = st.batches.find(b => b.pass === 2)!;
  assert.ok(second && second.times.length >= 8 && second.times.every(t => t >= 10 && t <= 12));
});

test('con muestreo la cobertura estimada nunca es del 100 %: se separa de lo representado', async () => {
  const st = planReview(90);
  await runReview(session, st, {sheets: async (_s, times) => [{dataUrl: 'x', times}], call: async () => ({answer: answer(), cost: 1}), save: async () => {}}, {secondPass: 0});
  const cov = coverageOf(st);
  assert.equal(cov.representedFraction, 1);
  assert.ok(cov.fraction > 0.6 && cov.fraction < 0.7, String(cov.fraction));
  assert.equal(cov.maxGapSec, 1.5);
  assert.deepEqual(cov.gaps, []);
});

test('los tramos sin cambios medidos en local se aclaran (1 de cada 3) y siguen representados', () => {
  // 60 s: quieto salvo movimiento entre 20 y 25 s.
  const samples = Array.from({length: 60}, (_, i) => ({t: i + 0.5, luma: 0.5, motion: i >= 20 && i < 25 ? 0.2 : 0.001, objects: [['coche', 1]] as [string, number][]}));
  const full = planReview(60, samples, {thinStatic: false});
  const thin = planReview(60, samples);
  assert.ok(thin.staticSkipped! >= 30, String(thin.staticSkipped));
  const t = thin.batches.flatMap(b => b.times);
  assert.ok(t.filter(x => x >= 19 && x <= 26).length >= full.batches.flatMap(b => b.times).filter(x => x >= 19 && x <= 26).length - 1);
  for (let i = 1; i < t.length; i++) assert.ok(t[i]! - t[i - 1]! <= 3.01, `hueco ${t[i - 1]}–${t[i]}`);
});
