import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {halfToFloat, loadVocab, vocabTags, type VocabFile} from '../../src/perception/vocab.ts';

function f16(x: number): number {
  // Conversión sencilla a media precisión para valores normales pequeños (suficiente para la prueba).
  const buf = new DataView(new ArrayBuffer(4));
  buf.setFloat32(0, x);
  const bits = buf.getUint32(0);
  const sign = (bits >>> 16) & 0x8000;
  const exp = ((bits >>> 23) & 0xff) - 127 + 15;
  const mant = (bits >>> 13) & 0x3ff;
  if (x === 0) return 0;
  return sign | (exp << 10) | mant;
}

function archivo(): VocabFile {
  const w = [1, 0, 0, 0, 1, 0, 0, 0, 1]; // 3 conceptos × 3 dimensiones
  const pesos = Buffer.alloc(w.length * 2);
  w.forEach((v, i) => pesos.writeUInt16LE(f16(v), i * 2));
  const f32 = (v: number[]) => { const b = Buffer.alloc(v.length * 4); v.forEach((x, i) => b.writeFloatLE(x, i * 4)); return b.toString('base64'); };
  return {
    formato: 'axiom3-cabeza-2', id: 'prueba', version: '1.0.0', espacio: 'siglip2-b16-q4-pooler-v1', extractor: 'siglip2-b16-q4@1.0.0',
    tipo: 'multietiqueta', dimension: 3,
    conceptos: [{id: '/m/a', es: 'taza', tipo: 'objeto', grupo: 'cocina'}, {id: '/m/b', es: 'mesa', tipo: 'objeto', grupo: 'hogar'},
      {id: '/m/c', es: 'cielo', tipo: 'escena', grupo: 'naturaleza'}],
    pesos: {codificacion: 'base64-float16-le', forma: [3, 3], datos: pesos.toString('base64'), sha256: createHash('sha256').update(pesos).digest('hex')},
    sesgo: f32([0, 0, 0]), umbrales: f32([0.5, 0.5, 0.95]),
    procedencia: {receta: 'prueba', commit: 'abcdef0', datos: 'sintéticos'}, metricas: {},
  };
}

test('media precisión: valores normales, cero y subnormales', () => {
  assert.equal(halfToFloat(0x3c00), 1);
  assert.equal(halfToFloat(0xc000), -2);
  assert.equal(halfToFloat(0), 0);
  assert.ok(Math.abs(halfToFloat(0x0001) - 2 ** -24) < 1e-12);
});

test('vocabulario: etiquetas sobre su umbral, ordenadas y con exclusión', async () => {
  const head = await loadVocab(archivo());
  const tags = vocabTags(head, new Float32Array([0.8, 0.6, 0.1]));
  assert.deepEqual(tags.map(t => t.name), ['taza', 'mesa']); // cielo no supera su umbral exigente
  assert.ok(tags[0]!.p > tags[1]!.p);
  assert.deepEqual(vocabTags(head, new Float32Array([0.8, 0.6, 0.1]), 6, new Set(['taza'])).map(t => t.name), ['mesa']);
  assert.deepEqual(vocabTags(head, new Float32Array([1, 0])), []); // dimensión distinta: no responde
});

test('vocabulario dañado o de otro espacio no se carga', async () => {
  const dañado = archivo();
  dañado.pesos.sha256 = '0'.repeat(64);
  await assert.rejects(loadVocab(dañado), /integridad/);
  const otro = archivo();
  otro.espacio = 'dinov2s-q8-cls-v1';
  await assert.rejects(loadVocab(otro), /espacio/);
});
