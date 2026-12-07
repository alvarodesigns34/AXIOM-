import test from 'node:test';
import assert from 'node:assert/strict';
import {Tracker, iou} from '../../src/perception/tracking.ts';

const det = (x: number, label = 'cup') => ({label, score: 0.8, box: {x, y: 0.3, w: 0.2, h: 0.2}});

test('conserva una pista coherente y expira una ausencia larga', () => {
  const tracker = new Tracker();
  const [first] = tracker.update([det(0.2)], 1);
  const [second] = tracker.update([det(0.23)], 1.2);
  assert.equal(first!.id, second!.id);
  assert.equal(second!.observations, 2);
  assert.ok(second!.vx > 0, 'estima la velocidad horizontal');
  assert.equal(tracker.update([det(0.23)], 2.3)[0]!.observations, 1);
});

test('reserva cada pista para una caja del mismo tipo', () => {
  const tracker = new Tracker();
  const [first] = tracker.update([det(0.2)], 1);
  const [closest, other, different] = tracker.update([det(0.2), det(0.26), det(0.2, 'bottle')], 1.2);
  assert.equal(closest!.id, first!.id);
  assert.notEqual(other!.id, first!.id);
  assert.notEqual(different!.id, first!.id);
});

test('IoU de cajas idénticas, disjuntas y solapadas', () => {
  const a = {x: 0, y: 0, w: 1, h: 1};
  assert.equal(iou(a, a), 1);
  assert.equal(iou(a, {x: 2, y: 2, w: 1, h: 1}), 0);
  assert.ok(Math.abs(iou(a, {x: 0.5, y: 0, w: 1, h: 1}) - 1 / 3) < 1e-9);
});

test('suprime cajas duplicadas muy solapadas de la misma clase y reengancha tras oclusión corta', async () => {
  const {applyRuntimePatch, _resetRuntimePolicyForTest} = await import('../../src/intelligence/runtime.ts');
  _resetRuntimePolicyForTest();
  const tracker = new Tracker();
  // Dos cajas casi idénticas de la misma clase -> se fusionan en una sola pista
  const frame1 = tracker.update([
    {label: 'cup', score: 0.91, box: {x: 0.2, y: 0.3, w: 0.2, h: 0.2}},
    {label: 'cup', score: 0.62, box: {x: 0.205, y: 0.305, w: 0.2, h: 0.2}},
  ], 1.0);
  assert.equal(frame1.length, 1);
  assert.equal(frame1[0]!.score, 0.91);

  // Con la política ampliada a 1,6 s, una oclusión de 1,3 s conserva el mismo trackId
  await applyRuntimePatch({trackMaxAgeSec: 1.6});
  tracker.update([det(0.24)], 1.2);
  const afterOcclusion = tracker.update([det(0.46)], 2.5);
  assert.equal(afterOcclusion[0]!.id, frame1[0]!.id);
  _resetRuntimePolicyForTest();
});
