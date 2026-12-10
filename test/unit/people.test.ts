// Presencia humana agregada y anónima: solo cifras, nunca cajas, posiciones ni identificadores.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {aggregatePeople, PeopleSeries, summarizePeople} from '../../src/perception/people.ts';

const b = (x: number, score = 0.8) => ({score, box: {x, y: 0.3, w: 0.1, h: 0.4}});

test('agrega conteo, ocupación y tercios; las cajas de baja confianza no cuentan', () => {
  const f = aggregatePeople([b(0.05), b(0.45), b(0.85), b(0.9, 0.2)]);
  assert.equal(f.count, 3);
  assert.deepEqual(f.thirds, [1, 1, 1]);
  assert.equal(f.coverage, 0.12);
  assert.equal(Object.keys(f).sort().join(','), 'count,coverage,thirds');
});

test('la serie agrupa por tramos de 5 s y no guarda posiciones ni identidades', () => {
  const s = new PeopleSeries(5);
  s.add(0.5, aggregatePeople([b(0.1)]));
  s.add(1.5, aggregatePeople([b(0.1), b(0.7)]));
  s.add(6, aggregatePeople([]));
  const out = s.toJSON();
  assert.equal(out.length, 2);
  assert.equal(out[0]!.max, 2);
  assert.equal(out[0]!.mean, 1.5);
  assert.equal(out[0]!.framesWithPeople, 2);
  assert.equal(out[1]!.framesWithPeople, 0);
  const keys = new Set(out.flatMap(x => Object.keys(x)));
  for (const forbidden of ['box', 'boxes', 'id', 'trackId', 'points', 'x', 'y']) assert.ok(!keys.has(forbidden), forbidden);
});

test('el resumen da presencia, pico, tendencia y tercio con más paso', () => {
  const s = new PeopleSeries(5);
  for (let t = 0; t < 30; t += 1) s.add(t, aggregatePeople(t < 15 ? [b(0.1)] : [b(0.8), b(0.9), b(0.7)]));
  const r = summarizePeople(s.toJSON());
  assert.equal(r.peakCount, 3);
  assert.equal(r.presence, 1);
  assert.ok(r.trend! > 1.5);
  assert.equal(r.busiestThird, 'derecha');
});

test('sin datos el resumen no inventa presencia', () => {
  const r = summarizePeople([]);
  assert.equal(r.presence, 0);
  assert.equal(r.peakAtSec, null);
  assert.equal(r.trend, null);
});
