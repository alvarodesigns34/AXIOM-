/// <reference types="node" />
// Selección de vistas en la captura guiada: descarta movidas y repetidas, reconoce perspectivas nuevas y avisa
// de un fondo idéntico en todas las vistas.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {CaptureSelector, borderHistogram} from '../../src/learning/capture.ts';
import {decode} from '../../src/learning/vec.ts';

const fixture = JSON.parse(readFileSync(new URL('../fixtures/engine-parity.json', import.meta.url), 'utf8'));
const vs = fixture.samples.map((s: {vector: string; conceptId: string}) => ({v: decode(s.vector), c: s.conceptId}));

test('la misma vista repetida no se guarda dos veces y una vista movida se descarta', () => {
  const sel = new CaptureSelector();
  const v = vs[0].v;
  assert.equal(sel.consider({vector: v, sharpness: 100}).verdict, 'accepted');
  assert.equal(sel.consider({vector: v, sharpness: 100}).verdict, 'redundant');
  assert.equal(sel.consider({vector: vs[1].v, sharpness: 100}).verdict === 'blurry', false);
  assert.equal(sel.consider({vector: vs[2].v, sharpness: 10}).verdict, 'blurry');
  assert.equal(sel.status().blurry, 1);
});

test('las vistas de otros objetos cuentan como perspectivas nuevas y la diversidad baja', () => {
  const sel = new CaptureSelector();
  const distinct = [...new Map(vs.map((x: {v: Float32Array; c: string}) => [x.c, x.v])).values()] as Float32Array[];
  distinct.forEach(v => sel.consider({vector: v, sharpness: 100}));
  assert.ok(sel.status().novel >= distinct.length - 2);
  assert.ok((sel.diversity() ?? 1) < 0.6);
});

test('termina cuando hay suficientes vistas o girar ya no aporta', () => {
  const sel = new CaptureSelector();
  const same = vs.filter((x: {c: string}) => x.c === vs[0].c).map((x: {v: Float32Array}) => x.v);
  for (let i = 0; i < 20; i++) sel.consider({vector: same[i % same.length], sharpness: 100});
  const st = sel.status();
  assert.ok(st.stalled, 'detecta que las últimas vistas no aportan');
  assert.ok(st.advice.some(a => /parecen|parecidas|Suficiente/.test(a)));
});

test('detecta que todas las vistas comparten el mismo fondo', () => {
  const size = 20, px = new Uint8ClampedArray(size * size * 4).fill(200);
  const h = borderHistogram(px, size);
  assert.ok(Math.abs(h.reduce((a, b) => a + b, 0) - 1) < 1e-9);
  const sel = new CaptureSelector();
  const distinct = [...new Map(vs.map((x: {v: Float32Array; c: string}) => [x.c, x.v])).values()] as Float32Array[];
  distinct.slice(0, 5).forEach(v => sel.consider({vector: v, sharpness: 100, border: h}));
  assert.ok(sel.sameBackground());
  assert.ok(sel.status().advice.some(a => /mismo fondo/.test(a)));
});
