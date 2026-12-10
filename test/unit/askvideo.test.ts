import {test} from 'node:test';
import assert from 'node:assert/strict';
import {askRecording} from '../../src/intelligence/askvideo.ts';
import type {SessionRecord} from '../../src/intelligence/types.ts';

const session = {
  id: 'ses:1', title: 'Grabación · cocina', sceneTag: 'cocina', mode: 'observe', privacyMode: 'personal',
  startedAt: 0, endedAt: 60000, durationSec: 60, calibrated: false, zones: [], trajectories: [],
  events: [{id: 'e1', atSec: 12, kind: 'scene_change', title: 'Cambio relevante en la escena', detail: 'Variación del 31 %', severity: 'notable'}],
  summary: {objectCount: 3, eventCount: 1, anomalyCount: 0, changeScore: 0.31, headline: ''},
  provisional: [{kind: 'concepto', key: 'c:taza', text: 'Se ve: taza', startSec: 4, endSec: 20, support: 5, samples: 0, status: 'provisional'}],
  updatedAt: 0,
} as unknown as SessionRecord;

test('pregunta sobre la grabación: contexto sin imágenes, citas acotadas a la duración y cifras auditadas', async () => {
  let ctx: any;
  const out = await askRecording(session, null, '¿Cuándo cambia la escena?', [], async (_q, c) => {
    ctx = c;
    return {cost: 1200, answer: {
      answer: 'La escena cambia en el segundo 12 (variación del 31 %) y hubo 47 personas.',
      confidence: 'media', findings: ['La taza se ve entre 4 y 20 s.'],
      evidence_refs: [
        {session_id: 'ses:1', at_sec: '12', metric: 'cambio', note: 'Cambio relevante'},
        {session_id: 'ses:1', at_sec: '95', metric: 'x', note: 'Fuera de la grabación'},
      ],
      hypotheses: [], next_observation: '', follow_up: '', refusal: '',
    }};
  });
  assert.equal(ctx.modo, 'pregunta_sobre_grabacion');
  assert.equal(ctx.observaciones_provisionales.length, 1);
  assert.ok(!JSON.stringify(ctx).includes('data:image'), 'nunca se envían imágenes');
  assert.deepEqual(out.citations.map(c => c.atSec), [12], 'un segundo fuera de la grabación se descarta');
  assert.deepEqual(out.unsupported, ['47'], 'el 47 no consta en los datos');
  assert.equal(out.costMicroUsd, 1200);
});

test('pregunta sobre la grabación: el historial reciente viaja como conversación', async () => {
  let hist: unknown;
  const prev = [{question: '¿Qué hay?', answer: 'Una taza.', confidence: 'media' as const, findings: [], citations: [], unsupported: [], at: 0}];
  await askRecording(session, null, '¿Y después?', prev, async (_q, _c, h) => {
    hist = h;
    return {cost: 0, answer: {answer: 'Nada más.', confidence: 'baja', findings: [], evidence_refs: [], hypotheses: [], next_observation: '', follow_up: '', refusal: ''}};
  });
  assert.deepEqual(hist, [{role: 'user', text: '¿Qué hay?'}, {role: 'assistant', text: 'Una taza.'}]);
});
