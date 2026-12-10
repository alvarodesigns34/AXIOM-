/// <reference types="node" />
// Pruebas unitarias de la plataforma de inteligencia de AXIOM:
// física multimétodo (rampa + péndulo + zonas), reglas en español natural, CSV/correlaciones,
// hipótesis/predicciones, investigación retroactiva («¿se desviaba antes del final?») y re-escaneo.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {analyzePendulum, analyzeRamp, analyzeZones, frameChangeScore, robustAnomalyZ} from '../../src/lab/physics.ts';
import {compileNaturalRule, evaluateRuleOnSession} from '../../src/intelligence/rules.ts';
import {correlateSourcesWithSessions, parseCsv} from '../../src/intelligence/sources.ts';
import {discoverPatterns, evaluateHypothesesAgainstSession} from '../../src/intelligence/hypotheses.ts';
import {investigateLocally} from '../../src/intelligence/query.ts';
import {clusterHardCases, proposeLearningCycle, rescanOldSessions} from '../../src/intelligence/learning.ts';
import {buildDemoBundle} from '../../src/intelligence/demo.ts';

test('analyzeRamp mide velocidad por 2 métodos, aceleración y detecta desviación lateral al final', () => {
  const straight = Array.from({length: 25}, (_, i) => {
    const t = i * 0.1;
    return {t, x: 0.1 + 0.3 * t, y: 0.5, mx: 0.4 * t + 0.5 * 0.2 * t * t, my: 0.2};
  });
  const rStraight = analyzeRamp(straight);
  assert.equal(rStraight.valid, true);
  assert.equal(rStraight.methodAgreement, 'coinciden');
  assert.ok(Math.abs(rStraight.accel - 0.2) < 0.03, `aceleración ${rStraight.accel}`);
  assert.equal(rStraight.driftedBeforeEnd, false);

  const drifted = Array.from({length: 25}, (_, i) => {
    const t = i * 0.1;
    const u = i / 24;
    const drift = u > 0.6 ? -0.08 * ((u - 0.6) / 0.4) : 0;
    return {t, x: 0.1 + 0.3 * t, y: 0.5 + drift, mx: 0.5 * t, my: 0.2 + drift};
  });
  const rDrifted = analyzeRamp(drifted);
  assert.equal(rDrifted.valid, true);
  assert.equal(rDrifted.driftedBeforeEnd, true);
  assert.equal(rDrifted.lateralDirection, 'derecha');
  assert.ok(rDrifted.lateralEndMax > 0.06);
});

test('analyzePendulum contrasta cruces por cero y picos, y recupera período y longitud equivalente', () => {
  const T = 1.42; // L ≈ 0.50 m
  const omega = (2 * Math.PI) / T;
  const pts = Array.from({length: 70}, (_, i) => {
    const t = i * 0.08;
    const x = 0.25 * Math.sin(omega * t);
    return {t, x: 0.5 + x, y: 0.6, mx: 0.4 + x, my: 0.2};
  });
  const p = analyzePendulum(pts);
  assert.equal(p.valid, true);
  assert.equal(p.methodAgreement, 'coinciden');
  assert.ok(Math.abs(p.periodZeroCross - T) < 0.04, `T=${p.periodZeroCross}`);
  assert.ok(p.equivalentLengthM !== null && Math.abs(p.equivalentLengthM - 0.5) < 0.04, `L=${p.equivalentLengthM}`);
});

test('frameChangeScore compensa cambios globales de luz y detecta cambios reales de escena', () => {
  const base = Float32Array.from({length: 48}, (_, i) => 80 + (i % 6) * 5);
  const brighter = Float32Array.from(base, v => v + 45);
  assert.ok(frameChangeScore(base, brighter) < 0.01, 'cambio uniforme de luz no es anomalía');
  const changed = Float32Array.from(base, (v, i) => i < 16 ? v + 90 : v);
  assert.ok(frameChangeScore(base, changed) > 0.15, 'cambio local real sí supera el umbral');
  assert.ok(Math.abs(robustAnomalyZ(10, [2, 2.1, 1.9, 2.05])) > 5);
});

test('compileNaturalRule compila español natural y detecta tránsitos anómalos sobre sesiones', () => {
  const demo = buildDemoBundle();
  const compiled = compileNaturalRule('Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual');
  assert.equal(compiled.measure, 'transit_time');
  assert.equal(compiled.condition, 'anomaly_zscore');
  assert.equal(compiled.objectFilter, 'coche');
  const rule = {...compiled, id: 'r1', createdAt: 0, updatedAt: 0, baselineValues: [1.5, 1.52, 1.48]};
  const slowSession = demo.sessions.find(s => s.id === 'demo-rampa-4')!;
  const hits = evaluateRuleOnSession(rule, slowSession);
  assert.equal(hits.length, 1);
  assert.equal(hits[0]!.alert, true);
  const {transits} = analyzeZones(slowSession.trajectories, slowSession.zones);
  assert.equal(transits.length, 1);
});

test('parseCsv + correlateSourcesWithSessions detecta correlación real con sesiones de rampa', () => {
  const demo = buildDemoBundle();
  const csv = parseCsv('sesion;angulo_deg;masa_g\nEnsayo 1;10;120\nEnsayo 2;15;120\nEnsayo 3;20;120\n');
  assert.deepEqual(csv.columns, ['sesion', 'angulo_deg', 'masa_g']);
  assert.equal(csv.rows[0]!.angulo_deg, 10);
  const corrs = correlateSourcesWithSessions([{id: 'c1', name: 'rampa.csv', kind: 'csv', ...csv, linkedSceneTag: 'rampa-demo', importedAt: 0, updatedAt: 0}], demo.sessions.slice(0, 3));
  assert.ok(corrs.length >= 1);
  assert.ok(corrs[0]!.r > 0.95, `r=${corrs[0]!.r}`);
});

test('investigateLocally responde retroactivamente «¿se desviaba antes de llegar al final?» con citas clicables', () => {
  const demo = buildDemoBundle();
  const res = investigateLocally('¿Se desviaba el coche antes de llegar al final?', demo.sessions, demo.sources, demo.rules, demo.hypotheses);
  assert.match(res.answer, /^Sí:/);
  assert.ok(res.evidence.length >= 3);
  assert.ok(res.evidence.every(e => Boolean(e.sessionId && e.sessionTitle)));
});

test('hipótesis, predicciones y ciclo de mejora recurrente con re-escaneo retroactivo', () => {
  const demo = buildDemoBundle();
  const patterns = discoverPatterns(demo.sessions, demo.sources, []);
  assert.ok(patterns.length >= 1);
  // Cada patrón declara su naturaleza: predicción, correlación o causa por comprobar; nunca se presentan igual.
  assert.ok(patterns.every(p => p.kind === 'prediccion' || p.kind === 'correlacion' || p.kind === 'causal'));
  assert.ok(patterns.filter(p => p.prediction).every(p => p.kind !== 'correlacion'), 'una correlación no lleva rango predicho');
  for (const p of patterns.filter(x => x.kind === 'correlacion')) assert.equal(p.prediction, undefined);
  const evalRes = evaluateHypothesesAgainstSession(demo.hypotheses, demo.sessions[3]!);
  assert.equal(evalRes.evaluated.length, 1);
  assert.equal(evalRes.evaluated[0]!.matched, false, 'el ensayo con freno anómalo refuta el rango sin roce');

  const clusters = clusterHardCases([
    {id: 'h1', at: 1, kind: 'low_margin', detectorLabel: 'cup', priorBest: 'taza', priorScore: 0.3, priorMargin: 0.4},
    {id: 'h2', at: 2, kind: 'low_margin', detectorLabel: 'cup', priorBest: 'taza', priorScore: 0.2, priorMargin: 0.5},
  ]);
  assert.equal(clusters.length, 1);
  const retro = rescanOldSessions(demo.sessions, demo.rules);
  assert.ok(retro.length >= 1);
  const cycle = proposeLearningCycle([], demo.sessions, demo.rules);
  assert.ok(cycle !== null && cycle.retroactiveFindings.length >= 1);
});
