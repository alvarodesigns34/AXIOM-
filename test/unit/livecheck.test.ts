import {test, beforeEach} from 'node:test';
import assert from 'node:assert/strict';
import {
  answerToProvisional, buildLiveContext, liveCheck, MAX_CALLS, resetLiveCheck, runLiveCheck, shouldRunLiveCheck,
} from '../../src/intelligence/livecheck.ts';

const answer = {action: 'final' as const, tool_calls: [], answer: 'Una mesa con una taza.', confidence: 'media' as const,
  findings: ['La taza parece correcta.', 'Conviene vigilar la puerta.'], evidence_refs: [], uncertainty: '', hypotheses: [],
  next_observation: '', refusal: ''};

beforeEach(() => resetLiveCheck());

test('lectura en vivo: no se consulta antes de tiempo, sin activar ni por encima del tope', () => {
  const st = liveCheck.value;
  assert.equal(shouldRunLiveCheck({enabled: false, elapsedSec: 30, state: st}), false);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 10, state: st}), false);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 25, state: st}), true);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 50, state: {...st, calls: 1, lastAtSec: 25}}), false);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 90, state: {...st, calls: 1, lastAtSec: 25}}), true);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 400, state: {...st, calls: MAX_CALLS, lastAtSec: 25}}), false);
  assert.equal(shouldRunLiveCheck({enabled: true, elapsedSec: 90, state: {...st, skipped: 'sin presupuesto'}}), false);
});

test('lectura en vivo: sin presupuesto no se llama y no se reintenta', async () => {
  let calls = 0;
  const deps = {
    enabled: true, elapsedSec: 30,
    context: {privacyMode: 'personal' as const, provisional: [], recent: []},
    frame: async () => 'data:image/jpeg;base64,AAA',
    budgetOk: async () => ({ok: false, reason: 'Se ha agotado el presupuesto autorizado de Mistral.'}),
    call: async () => { calls++; return {answer, cost: 1}; },
  };
  assert.deepEqual(await runLiveCheck(deps), []);
  assert.deepEqual(await runLiveCheck({...deps, elapsedSec: 200}), []);
  assert.equal(calls, 0);
  assert.match(liveCheck.value.skipped ?? '', /presupuesto/);
});

test('lectura en vivo: Calle agregada nunca envía imágenes', async () => {
  let sent: string[] | undefined = ['x'];
  let framed = 0;
  const out = await runLiveCheck({
    enabled: true, elapsedSec: 30,
    context: {privacyMode: 'aggregate', provisional: [], recent: []},
    frame: async () => { framed++; return 'data:image/jpeg;base64,AAA'; },
    budgetOk: async () => ({ok: true}),
    call: async (_q, ctx, images) => { sent = images; assert.equal((ctx as {fotograma_adjunto: string}).fotograma_adjunto, 'ninguno'); return {answer, cost: 1}; },
  });
  assert.equal(sent, undefined);
  assert.equal(framed, 0);
  assert.equal(out.length, 3);
});

test('lectura en vivo: modo personal envía un fotograma y devuelve observaciones provisionales', async () => {
  let sent: string[] | undefined;
  const out = await runLiveCheck({
    enabled: true, elapsedSec: 42.3,
    context: {privacyMode: 'personal', provisional: [], recent: [{atSec: 3, title: 'Cambio relevante en la escena'}]},
    frame: async () => 'data:image/jpeg;base64,AAA',
    budgetOk: async () => ({ok: true}),
    call: async (_q, _c, images) => { sent = images; return {answer, cost: 1}; },
  });
  assert.equal(sent?.length, 1);
  assert.ok(out.every(o => o.kind === 'mistral' && o.status === 'provisional' && o.startSec === 42.3));
  assert.equal(liveCheck.value.calls, 1);
});

test('lectura en vivo: un fallo cuenta como consulta y la grabación sigue', async () => {
  const out = await runLiveCheck({
    enabled: true, elapsedSec: 30, context: {privacyMode: 'personal', provisional: [], recent: []},
    frame: async () => undefined, budgetOk: async () => ({ok: true}),
    call: async () => { throw new Error('red'); },
  });
  assert.deepEqual(out, []);
  assert.equal(liveCheck.value.calls, 1);
  assert.equal(liveCheck.value.running, false);
});

test('lectura en vivo: una negativa no produce observaciones y el contexto lleva las reglas de privacidad', () => {
  assert.deepEqual(answerToProvisional({...answer, refusal: 'No puedo.'}, 10), []);
  const ctx = buildLiveContext({elapsedSec: 10, privacyMode: 'personal', provisional: [], recent: [], withImage: false});
  assert.ok(ctx.reglas.some(r => /matrículas/.test(r)));
  assert.ok(ctx.reglas.some(r => /velocidades/.test(r)));
});
