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
  assert.ok(runtimePolicy.value.priorSoftMargin >= 0.95, 'adoptar debe modificar realmente runtimePolicy');
  assert.equal(priorVisual(borderline, null), null, 'tras adoptar, la sugerencia inestable deja de mostrarse');

  await revertLearningCycle(proposal.id);
  assert.equal(runtimePolicy.value.priorSoftMargin, 0.8, 'revertir debe restaurar el umbral exacto anterior');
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
  assert.deepEqual(receivedTraces, [0, 2], 'en el paso 2 Mistral debe recibir los resultados de las 2 herramientas ejecutadas');
  assert.equal(out.totalCostMicroUsd, 550);
  assert.equal(out.result.toolsUsed?.length, 2);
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
  assert.equal(out.result.evidence.length, 1, 'debe descartar la cita de 999 s (duración real 120 s)');
  assert.equal(out.result.evidence[0]!.atSec, 45);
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

