/// <reference types="node" />
// Conocimiento previo T1: paridad con la referencia de Python, integridad de la cabeza y reglas de la interfaz.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {loadHead, suggest, priorHint, type HeadFile, type PriorHead} from '../../src/perception/prior.ts';

const fixture = JSON.parse(readFileSync(new URL('../fixtures/cabeza-paridad.json', import.meta.url), 'utf8')) as {
  cabezas: HeadFile[]; casos: {cabeza: string; cls: string; clase: string | null; mejor: string; puntuacion: number; confianza: number}[];
};
const espacio = 'dinov2s-q8-cls-v1';

function decodeLE(text: string): Float32Array {
  const b = Buffer.from(text, 'base64');
  return new Float32Array(b.buffer.slice(b.byteOffset, b.byteOffset + b.length));
}

test('la app reproduce la referencia de Python en todas las cabezas y entradas', async () => {
  const heads = new Map<string, PriorHead>();
  for (const h of fixture.cabezas) heads.set(h.id, await loadHead(h, {espacio, taxonomia: '1.0.0'}));
  assert.equal(fixture.casos.length, 21);
  for (const c of fixture.casos) {
    const r = suggest(heads.get(c.cabeza)!, decodeLE(c.cls));
    assert.equal(r.classId, c.clase, c.cabeza);
    assert.equal(r.best, c.mejor);
    assert.ok(Math.abs(r.score - c.puntuacion) < 1e-6, `${r.score} ≠ ${c.puntuacion}`);
    assert.ok(Math.abs(r.confidence - c.confianza) < 1e-6);
  }
});

test('rechaza cabezas dañadas, de otro espacio o de otra taxonomía', async () => {
  const h = fixture.cabezas[0]!;
  const danada = {...h, pesos: {...h.pesos, sha256: '0'.repeat(64)}};
  await assert.rejects(loadHead(danada, {espacio}), /dañados/);
  await assert.rejects(loadHead(h, {espacio: 'otro-espacio'}), /espacio/);
  await assert.rejects(loadHead(h, {espacio, taxonomia: '2.0.0'}), /taxonomía/);
  await assert.rejects(loadHead({...h, formato: 'x'}, {espacio}), /Formato/);
  await assert.rejects(loadHead({...h, clases: h.clases.slice(1)}, {espacio}), /Forma/);
  const head = await loadHead(h, {espacio});
  assert.throws(() => suggest(head, new Float32Array(10)), /Dimensión/);
});

test('la hipótesis solo aparece con el ajuste experimental y nunca por encima de lo enseñado', async () => {
  const head = await loadHead(fixture.cabezas[0]!, {espacio});
  const caso = fixture.casos.find(c => c.cabeza === head.id && c.clase === 'taza')!;
  const s = suggest(head, decodeLE(caso.cls));
  const label = (id: string) => (id === 'taza' ? 'una taza' : id);
  assert.equal(priorHint(false, {conceptId: null}, s, label), null);
  assert.equal(priorHint(true, {conceptId: 'mi-taza-azul'}, s, label), null);
  assert.equal(priorHint(true, {conceptId: null}, s, label), 'parece una taza');
  assert.equal(priorHint(true, {conceptId: null}, {...s, classId: null}, label), null);
  assert.equal(priorHint(true, {conceptId: null}, null, label), null);
});
