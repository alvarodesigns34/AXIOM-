// Motor de descubrimiento de patrones, hipótesis falsables y evaluación de predicciones frente a resultados reales.
import type {DataSourceRecord, HypothesisRecord, SessionRecord} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones} from '../lab/physics.ts';
import {correlateSourcesWithSessions, sessionPrimaryMetric} from './sources.ts';
import {num} from './es.ts';

/** Extrae el valor real medido en una sesión para la métrica de una predicción. */
export function extractSessionMetric(
  session: SessionRecord,
  metric: NonNullable<HypothesisRecord['prediction']>['metric'],
): number | null {
  if (metric === 'anomaly_count') return session.summary.anomalyCount;
  if (metric === 'transit_time') {
    const {transits} = analyzeZones(session.trajectories, session.zones);
    if (!transits.length) return null;
    return transits.reduce((s, t) => s + t.transitSec, 0) / transits.length;
  }
  for (const tr of session.trajectories) {
    if (metric === 'period') {
      const p = tr.pendulum ?? analyzePendulum(tr.points);
      if (p.valid) return p.periodZeroCross;
    }
    if (metric === 'speed' || metric === 'lateral_drift') {
      const r = tr.ramp ?? analyzeRamp(tr.points);
      if (r.valid) return metric === 'speed' ? r.speedOls : r.lateralEndMax;
    }
  }
  return null;
}

/**
 * Contrasta hipótesis abiertas con una nueva sesión real: si la predicción cae dentro del rango esperado,
 * marca `matched: true` y actualiza el estado; si se desvía claramente, la refuta con evidencia exacta.
 */
export function evaluateHypothesesAgainstSession(
  hypotheses: HypothesisRecord[],
  session: SessionRecord,
): {updated: HypothesisRecord[]; evaluated: {hypothesis: HypothesisRecord; matched: boolean; actual: number}[]} {
  const evaluated: {hypothesis: HypothesisRecord; matched: boolean; actual: number}[] = [];
  const updated = hypotheses.map(h => {
    if (h.deleted || h.status !== 'open' || !h.prediction) return h;
    if (h.prediction.sceneTag && h.prediction.sceneTag !== session.sceneTag) return h;
    if (h.evidenceSessionIds.includes(session.id)) return h;
    const actual = extractSessionMetric(session, h.prediction.metric);
    if (actual === null) return h;
    const [lo, hi] = h.prediction.expectedRange;
    const matched = actual >= lo && actual <= hi;
    const next: HypothesisRecord = {
      ...h,
      status: matched ? 'supported' : 'refuted',
      evidenceSessionIds: [...h.evidenceSessionIds, session.id],
      prediction: {...h.prediction, evaluatedSessionId: session.id, actualValue: actual, matched},
      updatedAt: Date.now(),
    };
    evaluated.push({hypothesis: next, matched, actual});
    return next;
  });
  return {updated, evaluated};
}

/**
 * Descubre patrones por iniciativa propia cruzando sesiones y fuentes CSV, y propone hipótesis con predicción
 * falsable para la siguiente observación.
 */
export function discoverPatterns(
  sessions: SessionRecord[],
  sources: DataSourceRecord[],
  existing: HypothesisRecord[] = [],
): Omit<HypothesisRecord, 'id' | 'createdAt' | 'updatedAt'>[] {
  const active = sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const proposed: Omit<HypothesisRecord, 'id' | 'createdAt' | 'updatedAt'>[] = [];
  const hasTitle = (t: string) => existing.some(h => !h.deleted && h.title.toLowerCase() === t.toLowerCase());

  // 1. Patrón de desviación lateral repetida al final de trayectorias de rampa.
  const driftCases: {session: SessionRecord; dir: 'izquierda' | 'derecha'; val: number; unit: string}[] = [];
  for (const s of active) {
    for (const tr of s.trajectories) {
      const r = tr.ramp ?? analyzeRamp(tr.points);
      if (r.valid && r.driftedBeforeEnd && r.lateralDirection !== 'recto') {
        driftCases.push({session: s, dir: r.lateralDirection, val: r.lateralEndMax, unit: r.unit});
      }
    }
  }
  if (driftCases.length >= 2) {
    const leftCount = driftCases.filter(d => d.dir === 'izquierda').length;
    const rightCount = driftCases.length - leftCount;
    const dom = leftCount >= rightCount ? 'izquierda' : 'derecha';
    const title = `Desviación sistemática hacia la ${dom} al final del recorrido`;
    if (!hasTitle(title)) {
      const avg = driftCases.reduce((s, d) => s + d.val, 0) / driftCases.length;
      const unit = driftCases[0]!.unit;
      proposed.push({
        title,
        statement: `En ${driftCases.length} sesiones el objeto se desvía hacia la ${dom} en el último 40 % del trayecto (desviación media ${num(avg, 3)} ${unit}). Puede deberse a inclinación transversal de la superficie o asimetría en las ruedas/guía.`,
        source: 'axiom',
        status: 'open',
        kind: 'causal',
        evidenceSessionIds: [...new Set(driftCases.map(d => d.session.id))],
        prediction: {
          metric: 'lateral_drift',
          expectedRange: [Number((avg * 0.65).toFixed(3)), Number((avg * 1.35).toFixed(3))],
          unit,
          sceneTag: driftCases[0]!.session.sceneTag,
        },
      });
    }
  }

  // 2. Tendencia de velocidad o período entre sesiones de una misma escena.
  const byScene = new Map<string, SessionRecord[]>();
  for (const s of active) {
    const arr = byScene.get(s.sceneTag) ?? [];
    arr.push(s);
    byScene.set(s.sceneTag, arr);
  }
  for (const [sceneTag, list] of byScene) {
    const metrics = list.map(s => ({s, m: sessionPrimaryMetric(s)})).filter(x => x.m !== null);
    if (metrics.length >= 3 && metrics[0]!.m!.name === 'velocidad') {
      const vals = metrics.map(x => x.m!.value);
      const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
      const sd = Math.sqrt(vals.reduce((a, v) => a + (v - mean) ** 2, 0) / Math.max(1, vals.length - 1));
      const title = `Rango esperado de velocidad en «${sceneTag}»`;
      if (!hasTitle(title) && mean > 0) {
        const half = Math.max(0.04, 1.5 * sd);
        proposed.push({
          title,
          statement: `A partir de ${vals.length} sesiones en «${sceneTag}», la velocidad media se sitúa en ${num(mean, 2)} ${metrics[0]!.m!.unit} (±${num(sd, 2)}).`,
          source: 'axiom',
          status: 'open',
          kind: 'prediccion',
          evidenceSessionIds: metrics.map(x => x.s.id),
          prediction: {
            metric: 'speed',
            expectedRange: [Number(Math.max(0, mean - half).toFixed(2)), Number((mean + half).toFixed(2))],
            unit: metrics[0]!.m!.unit,
            sceneTag,
          },
        });
      }
    }
  }

  // 3. Correlaciones fuertes con fuentes CSV importadas.
  for (const corr of correlateSourcesWithSessions(sources, active)) {
    const title = `Relación entre «${corr.column}» y ${corr.metric}`;
    if (!hasTitle(title)) {
      proposed.push({
        title,
        statement: corr.summary,
        source: 'axiom',
        status: 'open',
        kind: 'correlacion',
        evidenceSessionIds: active.slice(-corr.n).map(s => s.id),
      });
    }
  }

  return proposed;
}
