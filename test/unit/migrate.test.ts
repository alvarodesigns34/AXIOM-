/// <reference types="node" />
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {convertLegacy} from '../../src/memory/migrate.ts';
import {validateRemote} from '../../src/cloud/validate.ts';

const vector = Array.from({length: 1024}, (_, i) => Math.sin(i));
const jpeg = 'data:image/jpeg;base64,' + 'A'.repeat(400);

test('convierte la memoria 0.3 sin perder recortes ni hechos, con registros válidos para sincronizar', () => {
  const out = convertLegacy([
    {id: 'a1', label: 'Taza ', session: 's1', split: 'train', vector, image: jpeg, createdAt: 5},
    {id: 'a2', label: 'taza', session: 's2', split: 'test', vector},
    {id: 'b1', label: 'Mi llave', session: 's1', split: 'train', vector, kind: 'instance', negative: true},
    {id: 'bad', label: '', session: 's1', vector}
  ] as never, [{subject: 'Taza', relation: 'se usa para', object: 'beber'}, {subject: 'Mi llave', relation: 'tiene la propiedad', object: 'metálica'},
    {subject: 'x', relation: 'inventada', object: 'y'}], 1000);
  assert.equal(out.concepts.length, 2, 'las etiquetas se agrupan sin distinguir mayúsculas ni espacios');
  assert.equal(out.examples.length, 3);
  assert.equal(out.examples.filter(e => e.thumb).length, 1);
  assert.equal(out.examples.find(e => e.id.includes('b1'))?.negative, true);
  assert.equal(out.concepts.find(c => c.name === 'Mi llave')?.kind, 'instance');
  assert.deepEqual(out.facts.map(f => f.relation), ['se_usa_para', 'relacionado_con']);
  assert.equal(out.facts[1]!.object, 'propiedad: metálica');
  for (const c of out.concepts) assert.ok(validateRemote('concept', c.id, c), 'concepto ' + c.id);
  for (const e of out.examples) assert.ok(validateRemote('example', e.id, e), 'ejemplo ' + e.id);
  for (const f of out.facts) assert.ok(validateRemote('fact', f.id, f), 'hecho ' + f.id);
  const again = convertLegacy([{id: 'a1', label: 'taza', session: 's1', vector}] as never, [{subject: 'taza', relation: 'se usa para', object: 'beber'}], 2000);
  assert.equal(again.concepts[0]!.id, out.concepts.find(c => c.name === 'Taza')!.id, 'importar dos veces no duplica conceptos');
  assert.equal(again.facts[0]!.id, out.facts[0]!.id, 'ni hechos');
});
