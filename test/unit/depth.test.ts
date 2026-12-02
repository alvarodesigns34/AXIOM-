import test from 'node:test';
import assert from 'node:assert/strict';
import {normalize, closeness, describe} from '../../src/perception/depth.ts';

test('normaliza la disparidad y mide la cercanía dentro de cada caja', () => {
  const width = 10, height = 10;
  // Mitad izquierda cerca (disparidad alta), mitad derecha lejos.
  const values = Float32Array.from({length: 100}, (_, i) => (i % width) < 5 ? 9 : 1);
  const near = normalize({values, width, height, ms: 0})!;
  assert.ok(near);
  assert.equal(closeness(near, width, height, {x: 0, y: 0, w: 0.5, h: 1}), 1);
  assert.equal(closeness(near, width, height, {x: 0.5, y: 0, w: 0.5, h: 1}), 0);
  assert.equal(normalize({values: new Float32Array(100).fill(3), width, height, ms: 0}), null, 'sin variación no hay mapa');
});

test('solo afirma delante/detrás con diferencias claras', () => {
  const lines = describe([
    {name: 'taza', box: {x: 0.1, y: 0.4, w: 0.2, h: 0.2}, closeness: 0.9},
    {name: 'botella', box: {x: 0.6, y: 0.3, w: 0.2, h: 0.4}, closeness: 0.3},
    {name: 'libro', box: {x: 0.65, y: 0.3, w: 0.2, h: 0.4}, closeness: 0.25},
  ]);
  assert.ok(lines.includes('Taza está delante de botella.'));
  assert.ok(!lines.some(l => l.includes('Botella está delante de libro')), 'una diferencia del 5 % no basta');
  assert.ok(lines.includes('Taza está a la izquierda de libro.'));
  assert.deepEqual(describe([{name: 'taza', box: {x: 0, y: 0, w: 1, h: 1}, closeness: 0.5}]), []);
});
