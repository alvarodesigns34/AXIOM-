/// <reference types="node" />
// Verificación local de cifras de la IA y corrección automática en el agente investigador.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {auditNumbers, buildVerificationReport, collectKnownNumbers, extractNumbers, isSupported} from '../../src/intelligence/verify.ts';
import {runMistralAgent} from '../../src/intelligence/agent.ts';
import type {SessionRecord} from '../../src/intelligence/types.ts';

test('extrae cifras en español con coma decimal y porcentajes', () => {
  const got = extractNumbers('La velocidad fue 0,22 m/s, un 64 % menos, en 12,5 s (z = -3.1).').map(n => n.raw);
  assert.deepEqual(got, ['0,22', '64 %', '12,5', '-3.1']);
});

test('admite redondeos y porcentaje ↔ fracción, y rechaza cifras inventadas', () => {
  const known = collectKnownNumbers({speed: 0.2231, drop: -0.64, n: 14, nota: 'tardó 2.80 s'});
  assert.ok(isSupported(0.22, false, known), '0,22 ≈ 0,2231');
  assert.ok(isSupported(64, true, [0.64]), '64 % ≈ 0,64');
  assert.ok(isSupported(2.8, false, known), 'cifra presente en un texto de la herramienta');
  assert.equal(isSupported(37.5, false, known), false, 'cifra que no aparece en ningún dato');
});

test('ignora cifras triviales, años y las que ya estaban en la pregunta', () => {
  const audit = auditNumbers(['En 2026 hubo 3 sesiones y 45 cruces; la media fue 7,9.'], [7.9], '¿Cuántos cruces hubo, 45?');
  assert.deepEqual(audit, {supported: ['7,9'], unsupported: []});
});

test('el informe pondera cifras y citas', () => {
  const r = buildVerificationReport({supported: ['0,22', '14'], unsupported: ['37,5']}, 2, 1);
  assert.ok(r.score > 0.5 && r.score < 0.8, `puntuación ${r.score}`);
  assert.match(r.label, /2\/3 cifras comprobadas/);
  assert.match(r.label, /sin respaldo: 37,5/);
});

function session(id: string, objectCount: number): SessionRecord {
  return {
    id, title: id, sceneTag: 'pasillo', mode: 'observe', startedAt: 0, endedAt: 60_000, durationSec: 60, calibrated: false,
    zones: [], trajectories: [], events: [],
    summary: {objectCount, eventCount: 0, anomalyCount: 0, maxChangeScore: 0.1, headline: `${objectCount} elementos`},
    updatedAt: 0,
  } as unknown as SessionRecord;
}

test('el agente pide una corrección cuando Mistral inventa una cifra y marca la respuesta como corregida', async () => {
  const sessions = [session('s-1', 14), session('s-2', 13), session('s-3', 6)];
  const answers = [
    {answer: 'El recuento cayó a 3,7 elementos por minuto en s-3.', findings: ['Caída de 41,3 % sin causa clara']},
    {answer: 'El recuento cayó de 14 a 6 elementos en s-3.', findings: ['Caída concentrada en s-3']},
  ];
  const traces: string[][] = [];
  let calls = 0;
  const caller = async (_q: string, ctx: unknown) => {
    traces.push(((ctx as {traza_herramientas: {herramienta: string}[]}).traza_herramientas).map(t => t.herramienta));
    const a = answers[Math.min(calls++, answers.length - 1)]!;
    return {model: 'mistral-large-4-0', cached: false, cost: 200, answer: {
      action: 'final' as const, tool_calls: [], answer: a.answer, confidence: 'media' as const, findings: a.findings,
      evidence_refs: [{session_id: 's-3', at_sec: '30', metric: 'objectCount', note: 'Sesión con menos elementos'}],
      uncertainty: '', hypotheses: [], next_observation: '', refusal: ''}};
  };
  const out = await runMistralAgent('¿Por qué bajó el recuento?', {sessions, sources: [], rules: [], hypotheses: []}, {caller});
  assert.equal(calls, 2, 'una sola ronda de corrección');
  assert.ok(traces[1]!.includes('verificador_local'), 'la corrección llega a Mistral como resultado del verificador local');
  assert.equal(out.result.answer, 'El recuento cayó de 14 a 6 elementos en s-3.');
  assert.equal(out.result.verification?.corrected, true);
  assert.deepEqual(out.result.verification?.unsupported, []);
  assert.ok((out.result.verification?.score ?? 0) >= 0.85);
});

test('si la cifra sigue sin respaldo tras corregir, se avisa al usuario en la incertidumbre', async () => {
  const sessions = [session('s-1', 14), session('s-2', 13)];
  const caller = async () => ({model: 'mistral-large-4-0', cached: false, cost: 200, answer: {
    action: 'final' as const, tool_calls: [], answer: 'Hubo 37,5 elementos de media.', confidence: 'baja' as const, findings: [],
    evidence_refs: [], uncertainty: 'Pocas sesiones.', hypotheses: [], next_observation: '', refusal: ''}});
  const out = await runMistralAgent('¿Cuántos elementos hay de media?', {sessions, sources: [], rules: [], hypotheses: []}, {caller});
  assert.deepEqual(out.result.verification?.unsupported, ['37,5']);
  assert.match(out.result.uncertainty ?? '', /sin respaldo.*37,5/);
});

test('el agente no repite herramientas ya ejecutadas y cierra si un paso es todo repetición', async () => {
  const sessions = [session('s-1', 14), session('s-2', 13)];
  const contexts: {es_ultimo_paso: boolean; traza_herramientas: {herramienta: string; razon: string}[]}[] = [];
  const pedir = {action: 'call_tools' as const, tool_calls: [{name: 'list_sessions', args_json: '{"b":1,"a":2}', reason: 'ver sesiones'}],
    answer: '', confidence: 'baja' as const, findings: [], evidence_refs: [], uncertainty: '', hypotheses: [], next_observation: '', refusal: ''};
  const repetir = {...pedir, tool_calls: [{name: 'list_sessions', args_json: '{"a":2,"b":1}', reason: 'otra vez'}]};
  const final = {...pedir, action: 'final' as const, tool_calls: [], answer: 'Hay dos sesiones.', uncertainty: 'Pocas sesiones.'};
  const caller = async (_q: string, ctx: unknown) => {
    contexts.push(ctx as (typeof contexts)[number]);
    const n = contexts.length;
    // Tras forzar el cierre, el agente que obedece responde final; si pidiera herramientas otra vez, no se ejecutarían.
    return {model: 'mistral-large-4-0', cached: false, cost: 100, answer: n === 1 ? pedir : n === 2 ? repetir : final};
  };
  const out = await runMistralAgent('¿Cuántas sesiones hay?', {sessions, sources: [], rules: [], hypotheses: []}, {caller, maxSteps: 5});
  assert.equal(contexts.length, 3, 'tras un paso repetido, el siguiente es el último');
  assert.equal(contexts[2]!.es_ultimo_paso, true);
  const ejecutadas = out.result.toolsUsed?.filter(t => t.name === 'list_sessions') ?? [];
  assert.equal(ejecutadas.length, 1, 'list_sessions se ejecuta una sola vez');
  assert.ok(contexts[2]!.traza_herramientas.some(t => /Repetida/.test(t.razon)), 'Mistral ve que la llamada se reutilizó');
});
