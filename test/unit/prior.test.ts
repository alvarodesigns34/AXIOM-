/// <reference types="node" />
// Conocimiento previo T1: paridad con la referencia de Python, integridad de la cabeza y reglas de la interfaz.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {loadHead, suggest, priorHint, priorDisplay, type HeadFile, type PriorHead} from '../../src/perception/prior.ts';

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
    assert.ok(typeof r.margin === 'number' && Number.isFinite(r.margin));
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

test('priorDisplay distingue nivel fuerte, sugerencia suave y respeta la memoria personal', () => {
  const label = (id: string) => id;
  assert.equal(priorDisplay(true, {conceptId: 'mio'}, {classId: 'taza', best: 'taza', score: 4, confidence: 0.98, margin: 2}, label), null);
  const strong = priorDisplay(true, {conceptId: null}, {classId: 'taza', best: 'taza', score: 4, confidence: 0.95, margin: 2}, label);
  assert.equal(strong?.tier, 'strong');
  assert.equal(strong?.text, 'Parece taza');
  const soft = priorDisplay(true, {conceptId: null}, {classId: null, best: 'raton', score: 2.5, confidence: 0.75, margin: 1.1}, label);
  assert.equal(soft?.tier, 'soft');
  assert.equal(soft?.text, '¿raton?');
  assert.equal(priorDisplay(true, {conceptId: null}, {classId: null, best: 'raton', score: 1.0, confidence: 0.55, margin: 1.5}, label), null);
  assert.equal(priorDisplay(true, {conceptId: null}, {classId: null, best: 'raton', score: 2.5, confidence: 0.75, margin: 0.3}, label), null);
});

test('setPriorEnabled resuelve llamadas concurrentes sin abortar y recupera tras cancelar o fallar', async () => {
  const {setPriorEnabled, priorActive, priorState} = await import('../../src/perception/experimental.ts');
  await setPriorEnabled(false);
  const headFile = fixture.cabezas[0]!;
  let headFetches = 0;
  let resolveFetch!: () => void;
  const gate = new Promise<void>(r => { resolveFetch = r; });

  const slowFetcher = (async (url: string | URL | Request) => {
    const s = String(url);
    if (s.includes('head')) {
      headFetches++;
      await gate;
      return new Response(JSON.stringify(headFile), {status: 200});
    }
    return new Response(JSON.stringify({taza: 'taza'}), {status: 200});
  }) as typeof fetch;

  const pub = {url: 'head.json', names: 'names.json', id: headFile.id};
  // Dos llamadas concurrentes simultáneas (el antiguo bug incrementaba generation y dejaba cargando eternamente)
  const p1 = setPriorEnabled(true, pub, slowFetcher, async () => {});
  const p2 = setPriorEnabled(true, pub, slowFetcher, async () => {});
  assert.equal(priorState.value.state, 'cargando');
  resolveFetch();
  await Promise.all([p1, p2]);
  assert.equal(headFetches, 1, 'solo descarga una vez aunque se invoque en paralelo');
  assert.equal(priorActive(), true);
  assert.equal(priorState.value.state, 'listo');

  // Cancelar en vuelo y reactivar
  await setPriorEnabled(false);
  assert.equal(priorActive(), false);
  let failOnce = true;
  const flakyFetcher = (async (url: string | URL | Request) => {
    if (String(url).includes('head') && failOnce) {
      failOnce = false;
      return new Response('err', {status: 503});
    }
    return new Response(JSON.stringify(String(url).includes('head') ? headFile : {taza: 'taza'}), {status: 200});
  }) as typeof fetch;
  await setPriorEnabled(true, pub, flakyFetcher, async () => {});
  assert.equal(priorState.value.state, 'error');
  await setPriorEnabled(true, pub, flakyFetcher, async () => {});
  assert.equal(priorState.value.state, 'listo');
  assert.equal(priorActive(), true);
  await setPriorEnabled(false);
});
