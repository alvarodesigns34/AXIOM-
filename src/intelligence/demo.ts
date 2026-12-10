// Conjunto de ejemplo interactivo (opt-in, claramente etiquetado mode: 'demo') para explorar de inmediato
// todas las capacidades de investigación en el iPhone sin tocar nunca la memoria personal ni conjuntos sellados.
import type {DataSourceRecord, HypothesisRecord, SessionRecord, WatchRule} from './types.ts';
import {analyzePendulum, analyzeRamp} from '../lab/physics.ts';

function buildRampPoints(speed: number, accel: number, driftEndM: number, duration = 2.0, n = 28) {
  const pts = [];
  for (let i = 0; i < n; i++) {
    const t = (i / (n - 1)) * duration;
    const u = i / (n - 1);
    const s = speed * t + 0.5 * accel * t * t;
    // Desviación suave solo a partir del 60 % del recorrido (permite probar la pregunta retroactiva real).
    const drift = u > 0.6 ? driftEndM * ((u - 0.6) / 0.4) ** 1.6 : 0.002 * Math.sin(i);
    pts.push({
      t: Number(t.toFixed(3)),
      x: Number((0.12 + 0.76 * u).toFixed(4)),
      y: Number((0.50 + drift * 0.9).toFixed(4)),
      mx: Number(s.toFixed(4)),
      my: Number((0.20 + drift).toFixed(4)),
    });
  }
  return pts;
}

function buildPendulumPoints(periodSec: number, duration = 5.4, n = 64) {
  const pts = [];
  const omega = (2 * Math.PI) / periodSec;
  for (let i = 0; i < n; i++) {
    const t = (i / (n - 1)) * duration;
    const damp = Math.exp(-0.04 * t);
    const xM = 0.24 * damp * Math.sin(omega * t);
    const yM = 0.04 * (xM * xM);
    pts.push({
      t: Number(t.toFixed(3)),
      x: Number((0.50 + xM * 1.3).toFixed(4)),
      y: Number((0.62 - yM).toFixed(4)),
      mx: Number((0.40 + xM).toFixed(4)),
      my: Number((0.25 + yM).toFixed(4)),
    });
  }
  return pts;
}

/** Genera sesiones, regla sin código, tabla CSV e hipótesis de ejemplo coherentes entre sí. */
export function buildDemoBundle(): {
  sessions: SessionRecord[];
  rules: WatchRule[];
  sources: DataSourceRecord[];
  hypotheses: HypothesisRecord[];
} {
  const now = Date.now();
  const day = 86_400_000;
  const zones = [
    {id: 'z-inicio', name: 'Zona A', kind: 'zone' as const, box: {x: 0.08, y: 0.22, w: 0.22, h: 0.56}},
    {id: 'z-final', name: 'Final', kind: 'zone' as const, box: {x: 0.72, y: 0.22, w: 0.22, h: 0.56}},
  ];

  const rampSpecs = [
    {id: 'demo-rampa-1', title: 'Rampa · Ensayo 1 (10°)', daysAgo: 7, tilt: 10, v: 0.42, a: 0.14, drift: -0.042, anomaly: false},
    {id: 'demo-rampa-2', title: 'Rampa · Ensayo 2 (15°)', daysAgo: 5, tilt: 15, v: 0.61, a: 0.22, drift: -0.056, anomaly: false},
    {id: 'demo-rampa-3', title: 'Rampa · Ensayo 3 (20°)', daysAgo: 3, tilt: 20, v: 0.80, a: 0.30, drift: -0.068, anomaly: false},
    {id: 'demo-rampa-4', title: 'Rampa · Ensayo 4 (15° · freno anómalo)', daysAgo: 1, tilt: 15, v: 0.29, a: -0.05, drift: -0.074, anomaly: true},
  ];

  const sessions: SessionRecord[] = rampSpecs.map(spec => {
    const pts = buildRampPoints(spec.v, spec.a, spec.drift, spec.anomaly ? 2.8 : 1.7);
    const ramp = analyzeRamp(pts);
    const startedAt = now - spec.daysAgo * day;
    const events: SessionRecord['events'] = [
      {id: spec.id + '-e1', atSec: 0.15, kind: 'zone_enter', title: 'Entrada en Zona A', detail: `Coche entra en Zona A (inclinación ${spec.tilt}°).`, severity: 'info', trackId: 1, zoneId: 'z-inicio', box: zones[0]!.box},
      {id: spec.id + '-e2', atSec: Number((pts.at(-1)!.t * 0.75).toFixed(2)), kind: 'moved', title: 'Tramo final del recorrido', detail: `Velocidad OLS ${ramp.speedOls.toFixed(2)} m/s · Theil-Sen ${ramp.speedRobust.toFixed(2)} m/s (${ramp.methodAgreement}).`, severity: 'notable', trackId: 1},
      {id: spec.id + '-e3', atSec: pts.at(-1)!.t, kind: spec.anomaly ? 'anomaly' : 'zone_enter', title: spec.anomaly ? 'Anomalía de tránsito (más lento de lo habitual)' : 'Llegada a Final', detail: spec.anomaly ? `Tardó ${pts.at(-1)!.t.toFixed(2).replace('.', ',')} s (z = +3,1 respecto a ensayos previos en 15°).` : `Llegada en ${pts.at(-1)!.t.toFixed(2).replace('.', ',')} s.`, severity: spec.anomaly ? 'anomaly' : 'info', trackId: 1, zoneId: 'z-final', metricValue: pts.at(-1)!.t, metricUnit: 's', zScore: spec.anomaly ? 3.1 : undefined, box: zones[1]!.box},
    ];
    return {
      id: spec.id,
      title: spec.title,
      sceneTag: 'rampa-demo',
      mode: 'demo',
      startedAt,
      endedAt: startedAt + Math.round(pts.at(-1)!.t * 1000),
      durationSec: pts.at(-1)!.t,
      calibrated: true,
      calibration: {width: 1.0, height: 0.6, residual: 0.004},
      sensor: {tiltDeg: spec.tilt},
      zones,
      trajectories: [{id: spec.id + '-t1', trackId: 1, label: 'coche', conceptId: null, startSec: 0, endSec: pts.at(-1)!.t, dwellSec: pts.at(-1)!.t, points: pts, ramp}],
      events,
      summary: {
        objectCount: 1, eventCount: events.length, anomalyCount: spec.anomaly ? 1 : 0, changeScore: 0.34,
        headline: `${ramp.speedOls.toFixed(2)} m/s · inclinación ${spec.tilt}°` + (spec.anomaly ? ' · 1 anomalía' : ''),
      },
      updatedAt: startedAt,
    };
  });

  // Sesión de péndulo (T ≈ 1,42 s, L ≈ 50 cm)
  const pPts = buildPendulumPoints(1.42);
  const pend = analyzePendulum(pPts);
  const pStart = now - 2 * day;
  sessions.push({
    id: 'demo-pendulo-1',
    title: 'Péndulo · Hilo 50 cm',
    sceneTag: 'pendulo-demo',
    mode: 'demo',
    startedAt: pStart,
    endedAt: pStart + 5400,
    durationSec: 5.4,
    calibrated: true,
    calibration: {width: 0.6, height: 0.5, residual: 0.003},
    zones: [],
    trajectories: [{id: 'demo-pendulo-t1', trackId: 1, label: 'peso', conceptId: null, startSec: 0, endSec: 5.4, dwellSec: 5.4, points: pPts, pendulum: pend}],
    events: [
      {id: 'demo-p-e1', atSec: 0.71, kind: 'measurement', title: 'Período contrastado por 2 métodos', detail: `Cruces por equilibrio ${pend.periodZeroCross.toFixed(3)} s vs picos ${pend.periodPeaks?.toFixed(3) ?? '—'} s (${pend.methodAgreement}).`, severity: 'notable', metricValue: pend.periodZeroCross, metricUnit: 's'},
    ],
    summary: {objectCount: 1, eventCount: 1, anomalyCount: 0, changeScore: 0.28, headline: `Período ${pend.periodZeroCross.toFixed(2)} s · L equiv. ${pend.equivalentLengthM ? (pend.equivalentLengthM * 100).toFixed(0) + ' cm' : '—'}`},
    updatedAt: pStart,
  });

  const rules: WatchRule[] = [{
    id: 'demo-rule-transit',
    name: 'Tránsito Zona A → Final (aviso anomalía)',
    naturalText: 'Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual',
    enabled: true,
    trigger: 'zone_enter',
    sourceZone: 'Zona A',
    targetZone: 'Final',
    objectFilter: 'coche',
    measure: 'transit_time',
    condition: 'anomaly_zscore',
    threshold: 2.0,
    baselineValues: [1.55, 1.52, 1.50],
    createdAt: now - 6 * day,
    updatedAt: now - 1 * day,
  }];

  const sources: DataSourceRecord[] = [{
    id: 'demo-csv-rampa',
    name: 'hoja-rampa-angulos.csv',
    kind: 'csv',
    columns: ['sesion', 'angulo_deg', 'masa_g', 'superficie'],
    rows: [
      {sesion: 'Ensayo 1', angulo_deg: 10, masa_g: 120, superficie: 'madera'},
      {sesion: 'Ensayo 2', angulo_deg: 15, masa_g: 120, superficie: 'madera'},
      {sesion: 'Ensayo 3', angulo_deg: 20, masa_g: 120, superficie: 'madera'},
      {sesion: 'Ensayo 4', angulo_deg: 15, masa_g: 120, superficie: 'madera con roce'},
    ],
    linkedSceneTag: 'rampa-demo',
    importedAt: now - 2 * day,
    updatedAt: now - 2 * day,
  }];

  const hypotheses: HypothesisRecord[] = [{
    id: 'demo-hyp-1',
    title: 'Velocidad proporcional al ángulo de rampa',
    statement: 'A mayor ángulo de inclinación (10° → 20°), la velocidad media sube de forma casi lineal; en 15° sin roce debería situarse entre 0,55 y 0,72 m/s.',
    source: 'axiom',
    status: 'open',
    kind: 'prediccion',
    evidenceSessionIds: ['demo-rampa-1', 'demo-rampa-2', 'demo-rampa-3'],
    prediction: {metric: 'speed', expectedRange: [0.55, 0.72], unit: 'm/s', sceneTag: 'rampa-demo'},
    createdAt: now - 2 * day,
    updatedAt: now - 2 * day,
  }];

  return {sessions, rules, sources, hypotheses};
}
