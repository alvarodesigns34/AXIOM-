import {test} from 'node:test';
import assert from 'node:assert/strict';
import {ProvisionalLedger} from '../../src/intelligence/progressive.ts';

test('un concepto visto una sola vez no llega a observación provisional', () => {
  const l = new ProvisionalLedger();
  l.addConcepts(0, [{name: 'mesa', p: 0.9}]);
  assert.equal(l.observations().length, 0);
  assert.equal(l.current().length, 0);
});

test('un concepto sostenido forma un intervalo con su apoyo y probabilidad media', () => {
  const l = new ProvisionalLedger();
  l.addConcepts(0, [{name: 'mesa', p: 0.8}]);
  l.addConcepts(4, [{name: 'mesa', p: 0.6}, {name: 'silla', p: 0.3}]);
  l.addConcepts(8, [{name: 'mesa', p: 0.7}]);
  const obs = l.observations();
  assert.equal(obs.length, 1);
  assert.equal(obs[0]!.text, 'Se ve: mesa');
  assert.equal(obs[0]!.startSec, 0);
  assert.equal(obs[0]!.endSec, 8);
  assert.equal(obs[0]!.support, 3);
  assert.ok(Math.abs(obs[0]!.meanP! - 0.7) < 1e-9);
  assert.equal(obs[0]!.status, 'provisional');
});

test('un hueco largo parte el concepto en dos intervalos', () => {
  const l = new ProvisionalLedger();
  for (const t of [0, 4]) l.addConcepts(t, [{name: 'perro', p: 0.9}]);
  for (const t of [8, 12, 16, 20]) l.addConcepts(t, []);
  for (const t of [30, 34]) l.addConcepts(t, [{name: 'perro', p: 0.9}]);
  const obs = l.observations();
  assert.deepEqual(obs.map(o => [o.startSec, o.endSec]), [[0, 4], [30, 34]]);
  assert.equal(l.current().length, 1);
});

test('el movimiento de cámara se consolida por dirección', () => {
  const l = new ProvisionalLedger();
  l.addCamera(1, 'paneo a la derecha');
  l.addCamera(2, 'paneo a la derecha');
  l.addCamera(3, 'inclinación hacia abajo');
  const obs = l.observations();
  assert.equal(obs.length, 1);
  assert.equal(obs[0]!.kind, 'camara');
  assert.equal(obs[0]!.text, 'Cámara: paneo a la derecha');
});

test('los repetidos en una misma muestra no inflan el apoyo', () => {
  const l = new ProvisionalLedger();
  l.addConcepts(0, [{name: 'taza', p: 0.9}, {name: 'taza', p: 0.9}]);
  assert.equal(l.observations().length, 0);
});
