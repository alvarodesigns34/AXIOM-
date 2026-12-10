/// <reference types="node" />
// Fase B: cronología local de grabaciones (tramos, inventario, instantes de las hojas de contacto) y las cuatro
// herramientas de vídeo del agente (cronología, inventario, búsqueda entre grabaciones y fotogramas).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {buildInventory, pickContactTimes, pickRefinements, sampleWeights, scanForModel, segmentTimeline, stampFor} from '../../src/intelligence/videoscan.ts';
import {runTool, TOOL_CATALOG} from '../../src/intelligence/tools.ts';
import {localVideoSections} from '../../src/intelligence/briefing.ts';
import type {SessionRecord, VideoScan, VideoScanSample} from '../../src/intelligence/types.ts';

const samples: VideoScanSample[] = [
  {t: 0.5, luma: 0.5, motion: 0, objects: [['taza', 1]]},
  {t: 1.5, luma: 0.5, motion: 0.001, objects: [['taza', 1]]},
  {t: 2.5, luma: 0.5, motion: 0.06, objects: [['taza', 1], ['gato', 1]]},
  {t: 3.5, luma: 0.5, motion: 0.07, objects: [['gato', 2]]},
  {t: 4.5, luma: 0.05, motion: 0.002, objects: []},
  {t: 5.5, luma: 0.5, motion: 0.3, objects: [['silla', 1]], cut: true},
];
const scan: VideoScan = {version: 1, createdAt: 0, durationSec: 6, stepSec: 1, detector: 'prueba', samples,
  inventory: buildInventory(samples), segments: segmentTimeline(samples)};

function session(id: string, extra: Partial<SessionRecord> = {}): SessionRecord {
  return {id, title: 'Grabación ' + id, sceneTag: 'mesa', mode: 'observe', privacyMode: 'personal', startedAt: 1, endedAt: 2,
    durationSec: 6, calibrated: false, zones: [], trajectories: [], events: [],
    summary: {objectCount: 0, eventCount: 0, anomalyCount: 0, changeScore: 0, headline: ''}, updatedAt: 1, ...extra} as SessionRecord;
}

test('marca de tiempo legible para imprimir en las viñetas', () => {
  assert.equal(stampFor(4.26), '4,3 s');
  assert.equal(stampFor(65.2), '1:05,2');
});

test('la cronología se divide en calma, actividad, oscuridad y cortes de plano', () => {
  const kinds = scan.segments.map(s => s.kind);
  assert.deepEqual(kinds, ['calma', 'actividad', 'oscuro', 'corte']);
  assert.equal(scan.segments[1]!.startSec, 2.5);
  assert.equal(scan.segments[1]!.endSec, 3.5);
});

test('el inventario guarda primera y última aparición, presencia y máximo simultáneo', () => {
  const gato = scan.inventory.find(i => i.label === 'gato')!;
  assert.equal(gato.firstSec, 2.5);
  assert.equal(gato.lastSec, 3.5);
  assert.equal(gato.maxCount, 2);
  assert.equal(scan.inventory[0]!.label, 'taza'); // la más presente primero
  assert.equal(scan.inventory[0]!.presence, 0.5);
});

test('los instantes de las hojas de contacto cubren el vídeo, incluyen eventos y no se repiten', () => {
  const t = pickContactTimes(60, 12, [30.1, 30.2, 59.99]);
  assert.equal(t.length, 12);
  assert.ok(t.some(x => Math.abs(x - 30.1) < 0.01), 'incluye el evento');
  assert.ok(t[0]! < 5 && t.at(-1)! > 55, 'cubre principio y final');
  for (let i = 1; i < t.length; i++) assert.ok(t[i]! - t[i - 1]! >= 0.5, 'sin viñetas casi idénticas');
  assert.ok(t.every(x => x >= 0 && x <= 60));
  assert.equal(pickContactTimes(2, 12).length <= 12, true);
});

test('el resumen para Mistral es compacto y sin imágenes', () => {
  const m = scanForModel(scan);
  assert.equal(m.cronologia.length, 6);
  assert.equal(m.cronologia[3]!.obj, 'gato×2');
  assert.equal(m.inventario[0]!.objeto, 'taza');
  assert.ok(!JSON.stringify(m).includes('data:image'));
});

test('capítulos e inventario locales del informe salen de la cronología', () => {
  const sec = localVideoSections(scan);
  assert.ok(sec.chapters!.length >= 3);
  assert.equal(sec.chapters![0]!.title, 'Calma');
  assert.ok(sec.chapters!.some(c => c.summary.includes('gato')));
  assert.equal(sec.objectInventory!.find(o => o.name === 'gato')!.note, 'hasta 2 a la vez');
});

test('herramientas de vídeo del agente: cronología, inventario, búsqueda global y fotogramas', () => {
  assert.equal(TOOL_CATALOG.length, 18);
  const ctx = {sessions: [session('a', {videoScan: scan}), session('b', {events: [{id: 'e', atSec: 2, kind: 'note', title: 'Aparece un gato', detail: '', severity: 'info'} as never]}),
    session('c', {privacyMode: 'aggregate'})], sources: [], rules: [], hypotheses: []};
  const tl = runTool('search_timeline', {session_id: 'a', query: 'gato'}, ctx);
  assert.equal(tl.ok, true);
  assert.equal((tl.data['total'] as number), 2);
  assert.equal(tl.evidence[0]!.atSec, 2.5);
  assert.equal(runTool('search_timeline', {session_id: 'a', query: 'oscuro'}, ctx).data['total'], 1);
  const inv = runTool('inventory_objects', {session_id: 'a'}, ctx);
  assert.match(inv.summary, /taza/);
  assert.equal(runTool('inventory_objects', {session_id: 'b'}, ctx).ok, false, 'sin cronología lo dice');
  const all = runTool('search_all_recordings', {query: 'gato'}, ctx);
  assert.equal((all.data['coincidencias'] as unknown[]).length, 2);
  const vf = runTool('view_frames', {session_id: 'a', seconds: [1, 3, 99]}, ctx);
  assert.deepEqual(vf.data['seconds'], [1, 3], 'descarta instantes fuera de la duración');
  assert.equal(runTool('view_frames', {session_id: 'c', seconds: [1]}, ctx).ok, false, 'Calle agregada: nunca fotogramas');
});

test('los conceptos de escena del vocabulario abierto entran en el inventario, el resumen para Mistral y la búsqueda', () => {
  const conEscena: VideoScanSample[] = [
    {t: 0.5, luma: 0.5, motion: 0, objects: [['bicicleta', 1]], scene: ['playa', 'bicicleta']},
    {t: 1.5, luma: 0.5, motion: 0.01, objects: [], scene: ['playa']},
    {t: 2.5, luma: 0.5, motion: 0.01, objects: []},
  ];
  const inv = buildInventory(conEscena);
  const playa = inv.find(i => i.label === 'playa')!;
  assert.equal(playa.frames, 2);
  assert.equal(inv.find(i => i.label === 'bicicleta')!.frames, 1, 'no duplica lo que ya vio el detector');
  const scan: VideoScan = {version: 1, createdAt: 1, durationSec: 3, stepSec: 1, detector: 'x', tagger: 't6-vocab-siglip2', samples: conEscena,
    inventory: inv, segments: segmentTimeline(conEscena)};
  const model = scanForModel(scan) as {cronologia: {escena?: string}[]};
  assert.equal(model.cronologia[0]!.escena, 'playa, bicicleta');
  assert.equal(model.cronologia[2]!.escena, undefined);
  const ctx = {sessions: [session('p', {videoScan: scan})], rules: [], sources: [], hypotheses: []} as unknown as Parameters<typeof runTool>[2];
  const res = runTool('search_all_recordings', {query: 'playa'}, ctx);
  assert.deepEqual((res.data['coincidencias'] as {instantes: number[]}[])[0]!.instantes, [0.5, 1.5]);
});

test('Preguntar localiza en local «¿dónde aparece…?» en todas las grabaciones', async () => {
  const {extractSearchTerm, investigateLocally} = await import('../../src/intelligence/query.ts');
  assert.equal(extractSearchTerm('¿Dónde aparece una bicicleta?'), 'bicicleta');
  assert.equal(extractSearchTerm('¿En qué grabaciones sale el gato?'), 'gato');
  assert.equal(extractSearchTerm('¿Cuándo empezó a fallar el recuento?'), null);
  assert.equal(extractSearchTerm('¿Qué pasó ayer?'), null);
  const res = investigateLocally('¿Dónde aparece el gato?', [session('a', {videoScan: scan})]);
  assert.match(res.answer, /gato/);
  assert.equal(res.toolsUsed?.[0]?.name, 'search_all_recordings');
  assert.ok(res.evidence.some(e => e.atSec === 2.5));
});

test('Muestreo adaptativo: refina primero cortes y actividad, y la presencia se pondera por tiempo', () => {
  const pares = pickRefinements(samples, 2);
  assert.equal(pares.length, 2);
  assert.deepEqual(pares[0]!.map(s => s.t), [4.5, 5.5], 'el corte de plano va primero');
  assert.ok(pares.every(([a, b]) => b.t - a.t >= 0.4));
  assert.deepEqual(pickRefinements(samples, 0), []);
  // Calma total sin cambios de objetos: nada que refinar.
  const quieto = [0.5, 1.5, 2.5].map(t => ({t, luma: 0.5, motion: 0.001, objects: [['taza', 1]] as [string, number][]}));
  assert.deepEqual(pickRefinements(quieto, 5), []);
  // Uniforme: todas las muestras pesan igual; con una muestra extra en 5,0 s, la del tramo denso pesa menos.
  assert.deepEqual(sampleWeights(samples), [1, 1, 1, 1, 1, 1]);
  assert.deepEqual(sampleWeights(samples, 6), [1, 1, 1, 1, 1, 1]);
  const densas = [...samples, {t: 5, luma: 0.5, motion: 0.2, objects: [['silla', 1]] as [string, number][], refined: true}]
    .sort((a, b) => a.t - b.t);
  const w = sampleWeights(densas, 6);
  assert.deepEqual(w.map(x => Number(x.toFixed(2))), [1, 1, 1, 1, 0.75, 0.5, 0.75]);
  // La silla ocupa 1,25 de 6 segundos muestreados, no 2 de 7 muestras.
  const silla = buildInventory(densas, 6).find(i => i.label === 'silla')!;
  assert.equal(silla.frames, 2);
  assert.equal(silla.presence, Number((1.25 / 6).toFixed(2)));
});
