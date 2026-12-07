/// <reference types="node" />
// Modelos experimentales (T1): carga perezosa, cabeza dañada rechazada, hipótesis solo con cabeza y lo enseñado gana.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {setPriorEnabled, priorState, priorFor, priorText, priorName, priorNeedsDedicatedExtractor, PUBLISHED, _setHeadForTest} from '../../src/perception/experimental.ts';

const fixture = JSON.parse(readFileSync(new URL('../fixtures/cabeza-paridad.json', import.meta.url), 'utf8'));
const head = fixture.cabezas.find((c: any) => c.umbral !== null);
const respond = (body: unknown, ok = true) => Promise.resolve({ok, json: () => Promise.resolve(body)} as Response);

test('sin modelo publicado, activar el ajuste no descarga nada y lo explica', async () => {
  let calls = 0;
  await setPriorEnabled(true, null, (() => { calls++; return respond({}); }) as typeof fetch);
  assert.equal(calls, 0);
  assert.equal(priorState.value.state, 'no_disponible');
});

test('una cabeza válida se carga al activarlo y se descarta al desactivarlo', async () => {
  const fetcher = ((url: string) => respond(url.endsWith('nombres.json') ? {taza: 'taza'} : head)) as typeof fetch;
  await setPriorEnabled(true, {url: 'h.json', names: 'nombres.json', id: 'x'}, fetcher);
  assert.equal(priorState.value.state, 'listo');
  assert.ok(priorFor(new Float32Array(head.dimension).fill(0.01)) !== null);
  await setPriorEnabled(false);
  assert.equal(priorState.value.state, 'apagado');
  assert.equal(priorFor(new Float32Array(head.dimension)), null);
});

test('la cabeza T4 publicada carga sus 90 categorías en español y declara extractor dedicado', async () => {
  assert.ok(PUBLISHED !== null);
  const pub = PUBLISHED;
  const t4Head = JSON.parse(readFileSync(new URL('../../public/' + pub.url, import.meta.url), 'utf8'));
  const t4Names = JSON.parse(readFileSync(new URL('../../public/' + pub.names, import.meta.url), 'utf8'));
  let prepared = 0;
  const fetcher = ((url: string) => respond(url === pub.names ? t4Names : t4Head)) as typeof fetch;
  await setPriorEnabled(true, pub, fetcher, async () => { prepared++; });
  assert.equal(priorState.value.state, 'listo');
  assert.equal(prepared, 1);
  assert.equal(priorNeedsDedicatedExtractor(), true);
  assert.equal(Object.keys(t4Names).length, 90);
  assert.equal(priorName('planta'), 'planta en maceta');
  assert.equal(priorName('auriculares'), 'auriculares');
  assert.equal(priorName('mando'), 'mando a distancia');
  const sug = priorFor(new Float32Array(384), new Float32Array(384).fill(0.05));
  assert.ok(sug !== null);
  assert.equal(typeof sug.margin, 'number');
  await setPriorEnabled(false);
  assert.equal(priorNeedsDedicatedExtractor(), false);
});

test('una cabeza dañada no se usa', async () => {
  const roto = {...head, pesos: {...head.pesos, sha256: '0'.repeat(64)}};
  await setPriorEnabled(true, {url: 'h.json', names: 'n.json', id: 'x'}, (() => respond(roto)) as typeof fetch);
  assert.equal(priorState.value.state, 'error');
  assert.equal(priorFor(new Float32Array(head.dimension)), null);
});

test('la hipótesis solo aparece con cabeza, sin abstención y si el usuario no reconoce un concepto suyo', async () => {
  await _setHeadForTest(head, {[head.clases[0]]: 'taza'});
  const s = {classId: head.clases[0], best: head.clases[0], score: 1, confidence: 0.9};
  assert.equal(priorText(s, null), 'parece «taza»');
  assert.equal(priorText(s, 'mi-concepto'), null, 'lo enseñado gana');
  assert.equal(priorText({...s, classId: null}, null), null, 'abstención');
  await _setHeadForTest(null);
  assert.equal(priorText(s, null), null, 'sin cabeza no se muestra nada');
});
