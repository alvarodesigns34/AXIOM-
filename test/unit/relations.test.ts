// Relaciones espaciales: misma lógica que la evaluada en experiments/relaciones/evaluar.py.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {relationBetween, sceneRelations, describeRelation} from '../../src/perception/relations.ts';

const o = (label: string, x: number, y: number, w: number, h: number) => ({label, box: {x, y, w, h}});

test('dentro de un contenedor y encima de una superficie (probable)', () => {
  assert.equal(relationBetween(o('planta', .4, .2, .2, .3), o('maceta', .3, .1, .4, .6))?.kind, 'dentro_de');
  const r = relationBetween(o('taza', .4, .3, .1, .1), o('mesa', .1, .25, .8, .6))!;
  assert.equal(r.kind, 'encima_de');
  assert.equal(describeRelation(r), 'taza encima de mesa (probable)');
});

test('sin tipo conocido no afirma ni dentro ni encima', () => {
  assert.equal(relationBetween(o('libro', .4, .3, .1, .1), o('televisor', .1, .2, .8, .6)), null);
});

test('objeto en la parte baja de una superficie no está encima', () => {
  assert.equal(relationBetween(o('taza', .4, .75, .1, .1), o('mesa', .1, .2, .8, .7)), null);
});

test('la escena da primero contención y apoyo, sin duplicados simétricos', () => {
  const rs = sceneRelations([o('taza', .4, .3, .1, .1), o('mesa', .1, .25, .8, .6), o('portátil', .0, .3, .08, .1)]);
  assert.equal(rs[0]!.kind, 'encima_de');
  assert.equal(rs.filter(r => r.kind === 'a_la_izquierda_de').length, 2);
  assert.ok(rs.every(r => r.kind !== 'a_la_derecha_de'));
});
