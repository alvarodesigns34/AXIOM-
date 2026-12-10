// Reglas en español natural sin código: compilación declarativa (sin eval) y evaluación
// con verificación geométrica real de cruces por líneas y zonas (y soporte para sesiones agregadas).
import type {SessionEvent, SessionRecord, WatchRule, ZoneDef} from './types.ts';
import {analyzeRamp, analyzeZones, countLineCrossings, robustAnomalyZ} from '../lab/physics.ts';
import {num} from './es.ts';

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

/**
 * Compila una frase natural en español a una WatchRule declarativa (sin eval ni código dinámico).
 * Ej.: «Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual».
 */
export function compileNaturalRule(text: string, zones: ZoneDef[] = []): Omit<WatchRule, 'id' | 'createdAt' | 'updatedAt'> {
  const clean = text.trim();
  const q = norm(clean);

  const wantsTransit = /(tarda|tiempo.*llegar|llegar al final|hasta.*zona|transito|de .* a )/.test(q);
  const wantsDwell = /(quieto|parado|permanec|deten|espera|en la zona)/.test(q);
  const wantsSpeed = /(velocidad|rapido|lento|m\/s|km\/h)/.test(q);
  const wantsDrift = /(desvi|torc|recto|lateral)/.test(q);
  const wantsCrossCount = /(cuenta|contar|cuantos|recuento|numero de).*(cruc|pas|entr|linea|zona)/.test(q) ||
    (/(cruc|linea)/.test(q) && !wantsTransit && !wantsSpeed && !wantsDwell && !wantsDrift);

  const measure: WatchRule['measure'] = wantsTransit
    ? 'transit_time'
    : wantsDrift
      ? 'lateral_drift'
      : wantsSpeed
        ? 'speed'
        : wantsDwell
          ? 'dwell_time'
          : wantsCrossCount
            ? 'crossings'
            : 'count';

  const trigger: WatchRule['trigger'] = /linea|cruc/.test(q)
    ? 'line_cross'
    : /salg|salid/.test(q)
      ? 'zone_exit'
      : wantsDwell
        ? 'dwell_gt'
        : wantsSpeed
          ? 'speed_gt'
          : /cambi|escena|luz/.test(q)
            ? 'scene_change'
            : /entr|zona/.test(q)
              ? 'zone_enter'
              : 'object_appears';

  const zoneNames = zones.map(z => z.name);
  let sourceZone: string | undefined;
  let targetZone: string | undefined;
  const zm = clean.match(/zona\s+([a-z0-9áéíóúñ_-]+)/i);
  if (zm?.[1]) sourceZone = 'Zona ' + zm[1].toUpperCase();
  else if (/linea/.test(q)) sourceZone = zones.find(z => z.kind === 'line')?.name ?? zoneNames[0] ?? 'Línea central';
  else if (zoneNames[0] && q.includes(norm(zoneNames[0]))) sourceZone = zoneNames[0];
  else if (wantsTransit || wantsCrossCount) sourceZone = zoneNames[0] ?? 'Zona A';

  if (/final|meta|salida/.test(q)) targetZone = zoneNames.find(n => /final|meta|salida/i.test(n)) ?? 'Final';
  else if (zoneNames[1]) targetZone = zoneNames[1];

  let objectFilter: string | undefined;
  const objMatch = clean.match(/(?:un|una|el|la|cada)\s+([a-záéíóúñ]{3,20})\s+(?:cruce|entre|salga|pase|se mueva|permanezca|baje)/i);
  if (objMatch?.[1] && !['vez', 'objeto', 'pieza', 'cosa', 'elemento', 'zona'].includes(norm(objMatch[1]))) {
    objectFilter = objMatch[1].toLowerCase();
  }

  let condition: WatchRule['condition'] = 'anomaly_zscore';
  let threshold = 2.0;
  const gtMatch = q.match(/(?:mas de|super[ea]n?|exced[ea]n?|mayor(?: que)?|>)\s*(\d+(?:[.,]\d+)?)/i);
  const ltMatch = q.match(/(?:menos de|por debajo de|bajan? de|menor(?: que)?|<)\s*(\d+(?:[.,]\d+)?)/i);
  if (gtMatch?.[1]) {
    condition = 'gt';
    threshold = Number(gtMatch[1].replace(',', '.'));
  } else if (ltMatch?.[1]) {
    condition = 'lt';
    threshold = Number(ltMatch[1].replace(',', '.'));
  } else if (wantsDwell && !/habitual|normal|anom/.test(q)) {
    condition = 'gt';
    threshold = 5;
  }

  const shortName = wantsTransit
    ? `Tránsito ${sourceZone ?? 'A'} → ${targetZone ?? 'Final'}`
    : wantsCrossCount
      ? `Cruces en ${sourceZone ?? 'zona'}`
      : wantsDrift
        ? 'Desviación lateral'
        : wantsSpeed
          ? 'Control de velocidad'
          : wantsDwell
            ? 'Tiempo de parada'
            : 'Recuento en escena';

  return {
    name: objectFilter ? `${shortName} (${objectFilter})` : shortName,
    naturalText: clean,
    enabled: true,
    trigger,
    sourceZone,
    targetZone,
    objectFilter,
    measure,
    condition,
    threshold,
    baselineValues: [],
  };
}

export interface RuleEvalHit {
  sessionId: string;
  sessionTitle: string;
  atSec: number;
  value: number;
  unit: string;
  alert: boolean;
  zScore?: number;
  summary: string;
  event: SessionEvent;
}

/** Evalúa una regla declarativa sobre una sesión (en vivo o retroactivamente) verificando cruces geométricos reales. */
export function evaluateRuleOnSession(rule: WatchRule, session: SessionRecord, priorBaseline: number[] = rule.baselineValues): RuleEvalHit[] {
  const hits: RuleEvalHit[] = [];
  const baseline = [...priorBaseline];
  const filterOk = (label: string) => !rule.objectFilter || norm(label).includes(norm(rule.objectFilter));
  const clampSec = (t: number) => Number(Math.min(session.durationSec, Math.max(0, t)).toFixed(2));

  const checkAlert = (val: number): {alert: boolean; z?: number} => {
    if (rule.condition === 'gt') return {alert: val > rule.threshold};
    if (rule.condition === 'lt') return {alert: val < rule.threshold};
    const z = robustAnomalyZ(val, baseline);
    return {alert: baseline.length >= 3 && Math.abs(z) >= rule.threshold, z};
  };

  if (rule.measure === 'transit_time') {
    const zones = session.zones.length >= 2 ? session.zones : [
      {id: 'z-start', name: rule.sourceZone ?? 'Zona A', kind: 'zone' as const, box: {x: 0.05, y: 0.1, w: 0.25, h: 0.8}},
      {id: 'z-end', name: rule.targetZone ?? 'Final', kind: 'zone' as const, box: {x: 0.72, y: 0.1, w: 0.25, h: 0.8}},
    ];
    const {transits} = analyzeZones(session.trajectories.filter(t => filterOk(t.label)), zones);
    for (const tr of transits) {
      const fromMatch = !rule.sourceZone || norm(tr.fromZone).includes(norm(rule.sourceZone)) || zones.length === 2;
      const toMatch = !rule.targetZone || norm(tr.toZone).includes(norm(rule.targetZone)) || zones.length === 2;
      if (!fromMatch || !toMatch) continue;
      const {alert, z} = checkAlert(tr.transitSec);
      const unit = 's';
      const atSec = clampSec(tr.endSec);
      const summary = `${tr.label}: tránsito ${tr.fromZone} → ${tr.toZone} en ${num(tr.transitSec, 2)} s` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec, value: tr.transitSec, unit, alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}-${Math.round(atSec * 10)}`,
          atSec, kind: alert ? 'anomaly' : 'rule_trigger',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', trackId: tr.trackId, ruleId: rule.id,
          metricValue: tr.transitSec, metricUnit: unit, zScore: z,
        },
      });
      baseline.push(tr.transitSec);
    }
    return hits;
  }

  if (rule.measure === 'crossings') {
    if (session.privacyMode === 'aggregate' && session.aggregate) {
      const targetKey = rule.sourceZone
        ? Object.keys(session.aggregate.lineCrossings).find(k => norm(k).includes(norm(rule.sourceZone!))) ??
          Object.keys(session.aggregate.zoneEntries).find(k => norm(k).includes(norm(rule.sourceZone!)))
        : undefined;
      const totalCross = targetKey
        ? (session.aggregate.lineCrossings[targetKey] ?? session.aggregate.zoneEntries[targetKey] ?? 0)
        : Object.values(session.aggregate.lineCrossings).reduce((a, b) => a + b, 0);
      const {alert, z} = checkAlert(totalCross);
      const summary = `Cruces agregados reales (${targetKey ?? 'todas las zonas'}): ${totalCross}` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec: session.durationSec, value: totalCross, unit: 'cruces', alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-cross`,
          atSec: session.durationSec, kind: alert ? 'anomaly' : 'line_cross',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', ruleId: rule.id,
          metricValue: totalCross, metricUnit: 'cruces', zScore: z,
        },
      });
      return hits;
    }

    const targetZone = (rule.sourceZone
      ? session.zones.find(z => norm(z.name).includes(norm(rule.sourceZone!)))
      : undefined) ?? session.zones[0] ?? {id: 'z-mid', name: rule.sourceZone ?? 'Línea central', kind: 'line' as const, box: {x: 0.48, y: 0.05, w: 0.04, h: 0.9}};
    const crossings = countLineCrossings(session.trajectories.filter(t => filterOk(t.label)), targetZone);
    const total = crossings.length;
    const atSec = clampSec(crossings.at(-1)?.atSec ?? session.durationSec);
    const {alert, z} = checkAlert(total);
    const summary = `Cruces geométricos reales en ${targetZone.name}: ${total}` + (alert ? ' (fuera de lo habitual)' : '');
    hits.push({
      sessionId: session.id, sessionTitle: session.title, atSec, value: total, unit: 'cruces', alert, zScore: z, summary,
      event: {
        id: `rule-${rule.id}-${session.id}-cross`,
        atSec, kind: alert ? 'anomaly' : 'line_cross',
        title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
        severity: alert ? 'anomaly' : 'notable', ruleId: rule.id, zoneId: targetZone.id,
        metricValue: total, metricUnit: 'cruces', zScore: z,
      },
    });
    return hits;
  }

  if (rule.measure === 'speed' || rule.measure === 'lateral_drift') {
    for (const tr of session.trajectories.filter(t => filterOk(t.label))) {
      const ramp = tr.ramp ?? analyzeRamp(tr.points);
      if (!ramp.valid) continue;
      const value = rule.measure === 'speed' ? ramp.speedOls : ramp.lateralEndMax;
      const unit = rule.measure === 'speed' ? (ramp.unit === 'm' ? 'm/s' : 'u/s') : ramp.unit;
      const {alert, z} = checkAlert(value);
      const atSec = clampSec(tr.endSec);
      const summary = rule.measure === 'speed'
        ? `${tr.label}: velocidad ${num(value, 2)} ${unit}` + (alert ? ' (fuera de lo habitual)' : '')
        : `${tr.label}: desviación final ${num(value, 3)} ${unit} (${ramp.lateralDirection})` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec, value, unit, alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}`,
          atSec, kind: alert ? 'anomaly' : 'rule_trigger',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', trackId: tr.trackId, ruleId: rule.id,
          metricValue: value, metricUnit: unit, zScore: z,
        },
      });
      baseline.push(value);
    }
    return hits;
  }

  if (rule.measure === 'dwell_time') {
    for (const tr of session.trajectories.filter(t => filterOk(t.label))) {
      const {alert, z} = checkAlert(tr.dwellSec);
      const atSec = clampSec(tr.endSec);
      const summary = `${tr.label}: permanencia ${num(tr.dwellSec, 1)} s` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec, value: tr.dwellSec, unit: 's', alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}`,
          atSec, kind: alert ? 'anomaly' : 'rule_trigger',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', trackId: tr.trackId, ruleId: rule.id,
          metricValue: tr.dwellSec, metricUnit: 's', zScore: z,
        },
      });
      baseline.push(tr.dwellSec);
    }
    return hits;
  }

  const matching = session.privacyMode === 'aggregate'
    ? session.summary.objectCount
    : session.trajectories.filter(t => filterOk(t.label)).length;
  const {alert, z} = checkAlert(matching);
  const summary = `Recuento agregado: ${matching}` + (alert ? ' (fuera de lo habitual)' : '');
  hits.push({
    sessionId: session.id, sessionTitle: session.title, atSec: session.durationSec, value: matching, unit: 'uds', alert, zScore: z, summary,
    event: {
      id: `rule-${rule.id}-${session.id}-count`,
      atSec: session.durationSec, kind: alert ? 'anomaly' : 'rule_trigger',
      title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
      severity: alert ? 'anomaly' : 'notable', ruleId: rule.id,
      metricValue: matching, metricUnit: 'uds', zScore: z,
    },
  });
  return hits;
}
