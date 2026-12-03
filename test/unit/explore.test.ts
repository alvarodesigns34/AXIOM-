/// <reference types="node" />
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {windows, suppress, refine, seeds, type Found} from '../../src/perception/windows.ts';

test('las ventanas cubren el encuadre a tres escalas y no se salen', () => {
  const ws = windows(768, 576);
  assert.equal(ws.length, 1 + 4 + 9);
  for (const w of ws) { assert.ok(w.x >= -1e-9 && w.y >= -1e-9 && w.x + w.w <= 1 + 1e-9 && w.y + w.h <= 1 + 1e-9); }
});

test('por concepto queda la ventana más convincente y la más ajustada', () => {
  const f = (conceptId: string, x: number, w: number, over: number): Found => ({conceptId, name: conceptId, box: {x, y: 0, w, h: w}, score: 0.5, over, margin: 0.1});
  const out = suppress([f('a', 0, 1, 0.3), f('a', 0.1, 0.4, 0.2), f('a', 0.12, 0.4, 0.1), f('b', 0.6, 0.4, 0.1)]);
  assert.deepEqual(out.map(o => [o.conceptId, o.box.x]), [['a', 0.1], ['b', 0.6]]);
});

test('el refinado mira alrededor sin salirse del encuadre y elige semillas distintas', () => {
  const r = refine({x: 0.6, y: 0, w: 0.4, h: 0.6});
  assert.ok(r.length >= 3);
  for (const b of r) assert.ok(b.x >= 0 && b.y >= 0 && b.x + b.w <= 1 + 1e-9 && b.y + b.h <= 1 + 1e-9);
  const s = seeds([{box: {x: 0, y: 0, w: 0.4, h: 0.4}, conceptId: 'a', over: -0.02}, {box: {x: 0.05, y: 0, w: 0.4, h: 0.4}, conceptId: 'a', over: -0.05},
    {box: {x: 0.6, y: 0.6, w: 0.4, h: 0.4}, conceptId: 'a', over: -0.08}]);
  assert.equal(s.length, 2);
});

test('dos ventanas del mismo concepto sobre el mismo objeto se quedan en la más ajustada', () => {
  const f = (x: number, y: number, w: number, h: number, over: number): Found => ({conceptId: 'a', name: 'a', box: {x, y, w, h}, score: 0.5, over, margin: 0.1});
  const out = suppress([f(0, 0.3, 0.27, 0.4, 0.2), f(0.16, 0.45, 0.15, 0.22, 0.19)]);
  assert.deepEqual(out.map(o => o.box.x), [0.16]);
});
