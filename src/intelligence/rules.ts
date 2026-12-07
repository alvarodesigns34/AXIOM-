// Compilador y evaluador de mediciones sin código en español natural.
// Permite frases como «cada vez que una pieza cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual»
// y ejecutarlas tanto en directo como retroactivamente sobre sesiones pasadas.
import type {SessionEvent, SessionRecord, WatchRule, ZoneDef} from './types.ts';
import {analyzeRamp, analyzeZones, robustAnomalyZ} from '../lab/physics.ts';

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

/** Compila una frase en español natural en una regla declarativa editable y segura (sin eval). */
export function compileNaturalRule(text: string, zones: ZoneDef[] = []): Omit<WatchRule, 'id' | 'createdAt' | 'updatedAt'> {
  const raw = text.trim();
  const q = norm(raw);
  const zoneNames = zones.map(z => z.name);

  // Detectar zonas mencionadas en la frase (p. ej. "zona A", "inicio", "final", o zonas existentes).
  const foundZones: string[] = [];
  for (const zn of zoneNames) {
    if (q.includes(norm(zn))) foundZones.push(zn);
  }
  const explicitZoneMatches = [...raw.matchAll(/(?:zona|area|regi[oó]n)\s+([A-Za-z0-9ÁÉÍÓÚáéíóúñÑ_-]+)/gi)].map(m => 'Zona ' + m[1]!.toUpperCase());
  for (const ez of explicitZoneMatches) {
    if (!foundZones.some(z => norm(z) === norm(ez))) foundZones.push(ez);
  }
  const mentionsEnd = /\b(final|meta|salida|extremo|destino)\b/.test(q);
  const sourceZone = foundZones[0] ?? (zones[0]?.name ?? 'Zona A');
  const targetZone = foundZones[1] ?? (mentionsEnd ? (zones.find(z => /final|meta|b/i.test(z.name))?.name ?? 'Final') : zones[1]?.name);

  // Detectar filtro de objeto opcional (p. ej. "coche", "pieza", "taza", "pelota").
  const objMatch = q.match(/(?:cuando|cada vez que)\s+(?:un|una|el|la)?\s*([a-z]+)\s+(?:cruce|entre|pase|llegue|se mueva|pare|aparezca)/);
  const generic = new Set(['algo', 'objeto', 'pieza', 'elemento', 'cualquiera', 'todo']);
  const objectFilter = objMatch?.[1] && !generic.has(objMatch[1]) ? objMatch[1] : undefined;

  // Medida solicitada
  let measure: WatchRule['measure'] = 'count';
  let trigger: WatchRule['trigger'] = 'zone_enter';
  if (/cuanto tarda|tiempo.*llegar|tarde en llegar|transito|de .* a /.test(q)) {
    measure = 'transit_time';
    trigger = 'zone_enter';
  } else if (/permane|parada|quieto|detien|estacion/.test(q)) {
    measure = 'dwell_time';
    trigger = 'dwell_gt';
  } else if (/desvi|curva|lateral|salga del carril/.test(q)) {
    measure = 'lateral_drift';
    trigger = 'zone_enter';
  } else if (/velocidad|rapido|lento|m\/s|km\/h/.test(q)) {
    measure = 'speed';
    trigger = 'speed_gt';
  } else if (/cruce|pase por|atraviese/.test(q)) {
    measure = 'count';
    trigger = 'line_cross';
  } else if (/cambi|anomalia|movimiento/.test(q)) {
    measure = 'count';
    trigger = 'scene_change';
  }

  // Condición de aviso: numérica explícita o automática («se sale de lo habitual»).
  let condition: WatchRule['condition'] = 'anomaly_zscore';
  let threshold = 2.0;
  const numGt = q.match(/(?:mas de|mayor que|supere|superior a|por encima de|>)\s*(\d+(?:[.,]\d+)?)/);
  const numLt = q.match(/(?:menos de|menor que|inferior a|por debajo de|<)\s*(\d+(?:[.,]\d+)?)/);
  if (numGt?.[1]) {
    condition = 'gt';
    threshold = Number(numGt[1].replace(',', '.'));
  } else if (numLt?.[1]) {
    condition = 'lt';
    threshold = Number(numLt[1].replace(',', '.'));
  } else if (/habitual|normal|anomalia|raro|fuera de lo comun|inesperad/.test(q)) {
    condition = 'anomaly_zscore';
    threshold = 2.0;
  }

  const shortName = raw.length > 48 ? raw.slice(0, 45).trimEnd() + '…' : raw || 'Medición personalizada';
  return {
    name: shortName,
    naturalText: raw,
    enabled: true,
    trigger,
    sourceZone,
    targetZone: measure === 'transit_time' ? (targetZone ?? 'Final') : targetZone,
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

/** Evalúa una regla declarativa sobre una sesión (en vivo o retroactivamente) y devuelve las mediciones y alertas. */
export function evaluateRuleOnSession(rule: WatchRule, session: SessionRecord, priorBaseline: number[] = rule.baselineValues): RuleEvalHit[] {
  const hits: RuleEvalHit[] = [];
  const baseline = [...priorBaseline];
  const filterOk = (label: string) => !rule.objectFilter || norm(label).includes(norm(rule.objectFilter));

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
      const summary = `${tr.label}: tránsito ${tr.fromZone} → ${tr.toZone} en ${tr.transitSec.toFixed(2)} s` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec: tr.endSec, value: tr.transitSec, unit, alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}-${Math.round(tr.endSec * 10)}`,
          atSec: tr.endSec, kind: alert ? 'anomaly' : 'rule_trigger',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', trackId: tr.trackId, ruleId: rule.id,
          metricValue: tr.transitSec, metricUnit: unit, zScore: z,
        },
      });
      baseline.push(tr.transitSec);
    }
    return hits;
  }

  if (rule.measure === 'speed' || rule.measure === 'lateral_drift') {
    for (const tr of session.trajectories.filter(t => filterOk(t.label))) {
      const ramp = tr.ramp ?? analyzeRamp(tr.points);
      if (!ramp.valid) continue;
      const value = rule.measure === 'speed' ? ramp.speedOls : ramp.lateralEndMax;
      const unit = rule.measure === 'speed' ? (ramp.unit === 'm' ? 'm/s' : 'u/s') : ramp.unit;
      const {alert, z} = checkAlert(value);
      const summary = rule.measure === 'speed'
        ? `${tr.label}: velocidad ${value.toFixed(2)} ${unit}` + (alert ? ' (fuera de lo habitual)' : '')
        : `${tr.label}: desviación final ${value.toFixed(3)} ${unit} (${ramp.lateralDirection})` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec: tr.endSec, value, unit, alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}`,
          atSec: tr.endSec, kind: alert ? 'anomaly' : 'rule_trigger',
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
      const summary = `${tr.label}: permanencia ${tr.dwellSec.toFixed(1)} s` + (alert ? ' (fuera de lo habitual)' : '');
      hits.push({
        sessionId: session.id, sessionTitle: session.title, atSec: tr.endSec, value: tr.dwellSec, unit: 's', alert, zScore: z, summary,
        event: {
          id: `rule-${rule.id}-${session.id}-${tr.trackId}`,
          atSec: tr.endSec, kind: alert ? 'anomaly' : 'rule_trigger',
          title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
          severity: alert ? 'anomaly' : 'notable', trackId: tr.trackId, ruleId: rule.id,
          metricValue: tr.dwellSec, metricUnit: 's', zScore: z,
        },
      });
      baseline.push(tr.dwellSec);
    }
    return hits;
  }

  // Recuento agregado por sesión
  const matching = session.trajectories.filter(t => filterOk(t.label)).length;
  const {alert, z} = checkAlert(matching);
  const summary = `Recuento agregado: ${matching}` + (alert ? ' (fuera de lo habitual)' : '');
  hits.push({
    sessionId: session.id, sessionTitle: session.title, atSec: session.durationSec, value: matching, unit: 'uds', alert, zScore: z, summary,
    event: {
      id: `rule-${rule.id}-${session.id}-count`,
      atSec: session.durationSec, kind: alert ? 'anomaly' : 'rule_trigger',
      title: alert ? `Alerta: ${rule.name}` : rule.name, detail: summary,
      severity: alert ? 'anomaly' : 'notable', ruleId: rule.id, metricValue: matching, metricUnit: 'uds', zScore: z,
    },
  });
  return hits;
}
