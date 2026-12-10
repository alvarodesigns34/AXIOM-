// Evaluación integral sobre escenas nuevas (fuera de la demo), preguntas imprevistas,
// herramientas componibles, agente multipaso Mistral, grafo de conocimiento y ciclos de aprendizaje reales con rollback.
import test from 'node:test';
import assert from 'node:assert/strict';
import type {DataSourceRecord, HardCaseRecord, SessionRecord, WatchRule} from '../../src/intelligence/types.ts';
import {investigateLocally} from '../../src/intelligence/query.ts';
import {runMistralAgent} from '../../src/intelligence/agent.ts';
import {buildKnowledgeGraph} from '../../src/intelligence/ontology.ts';
import {frameChangeScore, frameShakeScore} from '../../src/lab/physics.ts';
import {
  sessions, rules, hardCases, learnings, sources, hypotheses,
  runLearningCycle, adoptLearningCycle, revertLearningCycle,
} from '../../src/intelligence/store.ts';
import {runtimePolicy, _resetRuntimePolicyForTest} from '../../src/intelligence/runtime.ts';
import {priorVisual, _setHeadForTest} from '../../src/perception/experimental.ts';
import {Tracker} from '../../src/perception/tracking.ts';
import {readFileSync} from 'node:fs';
import type {HeadFile} from '../../src/perception/prior.ts';

function makeStreetSessions(): {streetSessions: SessionRecord[]; lightCsv: DataSourceRecord} {
  const base = Date.now() - 6 * 3600_000;
  // Primeras 3 sesiones: recuento normal (~14 objetos), luz estable (~450 lux).
  // A partir de la sesión 4: cae el recuento (~5 objetos) y sube el cambio de escena / cae la luz (~110 lux).
  const specs = [
    {id: 'pasillo-1', title: 'Pasillo · 09:00', count: 14, change: 0.14, anom: 0, lux: 460},
    {id: 'pasillo-2', title: 'Pasillo · 10:00', count: 15, change: 0.15, anom: 0, lux: 445},
    {id: 'pasillo-3', title: 'Pasillo · 11:00', count: 13, change: 0.16, anom: 0, lux: 430},
    {id: 'pasillo-4', title: 'Pasillo · 12:00 (contraluz)', count: 5, change: 0.36, anom: 2, lux: 120},
    {id: 'pasillo-5', title: 'Pasillo · 13:00 (contraluz)', count: 4, change: 0.39, anom: 2, lux: 105},
    {id: 'pasillo-6', title: 'Pasillo · 14:00 (contraluz)', count: 6, change: 0.35, anom: 1, lux: 115},
  ];
  const streetSessions: SessionRecord[] = specs.map((sp, i) => ({
    id: sp.id,
    title: sp.title,
    sceneTag: 'pasillo-agregado',
    mode: 'observe',
    privacyMode: 'aggregate',
    startedAt: base + i * 3600_000,
    endedAt: base + i * 3600_000 + 120_000,
    durationSec: 120,
    calibrated: false,
    zones: [{id: 'z-p', name: 'Paso', kind: 'zone', box: {x: 0.2, y: 0.2, w: 0.6, h: 0.6}}],
    trajectories: Array.from({length: sp.count}, (_, k) => ({
      id: `${sp.id}-t${k}`,
      trackId: k + 1,
      label: 'elemento',
      conceptId: null,
      startSec: k * 5,
      endSec: k * 5 + 3,
      dwellSec: 3,
      points: [{t: k * 5, x: 0.15, y: 0.5}, {t: k * 5 + 1.5, x: 0.5, y: 0.5}, {t: k * 5 + 3, x: 0.85, y: 0.5}],
    })),
    events: [
      {id: `${sp.id}-e1`, atSec: 10, kind: 'zone_enter', title: 'Entrada en Paso', detail: 'Paso detectado.', severity: 'info'},
      {id: `${sp.id}-e2`, atSec: 12.5, kind: 'stopped', title: 'Parada breve en Paso', detail: 'Detenido 2,5 s.', severity: 'notable'},
      ...(sp.anom ? [{id: `${sp.id}-ea`, atSec: 45, kind: 'anomaly' as const, title: 'Caída brusca de recuento', detail: `Solo ${sp.count} elementos.`, severity: 'anomaly' as const}] : []),
    ],
    summary: {objectCount: sp.count, eventCount: 2 + (sp.anom ? 1 : 0), anomalyCount: sp.anom, changeScore: sp.change, headline: `${sp.count} elementos · agregado`},
    updatedAt: base + i * 3600_000,
  }));
  const lightCsv: DataSourceRecord = {
    id: 'src-lux',
    name: 'iluminacion.csv',
    kind: 'csv',
    columns: ['session_id', 'luz_lux'],
    rows: specs.map(sp => ({session_id: sp.id, luz_lux: sp.lux})),
    linkedSceneTag: 'pasillo-agregado',
    importedAt: base,
    updatedAt: base,
  };
  return {streetSessions, lightCsv};
}

test('escena nueva: responde «¿Cuándo empezó a fallar el recuento?», «¿Qué situaciones se repiten?» y «¿Qué observación distingue dos explicaciones?»', () => {
  const {streetSessions, lightCsv} = makeStreetSessions();

  const q1 = investigateLocally('¿Cuándo empezó a fallar el recuento y qué explica este cambio?', streetSessions, [lightCsv]);
  assert.ok(q1.answer.includes('Pasillo · 12:00'), `esperaba detectar corte en sesión 4, obtuvo: ${q1.answer}`);
  assert.ok(q1.answer.includes('luz_lux') || q1.answer.includes('cambio visual'), 'debe citar co-factores coincidentes');
  assert.ok(q1.uncertainty && q1.uncertainty.length > 10, 'debe declarar incertidumbre explícita');
  assert.ok((q1.toolsUsed?.length ?? 0) >= 2, 'debe dejar traza de herramientas ejecutadas');
  assert.ok(q1.evidence.some(e => e.sessionId === 'pasillo-4'), 'debe incluir cita clicable al inicio del cambio');

  const q2 = investigateLocally('¿Qué situaciones se repiten en el pasillo?', streetSessions, [lightCsv]);
  assert.ok(q2.toolsUsed?.some(t => t.name === 'find_recurring_situations'));
  assert.ok(q2.findings.some(f => /repetida/i.test(f)));
  assert.ok(q2.evidence.length >= 1);

  const q3 = investigateLocally('¿Qué observación permitiría distinguir estas dos explicaciones?', streetSessions, [lightCsv]);
  assert.ok(q3.toolsUsed?.some(t => t.name === 'design_discriminating_experiment'));
  assert.ok(/recuento|iluminaci|variable/i.test(q3.answer));
  assert.ok(q3.uncertainty && q3.uncertainty.length > 10);

  const graph = buildKnowledgeGraph(streetSessions, [lightCsv], [], []);
  assert.ok(graph.edges.some(e => e.relation === 'regime_shift_at'), 'el grafo debe registrar el cambio de régimen');
  assert.ok(graph.edges.some(e => e.relation === 'correlates_with'), 'el grafo debe conectar el CSV con la escena');
});

test('ciclo de aprendizaje REAL (capacidad general T4): adoptar cambia priorVisual y revertir lo restaura exactamente', async () => {
  _resetRuntimePolicyForTest();
  const fixture = JSON.parse(readFileSync(new URL('../fixtures/cabeza-paridad.json', import.meta.url), 'utf8')) as {cabezas: HeadFile[]};
  await _setHeadForTest(fixture.cabezas[0]!, {raton: 'ratón'});

  sessions.value = [];
  rules.value = [];
  learnings.value = [];
  sources.value = [];
  hypotheses.value = [];

  // Inyectamos 4 casos ambiguos repetidos de «raton» cerca del umbral suave
  const ambig: HardCaseRecord[] = [0, 1, 2, 3].map(i => ({
    id: `hc-${i}`, at: Date.now() - i * 1000, kind: 'low_margin',
    detectorLabel: null, priorBest: 'raton', priorScore: 1.8, priorMargin: 0.72,
  }));
  hardCases.value = ambig;

  const borderline = {classId: null, best: 'raton', score: 2.0, confidence: 0.72, margin: 0.85};
  assert.equal(priorVisual(borderline, null)?.tier, 'soft', 'antes de adoptar se muestra sugerencia suave');

  const proposal = await runLearningCycle();
  assert.ok(proposal);
  assert.equal(proposal.scope, 'general');
  assert.ok(proposal.policyPatch, 'la propuesta debe incluir un policyPatch real');
  assert.equal(proposal.validationReport?.passed, true);

  await adoptLearningCycle(proposal.id);
  assert.ok((runtimePolicy.value.priorClassPenalty['raton'] ?? 0) <= -0.3, 'adoptar debe aplicar penalización quirúrgica por clase en runtimePolicy');
  assert.equal(runtimePolicy.value.priorSoftMargin, 0.8, 'con una sola clase ambigua no debe subir el margen global y dañar otras clases');
  assert.equal(priorVisual(borderline, null), null, 'tras adoptar, la sugerencia inestable de raton deja de mostrarse');

  await revertLearningCycle(proposal.id);
  assert.equal(runtimePolicy.value.priorClassPenalty['raton'], undefined, 'revertir debe limpiar la penalización por clase');
  assert.equal(runtimePolicy.value.priorSoftMargin, 0.8, 'revertir debe conservar el umbral base exacto');
  assert.equal(priorVisual(borderline, null)?.tier, 'soft', 'tras revertir, el comportamiento original vuelve exactamente');

  await _setHeadForTest(null);
  _resetRuntimePolicyForTest();
});

test('ciclo de aprendizaje REAL (estabilidad de seguimiento + conocimiento de escena con rollback)', async () => {
  _resetRuntimePolicyForTest();
  hardCases.value = [];
  learnings.value = [];
  sources.value = [];
  hypotheses.value = [];

  // Sesión con dos fragmentos de «coche» separados 1,25 s (oclusión breve)
  const fragSession: SessionRecord = {
    id: 'ses-frag', title: 'Mesa · Oclusión', sceneTag: 'mesa', mode: 'observe',
    startedAt: Date.now() - 5000, endedAt: Date.now(), durationSec: 5, calibrated: false,
    zones: [],
    trajectories: [
      {id: 't1', trackId: 1, label: 'coche', conceptId: null, startSec: 0, endSec: 1.0, dwellSec: 1, points: [{t: 0, x: 0.2, y: 0.5}, {t: 1.0, x: 0.35, y: 0.5}]},
      {id: 't2', trackId: 2, label: 'coche', conceptId: null, startSec: 2.25, endSec: 3.5, dwellSec: 1.25, points: [{t: 2.25, x: 0.45, y: 0.5}, {t: 3.5, x: 0.65, y: 0.5}]},
    ],
    events: [],
    summary: {objectCount: 2, eventCount: 0, anomalyCount: 0, changeScore: 0.1, headline: '2 pistas'},
    updatedAt: Date.now(),
  };
  sessions.value = [fragSession];
  rules.value = [];

  // Antes de adoptar: una oclusión de 1,25 s rompe la pista en Tracker
  const tBefore = new Tracker();
  const [a1] = tBefore.update([{label: 'car', score: 0.9, box: {x: 0.2, y: 0.4, w: 0.2, h: 0.2}}], 1.0);
  const [a2] = tBefore.update([{label: 'car', score: 0.9, box: {x: 0.22, y: 0.4, w: 0.2, h: 0.2}}], 2.25);
  assert.notEqual(a1!.id, a2!.id, 'con maxAge=1,0 s la oclusión de 1,25 s crea una pista nueva');

  const cycle = await runLearningCycle();
  assert.ok(cycle);
  assert.equal(cycle.kind, 'tracking_stability');
  assert.equal(cycle.scope, 'general');
  await adoptLearningCycle(cycle.id);
  assert.ok(runtimePolicy.value.trackMaxAgeSec >= 1.5);

  // Después de adoptar: el mismo salto de 1,25 s mantiene la pista continua
  const tAfter = new Tracker();
  const [b1] = tAfter.update([{label: 'car', score: 0.9, box: {x: 0.2, y: 0.4, w: 0.2, h: 0.2}}], 1.0);
  const [b2] = tAfter.update([{label: 'car', score: 0.9, box: {x: 0.22, y: 0.4, w: 0.2, h: 0.2}}], 2.25);
  assert.equal(b1!.id, b2!.id, 'tras adoptar la mejora de seguimiento, conserva el mismo trackId');

  await revertLearningCycle(cycle.id);
  assert.equal(runtimePolicy.value.trackMaxAgeSec, 1.0);
  _resetRuntimePolicyForTest();
});

test('agente investigador multipaso Mistral selecciona herramientas, recibe datos locales y concluye con citas e incertidumbre', async () => {
  const {streetSessions, lightCsv} = makeStreetSessions();
  const receivedTraces: unknown[] = [];
  let calls = 0;

  const mockCaller = async (_question: string, context: unknown) => {
    calls++;
    const ctx = context as {traza_herramientas: unknown[]};
    receivedTraces.push(ctx.traza_herramientas.length);
    if (calls === 1) {
      return {
        model: 'ministral-14b-2512', cached: false, cost: 240,
        answer: {
          action: 'call_tools' as const,
          tool_calls: [
            {name: 'detect_change_point', args_json: '{"metric":"objectCount"}', reason: 'Localizar cuándo cayó el recuento'},
            {name: 'correlate_sources', args_json: '{}', reason: 'Cruzar con iluminación.csv'},
          ],
          answer: '', confidence: 'media' as const, findings: [], evidence_refs: [], uncertainty: '', hypotheses: [], next_observation: '', refusal: '',
        },
      };
    }
    return {
      model: 'ministral-14b-2512', cached: false, cost: 310,
      answer: {
        action: 'final' as const,
        tool_calls: [],
        answer: 'El recuento cayó de 14 a 5 elementos desde Pasillo · 12:00 coincidiendo con la caída de luz_lux.',
        confidence: 'alta' as const,
        findings: ['Corte en pasillo-4 (-64 %)', 'Correlación fuerte con luz_lux'],
        evidence_refs: [{session_id: 'pasillo-4', at_sec: '45', metric: 'objectCount', note: 'Inicio de la caída'}],
        uncertainty: 'Falta comprobar en misma iluminación si hubo menor tránsito real.',
        hypotheses: [{title: 'Contraluz reduce detección', statement: 'Bajar por debajo de 150 lux reduce el recuento a la mitad.'}],
        next_observation: 'Grabar 2 sesiones al mediodía con foco lateral encendido.',
        refusal: '',
      },
    };
  };

  const out = await runMistralAgent(
    '¿Cuándo empezó a fallar el recuento?',
    {sessions: streetSessions, sources: [lightCsv], rules: [] as WatchRule[], hypotheses: []},
    {caller: mockCaller},
  );
  assert.equal(calls, 2);
  // Desde la Etapa 16, el paso 1 ya recibe la evidencia local previa (3 herramientas a 0 USD) y el paso 2 suma las 2 pedidas.
  assert.deepEqual(receivedTraces, [3, 5], 'Mistral recibe la evidencia local previa y luego los resultados de las 2 herramientas pedidas');
  assert.equal(out.totalCostMicroUsd, 550);
  // Una de las dos pedidas ya la había ejecutado la evidencia local previa con los mismos argumentos: se reutiliza su
  // resultado (aparece en la traza como «Repetida») en vez de ejecutarla otra vez.
  assert.equal(out.result.toolsUsed?.length, 4, '3 herramientas locales previas + 1 nueva pedida por Mistral');
  assert.ok(out.result.evidence.some(e => e.sessionId === 'pasillo-4'));
  assert.ok(out.result.uncertainty?.includes('Falta comprobar'));
  assert.equal(out.hypotheses.length, 1);
});

test('frameShakeScore distingue sacudida global de cámara frente a un cambio localizado de objeto', () => {
  const prev = new Float32Array(192).fill(100);
  // Cambio localizado en un 15 % del fotograma (objeto entra)
  const localObj = new Float32Array(prev);
  for (let i = 0; i < 28; i++) localObj[i] = 220;
  assert.ok(frameChangeScore(prev, localObj) >= 0.14);
  assert.ok(frameShakeScore(prev, localObj) < 0.3, 'un objeto local no debe marcarse como sacudida');

  // Desplazamiento global (la mitad sube +45 y la otra mitad baja -45 -> media igual pero >80 % celdas cambian)
  const shake = new Float32Array(192);
  for (let i = 0; i < 192; i++) shake[i] = i % 2 === 0 ? 150 : 50;
  assert.ok(frameShakeScore(prev, shake) >= 0.9, 'una sacudida global debe detectarse claramente');
});

test('auditoría 1: manifest.webmanifest permite orientación libre para iPad horizontal', () => {
  const manifest = JSON.parse(readFileSync(new URL('../../public/manifest.webmanifest', import.meta.url), 'utf8')) as {orientation?: string};
  assert.equal(manifest.orientation, 'any');
});

test('auditoría 2: escena inexistente nunca devuelve otras sesiones y declara qué dato falta', () => {
  const {streetSessions, lightCsv} = makeStreetSessions();
  const res = investigateLocally('¿Cuándo empezó a fallar el recuento en la escena cocina?', streetSessions, [lightCsv]);
  assert.ok(res.missingData && /cocina/i.test(res.missingData), `esperaba missingData sobre cocina, obtuvo: ${JSON.stringify(res)}`);
  assert.equal(res.evidence.length, 0, 'nunca debe citar sesiones de otra escena');
  assert.ok(/No existe ninguna sesión/i.test(res.answer));
});

test('auditoría 3: citas fuera de la duración real de la sesión se descartan en el agente remoto', async () => {
  const {streetSessions, lightCsv} = makeStreetSessions();
  const mockCaller = async () => ({
    cost: 100,
    model: 'ministral-14b-2512',
    cached: false,
    answer: {
      action: 'final' as const,
      tool_calls: [],
      answer: 'Prueba de cita.',
      confidence: 'media' as const,
      findings: ['Hallazgo'],
      evidence_refs: [
        {session_id: 'pasillo-4', at_sec: '45', metric: 'objectCount', note: 'Cita válida dentro de 120 s'},
        {session_id: 'pasillo-4', at_sec: '999', metric: 'objectCount', note: 'Cita inventada fuera de rango'},
      ],
      uncertainty: 'Incertidumbre base.',
      hypotheses: [],
      next_observation: 'Repetir.',
      refusal: '',
    },
  });
  const out = await runMistralAgent('Prueba citas', {sessions: streetSessions, sources: [lightCsv], rules: [], hypotheses: []}, {caller: mockCaller});
  assert.ok(!out.result.evidence.some(e => e.atSec === 999), 'debe descartar la cita de 999 s (duración real 120 s)');
  assert.ok(out.result.evidence.some(e => e.sessionId === 'pasillo-4' && e.atSec === 45), 'conserva la cita válida de 45 s');
  assert.ok(out.result.evidence.every(e => e.atSec === undefined || e.atSec <= 120), 'ninguna cita fuera de la duración real');
  assert.ok(/descart/i.test(out.result.uncertainty ?? ''), 'debe advertir en incertidumbre si descartó citas');
});

test('auditoría 4: regla de cruces mide intersecciones geométricas reales (no total de trayectorias)', async () => {
  const {compileNaturalRule, evaluateRuleOnSession} = await import('../../src/intelligence/rules.ts');
  const {countLineCrossings} = await import('../../src/lab/physics.ts');
  const line = {id: 'z-l', name: 'Línea central', kind: 'line' as const, box: {x: 0.48, y: 0.1, w: 0.04, h: 0.8}};
  const noCrossTraj = {
    id: 'tr-nc', trackId: 1, label: 'objeto', conceptId: null, startSec: 0, endSec: 2, dwellSec: 2,
    points: [{t: 0, x: 0.1, y: 0.5}, {t: 1, x: 0.25, y: 0.5}, {t: 2, x: 0.35, y: 0.5}],
  };
  const doubleCrossTraj = {
    id: 'tr-2c', trackId: 2, label: 'objeto', conceptId: null, startSec: 3, endSec: 7, dwellSec: 4,
    points: [{t: 3, x: 0.2, y: 0.5}, {t: 5, x: 0.8, y: 0.5}, {t: 7, x: 0.2, y: 0.5}],
  };
  assert.equal(countLineCrossings([noCrossTraj], line).length, 0);
  assert.equal(countLineCrossings([doubleCrossTraj], line).length, 2);

  const rule = compileNaturalRule('Cuenta cruces por la línea central y avísame si superan 1', [line]);
  assert.equal(rule.measure, 'crossings');
  const fullRule: WatchRule = {...rule, id: 'r-cross', createdAt: 1, updatedAt: 1};
  const baseSession: SessionRecord = {
    id: 's-cross', title: 'Cruce test', sceneTag: 'puerta', mode: 'observe', startedAt: 1, endedAt: 10, durationSec: 9,
    calibrated: false, zones: [line], trajectories: [noCrossTraj], events: [],
    summary: {objectCount: 1, eventCount: 0, anomalyCount: 0, changeScore: 0.1, headline: ''}, updatedAt: 10,
  };
  const h0 = evaluateRuleOnSession(fullRule, baseSession, []);
  assert.equal(h0[0]!.value, 0);
  assert.equal(h0[0]!.alert, false);
  const h2 = evaluateRuleOnSession(fullRule, {...baseSession, trajectories: [noCrossTraj, doubleCrossTraj]}, []);
  assert.equal(h2[0]!.value, 2);
  assert.equal(h2[0]!.alert, true);
});

test('auditoría 5: modo Calle agregada omite miniaturas y trayectorias en local y al sincronizar (stripLocal)', async () => {
  const {finalizeSessionRecord} = await import('../../src/intelligence/observer.ts');
  const {stripLocal} = await import('../../src/memory/db.ts');
  const line = {id: 'z-1', name: 'Paso 1', kind: 'line' as const, box: {x: 0.48, y: 0.1, w: 0.04, h: 0.8}};
  const finalized = finalizeSessionRecord({
    startedAt: 1000,
    endedAt: 31000,
    sceneTag: 'calle-norte',
    privacyMode: 'aggregate',
    zones: [line],
    trajectories: [{
      id: 't1', trackId: 1, label: 'vehiculo', conceptId: null, startSec: 2, endSec: 5, dwellSec: 3,
      points: [{t: 2, x: 0.2, y: 0.5}, {t: 5, x: 0.8, y: 0.5}],
    }],
    events: [{
      id: 'e1', atSec: 3, kind: 'zone_enter', title: 'Paso', detail: 'Detalle', severity: 'info',
      thumb: 'data:image/jpeg;base64,AAAA', box: {x: 0.2, y: 0.2, w: 0.2, h: 0.2},
    }],
    maxChangeScore: 0.1,
  });
  assert.equal(finalized.trajectories.length, 0, 'en modo agregado nunca se guardan trayectorias individuales');
  assert.equal(finalized.events[0]!.thumb, undefined, 'en modo agregado nunca se guardan miniaturas');
  assert.equal(finalized.events[0]!.box, undefined);
  assert.ok(finalized.aggregate && finalized.aggregate.lineCrossings['Paso 1'] === 1, 'debe conservar cruces agregados reales');

  const synced = stripLocal(finalized) as SessionRecord;
  assert.equal(synced.trajectories.length, 0);
  assert.equal(synced.events[0]!.thumb, undefined);
});

test('auditoría 6: revertLearningCycle es no destructivo (revertir Ciclo A conserva el efecto de Ciclo B)', async () => {
  _resetRuntimePolicyForTest();
  const now = Date.now();
  const cycA = {
    id: 'lrn-a', createdAt: now, updatedAt: now, kind: 'hard_case_cluster' as const, scope: 'general' as const,
    status: 'proposed' as const, title: 'Ciclo A T4', explanation: 'Sube margen suave.', source: 'local' as const,
    casesCount: 4, beforeMetric: '0.80', afterMetric: '1.05',
    policyPatch: {priorSoftMargin: 1.05, priorClassPenalty: {taza: -0.4}},
    retroactiveFindings: [],
  };
  const cycB = {
    id: 'lrn-b', createdAt: now + 100, updatedAt: now + 100, kind: 'tracking_stability' as const, scope: 'general' as const,
    status: 'proposed' as const, title: 'Ciclo B Tracker', explanation: 'Amplía reenganche.', source: 'local' as const,
    casesCount: 2, beforeMetric: '1.0 s', afterMetric: '1.6 s',
    policyPatch: {trackMaxAgeSec: 1.6, trackDuplicateIou: 0.72},
    retroactiveFindings: [],
  };
  learnings.value = [cycA, cycB];
  await adoptLearningCycle('lrn-a');
  await adoptLearningCycle('lrn-b');
  assert.equal(runtimePolicy.value.priorSoftMargin, 1.05);
  assert.equal(runtimePolicy.value.trackMaxAgeSec, 1.6);

  await revertLearningCycle('lrn-a');
  assert.equal(runtimePolicy.value.priorSoftMargin, 0.8, 'Ciclo A debe revertirse al valor base');
  assert.equal(runtimePolicy.value.priorClassPenalty['taza'], undefined);
  assert.equal(runtimePolicy.value.trackMaxAgeSec, 1.6, 'Ciclo B debe seguir activo sin ser destruido por revertir Ciclo A');
  assert.equal(runtimePolicy.value.trackDuplicateIou, 0.72);
});

test('auditoría 7: pregunta causal combinada (luz vs encuadre) desenreda orden temporal e investigaciones vivas detectan cambios', async () => {
  const {saveInvestigation, refreshSavedInvestigations, savedInvestigations} = await import('../../src/intelligence/store.ts');
  const {streetSessions, lightCsv} = makeStreetSessions();
  // En la sesión 4 baja la luz (430 -> 120 lux) mientras el encuadre NO se movió; en la sesión 6 añadimos camera_moved
  const withLateShake: SessionRecord[] = streetSessions.map((s, idx) => idx === 5
    ? {...s, events: [...s.events, {id: 'cm-6', atSec: 20, kind: 'camera_moved', title: 'Cámara movida', detail: 'Sacudida.', severity: 'notable'}]}
    : s);
  const res = investigateLocally('¿Empezó a caer el recuento al bajar la luz o cuando cambió el encuadre?', withLateShake, [lightCsv]);
  assert.ok(res.toolsUsed?.some(t => t.name === 'disentangle_causes'), 'debe ejecutar disentangle_causes');
  assert.ok(/luz/i.test(res.answer), `debe señalar la luz como cambio previo, obtuvo: ${res.answer}`);

  // Investigación viva
  sessions.value = withLateShake.slice(0, 3);
  sources.value = [lightCsv];
  savedInvestigations.value = [];
  const inv = await saveInvestigation('¿Cuándo empezó a fallar el recuento?');
  assert.equal(inv.changedSinceSave, false);
  sessions.value = withLateShake;
  await refreshSavedInvestigations();
  assert.equal(savedInvestigations.value[0]!.changedSinceSave, true, 'al añadir las sesiones nuevas la investigación guardada debe marcarse como actualizada');
});

test('auditoría 8 (fallo reproducido #2): recuperación en modo Calle agregada conserva 2 elementos, 0 trayectorias, marca session_gap y evita duplicados', async () => {
  const {interruptedDraft, recoverInterruptedObservation} = await import('../../src/intelligence/observer.ts');
  sessions.value = [];
  const startedAt = Date.now() - 25_000;
  const lastSavedAt = Date.now() - 8_000;
  interruptedDraft.value = {
    draftId: 'ses:agg-recover-test',
    startedAt,
    lastSavedAt,
    sceneTag: 'calle-agregada',
    privacyMode: 'aggregate',
    zones: [{id: 'z-1', name: 'Paso central', kind: 'line', box: {x: 0.48, y: 0.1, w: 0.04, h: 0.8}}],
    events: [{id: 'ev-1', atSec: 4.5, kind: 'line_cross', title: 'Cruce en Paso central', detail: 'Paso agregado.', severity: 'info'}],
    trajectories: [],
    objectCount: 2,
    aggregate: {
      bins: [{tSec: 0, count: 2}],
      lineCrossings: {'Paso central': 2},
      zoneEntries: {},
      meanDwellSec: 3.4,
    },
    maxChangeScore: 0.18,
    cameraMovedCount: 0,
    referenceReliable: true,
  };

  // Disparamos dos llamadas simultáneas para verificar lock + idempotencia ante doble toque
  const [first, second] = await Promise.all([recoverInterruptedObservation(), recoverInterruptedObservation()]);
  assert.ok(first, 'debe recuperar la sesión agregada');
  assert.equal(first.id, 'ses:agg-recover-test');
  assert.equal(second?.id, first.id, 'doble toque concurrente debe devolver la misma sesión sin duplicar');
  assert.equal(first.summary.objectCount, 2, 'debe conservar el recuento real de 2 elementos');
  assert.equal(first.trajectories.length, 0, 'en modo agregado no debe almacenar trayectorias individuales');
  assert.equal(first.aggregate?.lineCrossings['Paso central'], 2, 'debe restaurar los cruces agregados');
  assert.ok(first.events.some(e => e.kind === 'session_gap'), 'debe marcar el hueco con un evento session_gap');
  assert.equal(sessions.value.filter(s => s.id === 'ses:agg-recover-test').length, 1, 'no debe haber duplicados');

  // Reintentar con el mismo borrador reinyectado tampoco debe duplicar
  interruptedDraft.value = {
    draftId: 'ses:agg-recover-test',
    startedAt, lastSavedAt, sceneTag: 'calle-agregada', privacyMode: 'aggregate',
    zones: [], events: [], trajectories: [], objectCount: 2, maxChangeScore: 0.18,
  };
  const retry = await recoverInterruptedObservation();
  assert.equal(retry?.id, 'ses:agg-recover-test');
  assert.equal(sessions.value.filter(s => s.id === 'ses:agg-recover-test').length, 1, 'reintentar tras fallo al limpiar borrador no duplica la sesión');
});

test('auditoría 9: extractMotionBlobs separa 2 objetos simultáneos y rechaza reflejos débiles y cambio global de luz', async () => {
  const {extractMotionBlobs} = await import('../../src/intelligence/video.ts');
  const w = 32, h = 24;
  const base = new Float32Array(w * h).fill(100);

  // Caso 1: 2 objetos distintos con contraste sólido (+85 y -75) + cambio global de iluminación (+25)
  const twoObjects = new Float32Array(w * h).fill(125);
  for (let y = 4; y <= 8; y++) for (let x = 3; x <= 7; x++) twoObjects[y * w + x] = 210;
  for (let y = 14; y <= 18; y++) for (let x = 22; x <= 26; x++) twoObjects[y * w + x] = 50;
  const blobs = extractMotionBlobs(base, twoObjects, w, h);
  assert.equal(blobs.length, 2, `debe detectar exactamente 2 objetos independientes compensando luz global, detectó ${blobs.length}`);

  // Caso 2: reflejo/sombra difusa débil (+25 en parche pequeño, debajo del pico mínimo de 32)
  const glare = new Float32Array(base);
  for (let y = 5; y <= 9; y++) for (let x = 5; x <= 9; x++) glare[y * w + x] = 126;
  assert.equal(extractMotionBlobs(base, glare, w, h).length, 0, 'un reflejo/sombra débil no debe producir falsos objetos');

  // Caso 3: cambio uniforme global de luz (+60 en toda la imagen)
  const globalShift = new Float32Array(w * h).fill(160);
  assert.equal(extractMotionBlobs(base, globalShift, w, h).length, 0, 'un cambio uniforme de luz en toda la escena debe compensarse completamente');

  // Caso 4: fondo adaptativo conserva el contraste de un objeto estacionario sin absorberlo mientras compensa luz global
  const {updateAdaptiveBackground} = await import('../../src/intelligence/video.ts');
  const nextBg = updateAdaptiveBackground(base, twoObjects);
  assert.equal(extractMotionBlobs(nextBg, twoObjects, w, h).length, 2, 'tras actualizar el fondo adaptativo, ambos objetos siguen detectándose aunque se muevan despacio');
});

test('auditoría 10: reanalyzeSessionTrajectories aplica nuevas zonas y líneas sobre una grabación ya guardada', async () => {
  const {reanalyzeSessionTrajectories} = await import('../../src/intelligence/video.ts');
  const baseSession: SessionRecord = {
    id: 'ses-old-vid', title: 'Rampa · Vídeo antiguo', sceneTag: 'rampa', mode: 'video',
    startedAt: 1000, endedAt: 11000, durationSec: 10, calibrated: false,
    zones: [],
    trajectories: [{
      id: 'tr-1', trackId: 1, label: 'objeto en movimiento', conceptId: null, startSec: 0, endSec: 5, dwellSec: 5,
      points: [{t: 0, x: 0.1, y: 0.5}, {t: 2.5, x: 0.5, y: 0.5}, {t: 5, x: 0.9, y: 0.5}],
    }],
    events: [],
    summary: {objectCount: 1, eventCount: 0, anomalyCount: 0, changeScore: 0.1, headline: 'Sin zonas'},
    updatedAt: 11000,
  };
  const newZones = [
    {id: 'z-mid', name: 'Meta intermedia', kind: 'line' as const, box: {x: 0.48, y: 0.1, w: 0.04, h: 0.8}},
    {id: 'z-end', name: 'Zona final', kind: 'zone' as const, box: {x: 0.75, y: 0.2, w: 0.2, h: 0.6}},
  ];
  const updated = reanalyzeSessionTrajectories(baseSession, newZones);
  assert.equal(updated.zones.length, 2);
  assert.ok(updated.events.some(e => e.kind === 'line_cross' && e.title.includes('Meta intermedia')), 'debe detectar el nuevo cruce al re-analizar');
  assert.ok(updated.events.some(e => e.kind === 'zone_enter' && e.title.includes('Zona final')), 'debe detectar la entrada en la nueva zona');
});

test('auditoría 11: compare_two_sessions sincroniza por evento común (syncEvent) y disentangle_causes revisa calidad y comparabilidad', async () => {
  const {runTool} = await import('../../src/intelligence/tools.ts');
  const {streetSessions, lightCsv} = makeStreetSessions();
  // Sesión A entra en Paso en t=10 s; Sesión B (desfasada) entra en Paso en t=16,5 s -> desfase +6,5 s
  const sesA = streetSessions[0]!;
  const sesB: SessionRecord = {
    ...streetSessions[3]!,
    captureQuality: {fps: 3.1, shakeEvents: 2, lightShifts: 3, referenceReliable: false, grade: 'baja', note: 'encuadre inestable'},
    events: [
      {id: 'b-e1', atSec: 16.5, kind: 'zone_enter', title: 'Entrada en Paso', detail: 'Paso detectado.', severity: 'info'},
      {id: 'b-e2', atSec: 21.5, kind: 'anomaly', title: 'Caída brusca', detail: 'Solo 5 elementos.', severity: 'anomaly'},
    ],
  };

  const cmp = runTool('compare_two_sessions', {sessionA: sesA.id, sessionB: sesB.id}, {sessions: [sesA, sesB], sources: [], rules: [], hypotheses: []});
  assert.equal(cmp.ok, true);
  const cmpData = cmp.data as {syncEvent?: {offsetSec: number; atSecA: number; atSecB: number; alignedB: {relSec: number}[]}};
  assert.ok(cmpData.syncEvent, 'debe calcular sincronización por evento común');
  assert.equal(cmpData.syncEvent.offsetSec, 6.5);
  assert.equal(cmpData.syncEvent.atSecA, 10);
  assert.equal(cmpData.syncEvent.atSecB, 16.5);
  assert.equal(cmpData.syncEvent.alignedB[0]!.relSec, 0, 'el evento ancla debe alinearse a t=0 s');

  // disentangle_causes con sesiones mezcladas de distinta escena y baja calidad
  const mixed = [
    ...streetSessions.slice(0, 3),
    sesB,
    {...streetSessions[4]!, sceneTag: 'otra-escena'},
    streetSessions[5]!,
  ];
  const dis = runTool('disentangle_causes', {}, {sessions: mixed, sources: [lightCsv], rules: [], hypotheses: []});
  assert.equal(dis.ok, true);
  const disData = dis.data as {lowQualitySessions?: number; comparableScenesCount?: number};
  assert.equal(disData.lowQualitySessions, 1);
  assert.equal(disData.comparableScenesCount, 2);
  assert.ok(/escenas distintas|calidad baja/i.test(dis.uncertainty ?? ''), `debe advertir en incertidumbre sobre escenas distintas y calidad baja: ${dis.uncertainty}`);
});

test('auditoría 12: stripLocal marca videoMeta.persistedLocally = false al salir del dispositivo', async () => {
  const {stripLocal} = await import('../../src/memory/db.ts');
  const session: SessionRecord = {
    id: 'ses-vid-sync', title: 'Vídeo local', sceneTag: 'mesa', mode: 'video',
    startedAt: 1000, endedAt: 5000, durationSec: 4, calibrated: false,
    zones: [], trajectories: [], events: [],
    videoName: 'clip.webm',
    videoMeta: {sizeBytes: 2_500_000, mimeType: 'video/webm', totalDurationSec: 4, persistedLocally: true},
    summary: {objectCount: 1, eventCount: 0, anomalyCount: 0, changeScore: 0.1, headline: 'ok'},
    updatedAt: 5000,
  };
  const remote = stripLocal(session) as SessionRecord;
  assert.equal(remote.videoMeta?.persistedLocally, false, 'al sincronizar no debe afirmar que el vídeo está guardado en el otro dispositivo');
  assert.equal(remote.videoMeta?.sizeBytes, 2_500_000, 'debe conservar metadatos de tamaño para transparencia');
});

test('auditoría 13: extractMotionBlobs rechaza reflejos gaussianos intensos (+46) y sombras difusas (-42) manteniendo objetos nítidos', async () => {
  const {extractMotionBlobs, updateAdaptiveBackground} = await import('../../src/intelligence/video.ts');
  const w = 32, h = 24;
  const base = new Float32Array(w * h).fill(115);

  // Escena con objeto real nítido + reflejo gaussiano ancho (+46) + sombra difusa (-42)
  const frame = new Float32Array(base);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const idx = y * w + x;
      // Reflejo solar gaussiano suave en (24, 6), sigma ~ 3.2, pico +46
      const dGlare = Math.hypot(x - 24, y - 6);
      if (dGlare <= 9) frame[idx] = frame[idx]! + 46 * Math.exp(-(dGlare * dGlare) / 10);
      // Sombra difusa en (8, 17), sigma ~ 3.2, pico -42
      const dShadow = Math.hypot(x - 8, y - 17);
      if (dShadow <= 9) frame[idx] = frame[idx]! - 42 * Math.exp(-(dShadow * dShadow) / 10);
    }
  }
  // Objeto real compacto con borde definido en (10..13, 6..9)
  for (let y = 6; y <= 9; y++) for (let x = 10; x <= 13; x++) frame[y * w + x] = 205;

  const blobs = extractMotionBlobs(base, frame, w, h);
  assert.equal(blobs.length, 1, `debe detectar solo el objeto nítido y descartar el reflejo gaussiano +46 y la sombra -42 (detectó ${blobs.length})`);
  const cx = blobs[0]!.box.x + blobs[0]!.box.w / 2;
  assert.ok(cx > 0.25 && cx < 0.5, 'el blob detectado debe corresponder al objeto real y no al reflejo ni a la sombra');

  // Fondo adaptativo guiado por máscara: protege la caja del objeto y absorbe lentamente el fondo/reflejo
  const nextBg = updateAdaptiveBackground(base, frame, 0.08, blobs.map(b => b.box));
  assert.equal(extractMotionBlobs(nextBg, frame, w, h).length, 1, 'el objeto protegido por máscara debe seguir intacto tras actualizar el fondo');
});

test('auditoría 14: cabeza T4 v3 publicada cumple formato axiom3-cabeza-1, integridad SHA-256 y coincide con cabeza-activa.json', async () => {
  const {readFileSync} = await import('node:fs');
  const {createHash} = await import('node:crypto');
  const {loadHead, suggest} = await import('../../src/perception/prior.ts');
  const headPath = 'public/models/cabezas/t4-cabeza-v3-3.0.0.json';
  const raw = readFileSync(headPath);
  const headFile = JSON.parse(raw.toString('utf8'));
  const activa = JSON.parse(readFileSync('public/models/cabeza-activa.json', 'utf8'));
  assert.equal(createHash('sha256').update(raw).digest('hex'), activa.sha256, 'el SHA-256 de t4-cabeza-v3 debe coincidir con cabeza-activa.json');
  const loaded = await loadHead(headFile, {espacio: 't3-dinov2s-q8-media-v1', taxonomia: '1.0.0'});
  assert.equal(loaded.id, 't4-cabeza-v3');
  assert.equal(loaded.version, '3.0.0');
  assert.equal(loaded.classes.length, 90);
  // Verifica que con un vector unitario sintético devuelve una puntuación finita válida
  const v = new Float32Array(384).fill(1 / Math.sqrt(384));
  const s = suggest(loaded, v);
  assert.ok(Number.isFinite(s.score) && s.confidence >= 0 && s.confidence <= 1);
});

test('auditoría 15: agente Mistral prioriza citas con marca temporal exacta y evita hallazgos duplicados al cerrar por tope de pasos', async () => {
  const {streetSessions, lightCsv} = makeStreetSessions();
  let calls = 0;
  const mockCaller = async () => {
    calls++;
    return {
      cost: 50,
      model: 'ministral-14b-2512',
      cached: false,
      answer: {
        action: 'call_tools' as const,
        tool_calls: [{name: 'inspect_session', args_json: JSON.stringify({sessionId: 'pasillo-4'}), reason: 'Inspeccionar eventos con marca temporal'}],
        answer: '',
        confidence: 'media' as const,
        findings: [],
        evidence_refs: [],
        uncertainty: '',
        hypotheses: [],
        next_observation: '',
        refusal: '',
      },
    };
  };
  const out = await runMistralAgent('¿En qué segundo exacto pasó el evento de pasillo-4?', {
    sessions: streetSessions,
    sources: [lightCsv],
    rules: [],
    hypotheses: [],
  }, {caller: mockCaller, maxSteps: 2});
  assert.equal(calls, 2);
  const uniqueFindings = new Set(out.result.findings);
  assert.equal(out.result.findings.length, uniqueFindings.size, 'los hallazgos de respaldo nunca deben repetirse al llamar dos veces la misma herramienta');
  assert.ok(out.result.evidence.length > 0 && out.result.evidence[0]!.atSec !== undefined, 'la primera cita de respaldo debe priorizar el evento con atSec exacto');
});

test('auditoría 16: análisis de flujo, informe de inteligencia local, protección de privacidad y exportación HTML/Markdown', async () => {
  const {analyzeFlowDynamics, buildLocalBriefing, selectCleanKeyframes, generateFrontierBriefing, exportBriefingHtml, exportBriefingMarkdown} = await import('../../src/intelligence/briefing.ts');
  const {runTool} = await import('../../src/intelligence/tools.ts');
  const {streetSessions, lightCsv} = makeStreetSessions();

  // Flujo y privacidad: streetSessions tiene privacyMode: 'aggregate', así que nunca debe seleccionar fotogramas
  const aggWithThumb: SessionRecord = {
    ...streetSessions[0]!,
    events: [{...streetSessions[0]!.events[0]!, thumb: 'data:image/jpeg;base64,AAAA'}],
  };
  assert.deepEqual(selectCleanKeyframes(aggWithThumb, true), [], 'en modo Calle agregada nunca se adjuntan fotogramas');

  const standardWithThumbs: SessionRecord = {
    ...aggWithThumb,
    privacyMode: 'personal',
    events: [
      {...aggWithThumb.events[0]!, severity: 'anomaly', thumb: 'data:image/jpeg;base64,AAAA'},
      {id: 'e-n', atSec: 20, kind: 'line_cross', title: 'Cruce', detail: 'Paso', severity: 'notable', thumb: 'data:image/jpeg;base64,BBBB'},
      {id: 'e-i', atSec: 30, kind: 'zone_enter', title: 'Entrada', detail: 'Paso', severity: 'info', thumb: 'data:image/jpeg;base64,CCCC'},
    ],
  };
  assert.equal(selectCleanKeyframes(standardWithThumbs, true).length, 2, 'en modo estándar selecciona como máximo 2 fotogramas limpios');
  assert.equal(selectCleanKeyframes(standardWithThumbs, false).length, 0, 'si el usuario desactiva fotogramas, envía 0');

  const flow = analyzeFlowDynamics(streetSessions[0]!);
  assert.equal(flow.totalElements, 14);
  assert.equal(flow.dominantDirection, 'izquierda → derecha');
  assert.ok(flow.flowRatePerMin > 0);

  const localBrief = buildLocalBriefing(streetSessions, [lightCsv], [], [], 'pasillo-4');
  assert.equal(localBrief.source, 'local');
  assert.ok(localBrief.keyMetrics.length >= 4);
  assert.ok(localBrief.timelineHighlights.length > 0);
  assert.ok(localBrief.anomalies.length > 0);
  assert.ok(localBrief.causalHypotheses.length > 0);

  // Herramientas 13 y 14 componibles
  const tFlow = runTool('analyze_flow_dynamics', {sessionId: 'pasillo-1'}, {sessions: streetSessions, sources: [lightCsv], rules: [], hypotheses: []});
  assert.equal(tFlow.ok, true);
  assert.ok(tFlow.summary.includes('izquierda → derecha'));
  const tBrief = runTool('generate_intelligence_briefing', {sessionId: 'pasillo-4'}, {sessions: streetSessions, sources: [lightCsv], rules: [], hypotheses: []});
  assert.equal(tBrief.ok, true);
  assert.ok(tBrief.evidence.length > 0);

  // Informe frontera con Mistral Large 4 (caller simulado): valida y recorta marcas fuera de duración
  const frontier = await generateFrontierBriefing({
    sessions: streetSessions,
    sources: [lightCsv],
    rules: [],
    hypotheses: [],
    focusSessionId: 'pasillo-4',
    includeKeyframes: true,
  }, async (_q, _ctx, imgs) => {
    assert.equal(imgs, undefined, 'pasillo-4 es agregado, no debe enviar imágenes');
    return {
      model: 'mistral-large-4-0',
      cached: false,
      cost: 2900,
      answer: {
        title: 'Informe frontera · Pasillo',
        executive_summary: 'Caída brusca del recuento de 14 a 5 elementos desde las 12:00 coincidiendo con contraluz.',
        situation_picture: 'Se analizaron 6 sesiones de 120 s con correlación fuerte frente a iluminación.csv.',
        key_metrics: [{label: 'Recuento', value: '5 elem.', context: '-64 % vs mañana'}],
        timeline_highlights: [
          {session_id: 'pasillo-4', at_sec: '45.0', title: 'Caída de recuento', detail: 'Solo 5 elementos', severity: 'anomaly'},
          {session_id: 'pasillo-4', at_sec: '9999', title: 'Marca fuera de rango', detail: 'Debe descartar atSec', severity: 'info'},
        ],
        anomalies: [{title: 'Contraluz', explanation: 'Bajada de 445 a 120 lux', session_id: 'pasillo-4', at_sec: '45'}],
        causal_hypotheses: [{title: 'Contraluz', statement: 'Reduce contraste de detección', status: 'principal'}],
        recommended_actions: ['Repetir prueba a las 12:00 con foco lateral'],
        claims: [
          {statement: 'El recuento baja con el contraluz', kind: 'inferencia', start_sec: '40', end_sec: '60', evidence: 'cronología local'},
          {statement: 'Pasaron 999 elementos', kind: 'confirmado', start_sec: '10', end_sec: '20', evidence: 'viñeta 2'},
          {statement: 'Se repetirá mañana', kind: 'prediccion', start_sec: '9999', end_sec: '9999', evidence: 'patrón diario'},
        ],
        provisional_review: [{text: 'Se ve: carrito', verdict: 'descartada', at_sec: '12', reason: 'Es una papelera'}],
        uncertainty: 'Falta aislar volumen real de tránsito.',
        confidence: 'alta',
        refusal: '',
      },
    };
  });
  // Afirmaciones: un «confirmado» con una cifra sin respaldo se rebaja a inferencia; un intervalo fuera de la duración se descarta.
  assert.equal(frontier.claims?.length, 3);
  assert.equal(frontier.claims![0]!.checked, true);
  assert.equal(frontier.claims![1]!.kind, 'inferencia', 'un «confirmado» con 999 (cifra inexistente) no puede quedar confirmado');
  assert.equal(frontier.claims![1]!.checked, false);
  assert.equal(frontier.claims![2]!.startSec, undefined);
  assert.equal(frontier.claims![2]!.kind, 'prediccion');
  assert.equal(frontier.provisionalReview?.[0]?.verdict, 'descartada');
  assert.equal(frontier.source, 'mistral_frontier');
  assert.equal(frontier.model, 'mistral-large-4-0');
  assert.equal(frontier.timelineHighlights[0]!.atSec, 45);
  assert.equal(frontier.timelineHighlights[1]!.atSec, undefined, 'una marca temporal > durationSec debe descartarse');

  const html = exportBriefingHtml(frontier);
  assert.ok(html.includes('Informe frontera · Pasillo') && html.includes('mistral-large-4-0'));
  const md = exportBriefingMarkdown(frontier);
  assert.ok(md.includes('# Informe frontera · Pasillo') && md.includes('Contraluz'));
  assert.ok(md.includes('## Afirmaciones y su respaldo') && md.includes('**Predicción · sin intervalo:**'));
  assert.ok(html.includes('Revisión de lo anotado en directo') && html.includes('Descartada'));
});

test('auditoría 17: cabeza SigLIP 2 ViT-B/16 Q4 (768D) carga íntegra y puntúa vectores unitarios 768D', async () => {
  const {loadHead, suggest} = await import('../../src/perception/prior.ts');
  const raw = JSON.parse(readFileSync(new URL('../../public/models/cabezas/t5-siglip2-cabeza-1.0.0.json', import.meta.url), 'utf8')) as HeadFile;
  const loaded = await loadHead(raw, {espacio: 'siglip2-b16-q4-pooler-v1', taxonomia: '1.0.0'});
  assert.equal(loaded.espacio, 'siglip2-b16-q4-pooler-v1');
  assert.equal(loaded.dimension, 768);
  assert.equal(loaded.classes.length, 90);
  const v = new Float32Array(768).fill(1 / Math.sqrt(768));
  const s = suggest(loaded, v);
  assert.ok(Number.isFinite(s.score) && s.confidence >= 0 && s.confidence <= 1);
});




