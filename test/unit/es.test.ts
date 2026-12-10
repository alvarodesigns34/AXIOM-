import test from 'node:test';
import assert from 'node:assert/strict';
import {deci, num} from '../../src/intelligence/es.ts';

test('formato español: coma decimal sin tocar versiones ni fechas', () => {
  assert.equal(num(1.25, 1), '1,3');
  assert.equal(num(-0.5, 2), '-0,50');
  assert.equal(num(12, 0), '12');
  assert.equal(deci('velocidad 0.42 m/s en 3.5 s'), 'velocidad 0,42 m/s en 3,5 s');
  assert.equal(deci('cabeza 1.1.0 del 10.12.2026'), 'cabeza 1.1.0 del 10.12.2026');
  assert.equal(deci('fin de frase. 3 objetos'), 'fin de frase. 3 objetos');
});
