/// <reference types="node" />
// Paridad del motor TypeScript con el código del benchmark (experiments/core50_eval.py) sobre datos reales de CORe50.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {train, classify, evaluate, type Sample, type EngineConfig} from '../../src/learning/engine.ts';
import {decode} from '../../src/learning/vec.ts';

const fixture = JSON.parse(readFileSync(new URL('../fixtures/engine-parity.json', import.meta.url), 'utf8'));
const samples: Sample[] = fixture.samples.map((s: {vector: string; conceptId: string; group: string}) => ({...s, vector: decode(s.vector)}));
const background = fixture.background.map(decode);
const queries = fixture.queries.map(decode);

for (const [name, expected] of Object.entries<any>(fixture.expected)) {
  test(`paridad con Python: ${name}`, () => {
    const config: EngineConfig = {method: expected.method, accept: {category: expected.accept, instance: expected.accept}, fallbackThreshold: 0.3};
    const model = train(samples, background, config);
    assert.ok(model.calibrated);
    assert.ok(Math.abs(model.threshold - expected.threshold) < 1e-4, `umbral ${model.threshold} frente a ${expected.threshold}`);
    queries.forEach((q: Float32Array, i: number) => {
      const d = classify(model, q);
      assert.ok(Math.abs(d.score - expected.scores[i]) < 1e-4, `puntuación ${i}`);
      // Una decisión solo puede diferir si la puntuación está pegada al umbral (redondeo de float32).
      if (Math.abs(expected.scores[i] - expected.threshold) > 1e-4) assert.equal(d.conceptId, expected.decisions[i], `decisión ${i}`);
    });
  });
}

test('los negativos enseñados descartan confusiones', () => {
  const v = (...xs: number[]) => Float32Array.from(xs);
  const s: Sample[] = [
    {vector: v(1, 0, 0), conceptId: 'a', group: '1'}, {vector: v(0.9, 0.1, 0), conceptId: 'a', group: '2'},
    {vector: v(0, 1, 0), conceptId: 'b', group: '1'}, {vector: v(0.1, 0.9, 0), conceptId: 'b', group: '2'},
    {vector: v(0.7, 0, 0.7), conceptId: 'a', group: '3', negative: true}
  ];
  const model = train(s, [v(0, 0, 1)], {method: 'proto', accept: {category: 0.8, instance: 0.5}, fallbackThreshold: 0.3});
  assert.equal(classify(model, v(1, 0.05, 0)).conceptId, 'a');
  assert.equal(classify(model, v(0.65, 0, 0.75)).reason, 'negative-match');
});

test('la evaluación nunca valida una sesión con ella misma', () => {
  const config: EngineConfig = {method: 'proto', accept: {category: 0.8, instance: 0.5}, fallbackThreshold: 0.3};
  const result = evaluate(samples, background, config, queries.slice(24));
  assert.equal(result.groups, new Set(samples.map(s => s.group)).size);
  assert.equal(result.correct + result.wrong + result.abstained, result.total);
  assert.ok(result.total > 0 && result.correct / result.total > 0.5);
});

test('los objetos concretos usan un umbral más exigente que las categorías', () => {
  const kinded = samples.map(s => ({...s, kind: (Number(s.conceptId) % 2 ? 'instance' : 'category') as 'instance' | 'category'}));
  const model = train(kinded, background, {method: 'proto', accept: {category: 0.7, instance: 0.5}, fallbackThreshold: 0.3});
  const inst = model.classes.map((c, i) => [Number(c) % 2, model.thresholds[i]!] as const);
  const ti = inst.find(([k]) => k === 1)![1], tc = inst.find(([k]) => k === 0)![1];
  assert.ok(ti > tc, `instancia ${ti} > categoría ${tc}`);
});
