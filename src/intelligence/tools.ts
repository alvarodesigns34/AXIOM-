// Catálogo de 18 herramientas analíticas componibles de AXIOM (14 analíticas + 4 de vídeo).
// - Nunca sustituye en silencio una escena inexistente por otras sesiones: hace explícita la carencia.
// - Valida TODA cita temporal contra [0, session.durationSec] para impedir marcas fuera de la duración real.
// - Incluye `disentangle_causes` (luz vs encuadre vs sensor) y `compare_two_sessions` (comparación sincronizada).
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, SessionRecord, WatchRule} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones, detectChangePoint, robustAnomalyZ, spearman} from '../lab/physics.ts';
import {correlateSourcesWithSessions, pearson, sessionPrimaryMetric} from './sources.ts';
import {compileNaturalRule, evaluateRuleOnSession} from './rules.ts';
import {buildKnowledgeGraph, queryGraphNeighborhood} from './ontology.ts';
import {analyzeFlowDynamics, buildLocalBriefing} from './briefing.ts';

export type ToolName =
  | 'list_sessions'
  | 'inspect_session'
  | 'analyze_trajectories'
  | 'analyze_flow_dynamics'
  | 'compare_periods'
  | 'compare_two_sessions'
  | 'detect_change_point'
  | 'disentangle_causes'
  | 'find_recurring_situations'
  | 'correlate_sources'
  | 'evaluate_rule_retroactive'
  | 'query_knowledge_graph'
  | 'design_discriminating_experiment'
  | 'generate_intelligence_briefing'
  | 'search_timeline'
  | 'inventory_objects'
  | 'search_all_recordings'
  | 'view_frames';

export interface ToolContext {
  sessions: SessionRecord[];
  sources: DataSourceRecord[];
  rules: WatchRule[];
  hypotheses: HypothesisRecord[];
}

export interface ToolOutput {
  tool: ToolName;
  ok: boolean;
  summary: string;
  data: Record<string, unknown>;
  evidence: EvidenceRef[];
  uncertainty?: string;
  missingData?: string;
}

export const TOOL_CATALOG: {name: ToolName; description: string; args: string}[] = [
  {name: 'list_sessions', description: 'Lista sesiones filtrando por escena, modo o anomalías.', args: '{sceneTag?, onlyAnomalies?, limit?}'},
  {name: 'inspect_session', description: 'Devuelve eventos cronológicos, zonas, sensores y trayectorias de una sesión.', args: '{sessionId}'},
  {name: 'analyze_trajectories', description: 'Ejecuta física multimétodo (velocidad OLS vs Theil-Sen, aceleración, deriva lateral final, período de péndulo, paradas y zonas).', args: '{sceneTag?, objectLabel?}'},
  {name: 'analyze_flow_dynamics', description: 'Mide flujo agregado (elementos/min), dirección dominante, ráfagas/congestión y ventana temporal pico en vídeos o escenas de calle.', args: '{sessionId?, sceneTag?}'},
  {name: 'compare_periods', description: 'Divide las sesiones de una escena en dos mitades o antes/después de un corte y compara métricas.', args: '{sceneTag?, metric?, splitIndex?}'},
  {name: 'compare_two_sessions', description: 'Compara dos sesiones concretas lado a lado (velocidad, recuento, duración, luz/cambio, inclinación y eventos).', args: '{sessionA?, sessionB?, sceneTag?}'},
  {name: 'detect_change_point', description: 'Detecta en qué sesión exacta empezó a cambiar o fallar una métrica y qué más cambió a la vez.', args: '{sceneTag?, metric?}'},
  {name: 'disentangle_causes', description: 'Contrasta causas rivales (p. ej. bajada de luz vs cambio de encuadre/sacudida vs inclinación) comparando orden temporal de inicio y correlación.', args: '{sceneTag?, metric?}'},
  {name: 'find_recurring_situations', description: 'Encuentra secuencias de eventos, alertas, paradas o anomalías repetidas (o busca una secuencia concreta).', args: '{sceneTag?, sequence?}'},
  {name: 'correlate_sources', description: 'Cruza tablas CSV y sensores (inclinación) con métricas de sesiones usando Pearson y Spearman.', args: '{sceneTag?}'},
  {name: 'evaluate_rule_retroactive', description: 'Compila una regla en español natural (o usa una existente) y la ejecuta retroactivamente en todas las sesiones.', args: '{naturalText?, ruleId?, sceneTag?}'},
  {name: 'query_knowledge_graph', description: 'Recorre entidades, relaciones, hipótesis y procedencia alrededor de un término o escena.', args: '{query}'},
  {name: 'design_discriminating_experiment', description: 'Propone qué observación o experimento concreto permite distinguir entre dos explicaciones rivales.', args: '{explanationA?, explanationB?, sceneTag?}'},
  {name: 'generate_intelligence_briefing', description: 'Genera un informe estructurado ejecutivo (métricas, hitos, anomalías e hipótesis rivales) para una sesión o escena.', args: '{sessionId?, sceneTag?}'},
  {name: 'search_timeline', description: 'Busca en la cronología segundo a segundo de una grabación: un objeto («taza»), «oscuro», «movimiento», «calma» o «corte».', args: '{session_id, query}'},
  {name: 'inventory_objects', description: 'Inventario de objetos de una grabación: primera y última aparición, presencia y máximo simultáneo.', args: '{session_id}'},
  {name: 'search_all_recordings', description: 'Busca un objeto o palabra en todas las grabaciones (cronologías, eventos y títulos) y devuelve dónde y cuándo aparece.', args: '{query}'},
  {name: 'view_frames', description: 'Te enseña fotogramas reales del vídeo en los instantes pedidos (hasta 4); llegan adjuntos en el paso siguiente.', args: '{session_id, seconds: number[]}'},
];

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

/** Valida que una cita temporal caiga estrictamente dentro de [0, session.durationSec]. */
export function verifyEvidenceRef(ref: EvidenceRef, sessions: SessionRecord[]): EvidenceRef | null {
  const s = sessions.find(x => !x.deleted && x.id === ref.sessionId);
  if (!s) return null;
  if (ref.atSec !== undefined) {
    if (!Number.isFinite(ref.atSec) || ref.atSec < 0 || ref.atSec > s.durationSec + 0.05) {
      return null;
    }
    return {...ref, sessionTitle: s.title, atSec: Number(Math.min(s.durationSec, Math.max(0, ref.atSec)).toFixed(2))};
  }
  return {...ref, sessionTitle: s.title};
}

/**
 * Filtra sesiones por escena SIN inventar ni sustituir por otras escenas si la pedida no existe.
 * Si `sceneTag` no coincide con ninguna sesión, devuelve lista vacía y el listado real de escenas disponibles.
 */
function resolveSessions(ctx: ToolContext, sceneTag?: string): {list: SessionRecord[]; missingScene?: string; availableScenes: string[]} {
  const base = ctx.sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const availableScenes = [...new Set(base.map(s => s.sceneTag))];
  if (!sceneTag) return {list: base, availableScenes};
  const q = norm(sceneTag);
  const filtered = base.filter(s => norm(s.sceneTag).includes(q) || norm(s.title).includes(q));
  if (!filtered.length) return {list: [], missingScene: sceneTag, availableScenes};
  return {list: filtered, availableScenes};
}

function missingSceneOutput(tool: ToolName, sceneTag: string, availableScenes: string[]): ToolOutput {
  const avail = availableScenes.length ? `Escenas disponibles: ${availableScenes.join(', ')}.` : 'Todavía no hay ninguna escena grabada.';
  const msg = `No existe ninguna sesión registrada para la escena «${sceneTag}». ${avail}`;
  return {
    tool,
    ok: false,
    summary: msg,
    data: {missingScene: sceneTag, availableScenes},
    evidence: [],
    missingData: msg,
    uncertainty: `Falta grabar o importar al menos una sesión con etiqueta «${sceneTag}» antes de poder responder sobre esa escena.`,
  };
}

export type MetricKey = 'objectCount' | 'speed' | 'transit_time' | 'anomalyCount' | 'changeScore' | 'lateral_drift' | 'period';

function readSessionMetric(s: SessionRecord, metric: MetricKey): {value: number; unit: string} | null {
  switch (metric) {
    case 'objectCount':
      return {value: s.summary.objectCount, unit: 'elementos'};
    case 'anomalyCount':
      return {value: s.summary.anomalyCount, unit: 'anomalías'};
    case 'changeScore':
      return {value: Number((s.summary.changeScore * 100).toFixed(1)), unit: '% cambio'};
    case 'speed': {
      for (const tr of s.trajectories) {
        const r = tr.ramp ?? analyzeRamp(tr.points);
        if (r.valid) return {value: r.speedOls, unit: r.unit === 'm' ? 'm/s' : 'u/s'};
      }
      return null;
    }
    case 'lateral_drift': {
      for (const tr of s.trajectories) {
        const r = tr.ramp ?? analyzeRamp(tr.points);
        if (r.valid) return {value: r.unit === 'm' ? r.lateralEndMax * 100 : r.lateralEndMax, unit: r.unit === 'm' ? 'cm' : 'u'};
      }
      return null;
    }
    case 'period': {
      for (const tr of s.trajectories) {
        const p = tr.pendulum ?? analyzePendulum(tr.points);
        if (p.valid) return {value: p.periodZeroCross, unit: 's'};
      }
      return null;
    }
    case 'transit_time': {
      const z = analyzeZones(s.trajectories, s.zones);
      if (z.transits.length) return {value: z.transits[0]!.transitSec, unit: 's'};
      return {value: s.durationSec, unit: 's'};
    }
  }
}

/** Ejecuta cualquier herramienta del catálogo sobre los datos locales devolviendo citas verificadas dentro de la duración real. */
export function runTool(
  name: ToolName,
  rawArgs: Record<string, unknown> = {},
  ctx: ToolContext,
): ToolOutput {
  const sceneTag = typeof rawArgs['sceneTag'] === 'string' && rawArgs['sceneTag'].trim() ? rawArgs['sceneTag'].trim() : undefined;
  const finalize = (out: ToolOutput): ToolOutput => ({
    ...out,
    evidence: out.evidence.map(e => verifyEvidenceRef(e, ctx.sessions)).filter((e): e is EvidenceRef => e !== null),
  });

  switch (name) {
    case 'list_sessions': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      let list = resolved.list;
      if (rawArgs['onlyAnomalies'] === true) list = list.filter(s => s.summary.anomalyCount > 0);
      const limit = Math.min(20, Math.max(1, Number(rawArgs['limit'] ?? 12)));
      const slice = list.slice(-limit);
      return finalize({
        tool: name,
        ok: true,
        summary: `${slice.length} sesiones encontradas${sceneTag ? ` en «${sceneTag}»` : ''}.`,
        data: {
          total: list.length,
          sessions: slice.map(s => {
            const pm = sessionPrimaryMetric(s);
            return {
              id: s.id, title: s.title, sceneTag: s.sceneTag, mode: s.mode, privacyMode: s.privacyMode ?? 'personal',
              ...(s.id.startsWith('demo-') ? {ejemplo: 'Dato de ejemplo cargado por el usuario; no es una medición suya.'} : {}),
              durationSec: s.durationSec, objects: s.summary.objectCount,
              anomalies: s.summary.anomalyCount, changeScore: s.summary.changeScore,
              tiltDeg: s.sensor?.tiltDeg ?? null,
              primaryMetric: pm ? `${pm.value.toFixed(2)} ${pm.unit}` : null,
              headline: s.summary.headline,
            };
          }),
        },
        evidence: slice.slice(-3).map(s => ({sessionId: s.id, sessionTitle: s.title, note: s.summary.headline})),
      });
    }

    case 'inspect_session': {
      const sid = String(rawArgs['sessionId'] ?? '').trim();
      const active = ctx.sessions.filter(x => !x.deleted);
      const s = sid
        ? active.find(x => x.id === sid || norm(x.title).includes(norm(sid)))
        : active.sort((a, b) => b.startedAt - a.startedAt)[0];
      if (!s) {
        return {
          tool: name, ok: false,
          summary: `No se encontró ninguna sesión que coincida con «${sid}».`,
          data: {availableIds: active.map(x => x.id)}, evidence: [],
          missingData: `No existe la sesión «${sid}».`,
        };
      }
      const zones = analyzeZones(s.trajectories, s.zones);
      return finalize({
        tool: name,
        ok: true,
        summary: `${s.title} (${s.durationSec.toFixed(1)} s): ${s.events.length} eventos, ${s.summary.objectCount} elementos, ${s.summary.anomalyCount} anomalías.`,
        data: {
          id: s.id, title: s.title, sceneTag: s.sceneTag, durationSec: s.durationSec,
          calibrated: s.calibrated, sensor: s.sensor ?? null, privacyMode: s.privacyMode ?? 'personal',
          aggregate: s.aggregate ?? null,
          events: s.events.slice(0, 14).map(e => ({atSec: e.atSec, kind: e.kind, severity: e.severity, title: e.title, detail: e.detail, zScore: e.zScore})),
          transits: zones.transits.slice(0, 8),
        },
        evidence: s.events.slice(0, 4).map(e => ({
          sessionId: s.id, sessionTitle: s.title, eventId: e.id, atSec: e.atSec, note: `${e.title}: ${e.detail}`,
        })),
      });
    }

    case 'compare_two_sessions': {
      const active = ctx.sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const pool = resolved.list.length >= 2 ? resolved.list : active;
      const findById = (v: unknown) => typeof v === 'string' && v.trim()
        ? active.find(s => s.id === v.trim() || norm(s.title).includes(norm(v)))
        : undefined;
      const a = findById(rawArgs['sessionA']) ?? pool[0];
      const b = findById(rawArgs['sessionB']) ?? pool.at(-1);
      if (!a || !b || a.id === b.id) {
        return {
          tool: name, ok: false,
          summary: 'Se necesitan dos sesiones distintas para comparar lado a lado.',
          data: {}, evidence: [], missingData: 'Falta una segunda sesión para comparar.',
        };
      }
      const mA = sessionPrimaryMetric(a);
      const mB = sessionPrimaryMetric(b);
      const diffs: string[] = [];
      if (a.summary.objectCount !== b.summary.objectCount) {
        diffs.push(`elementos: ${a.summary.objectCount} → ${b.summary.objectCount}`);
      }
      if (mA && mB && mA.unit === mB.unit) {
        const pct = Math.abs(mA.value) > 1e-6 ? ((mB.value - mA.value) / Math.abs(mA.value)) * 100 : 0;
        diffs.push(`${mA.name}: ${mA.value.toFixed(2)} → ${mB.value.toFixed(2)} ${mA.unit} (${pct >= 0 ? '+' : ''}${pct.toFixed(0)} %)`);
      } else if (mA && mB && mA.unit !== mB.unit) {
        diffs.push(`magnitudes distintas (${mA.value.toFixed(2)} ${mA.unit} frente a ${mB.value.toFixed(2)} ${mB.unit})`);
      }
      if (a.summary.anomalyCount !== b.summary.anomalyCount) {
        diffs.push(`anomalías: ${a.summary.anomalyCount} → ${b.summary.anomalyCount}`);
      }
      if (Math.abs(b.durationSec - a.durationSec) >= 0.4) {
        diffs.push(`duración: ${a.durationSec.toFixed(1)} s → ${b.durationSec.toFixed(1)} s`);
      }
      if (Math.abs(b.summary.changeScore - a.summary.changeScore) >= 0.08) {
        diffs.push(`cambio visual: ${Math.round(a.summary.changeScore * 100)} % → ${Math.round(b.summary.changeScore * 100)} %`);
      }
      if (a.sensor?.tiltDeg !== undefined && b.sensor?.tiltDeg !== undefined && Math.abs(b.sensor.tiltDeg - a.sensor.tiltDeg) >= 1) {
        diffs.push(`inclinación: ${a.sensor.tiltDeg}° → ${b.sensor.tiltDeg}°`);
      }
      const camMovedB = b.events.filter(e => e.kind === 'camera_moved').length;
      if (camMovedB > 0) diffs.push(`sacudidas de cámara en segunda sesión: ${camMovedB}`);
      if (a.captureQuality?.grade && b.captureQuality?.grade && a.captureQuality.grade !== b.captureQuality.grade) {
        diffs.push(`calidad de captura: ${a.captureQuality.grade} → ${b.captureQuality.grade}`);
      }

      // Sincronización por evento común (p. ej. entrada en Zona A, cruce de línea, anomalía o cambio visual)
      const sharedKinds: ('zone_enter' | 'line_cross' | 'anomaly' | 'scene_change')[] = ['zone_enter', 'line_cross', 'anomaly', 'scene_change'];
      let syncEvent: {
        kind: string;
        label: string;
        atSecA: number;
        atSecB: number;
        offsetSec: number;
        alignedA: {relSec: number; title: string; severity: string}[];
        alignedB: {relSec: number; title: string; severity: string}[];
      } | null = null;
      for (const k of sharedKinds) {
        const evA = a.events.find(e => e.kind === k);
        const evB = b.events.find(e => e.kind === k);
        if (evA && evB) {
          syncEvent = {
            kind: k,
            label: evA.title,
            atSecA: evA.atSec,
            atSecB: evB.atSec,
            offsetSec: Number((evB.atSec - evA.atSec).toFixed(2)),
            alignedA: a.events.slice(0, 6).map(e => ({relSec: Number((e.atSec - evA.atSec).toFixed(2)), title: e.title, severity: e.severity})),
            alignedB: b.events.slice(0, 6).map(e => ({relSec: Number((e.atSec - evB.atSec).toFixed(2)), title: e.title, severity: e.severity})),
          };
          break;
        }
      }

      return finalize({
        tool: name,
        ok: true,
        summary: `Comparativa ${a.title} vs ${b.title}: ${diffs.length ? diffs.join(' · ') : 'comportamiento muy similar'}.`,
        data: {
          sessionA: {id: a.id, title: a.title, durationSec: a.durationSec, objects: a.summary.objectCount, anomalies: a.summary.anomalyCount, changeScore: a.summary.changeScore, tiltDeg: a.sensor?.tiltDeg ?? null, captureQuality: a.captureQuality ?? null},
          sessionB: {id: b.id, title: b.title, durationSec: b.durationSec, objects: b.summary.objectCount, anomalies: b.summary.anomalyCount, changeScore: b.summary.changeScore, tiltDeg: b.sensor?.tiltDeg ?? null, captureQuality: b.captureQuality ?? null},
          diffs,
          syncEvent,
        },
        evidence: [
          {sessionId: a.id, sessionTitle: a.title, atSec: a.durationSec, note: `Referencia A: ${a.summary.headline}`},
          {sessionId: b.id, sessionTitle: b.title, atSec: b.durationSec, note: `Sesión B: ${b.summary.headline}`},
        ],
      });
    }

    case 'analyze_trajectories': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const labelFilter = typeof rawArgs['objectLabel'] === 'string' && rawArgs['objectLabel'].trim() ? norm(rawArgs['objectLabel']) : '';
      const rampRows: Record<string, unknown>[] = [];
      const pendRows: Record<string, unknown>[] = [];
      const evidence: EvidenceRef[] = [];

      for (const s of list) {
        for (const tr of s.trajectories) {
          if (labelFilter && !norm(tr.label).includes(labelFilter)) continue;
          const r = tr.ramp ?? analyzeRamp(tr.points);
          if (r.valid) {
            rampRows.push({
              sessionId: s.id, title: s.title, label: tr.label, calibrated: s.calibrated,
              speedOls: Number(r.speedOls.toFixed(3)), speedRobust: Number(r.speedRobust.toFixed(3)),
              agreement: r.methodAgreement, accel: Number(r.accel.toFixed(3)),
              lateralEarly: Number(r.lateralEarlyMax.toFixed(4)), lateralEnd: Number(r.lateralEndMax.toFixed(4)),
              direction: r.lateralDirection, driftedBeforeEnd: r.driftedBeforeEnd, unit: r.unit,
            });
            if (r.driftedBeforeEnd || rampRows.length <= 4) {
              const unit = r.unit === 'm' ? 'cm' : 'u';
              const val = (r.lateralEndMax * (r.unit === 'm' ? 100 : 1)).toFixed(r.unit === 'm' ? 1 : 3);
              evidence.push({
                sessionId: s.id, sessionTitle: s.title, atSec: Number(Math.min(s.durationSec, tr.endSec * 0.8).toFixed(2)),
                metric: 'trayectoria',
                note: `${tr.label}: ${r.speedOls.toFixed(2)} ${r.unit}/s (${r.methodAgreement}${s.calibrated ? ', calibrado' : ', imagen'}) · desvío final ${val} ${unit} (${r.lateralDirection}).`,
              });
            }
          }
          const p = tr.pendulum ?? analyzePendulum(tr.points);
          if (p.valid) {
            pendRows.push({
              sessionId: s.id, title: s.title, cycles: p.cycles,
              periodZeroCross: Number(p.periodZeroCross.toFixed(3)),
              periodPeaks: p.periodPeaks ? Number(p.periodPeaks.toFixed(3)) : null,
              agreement: p.methodAgreement, equivalentLengthCm: p.equivalentLengthM ? Number((p.equivalentLengthM * 100).toFixed(1)) : null,
              dampingRatio: Number(p.dampingRatio.toFixed(3)),
            });
            evidence.push({
              sessionId: s.id, sessionTitle: s.title, atSec: Math.min(s.durationSec, tr.endSec), metric: 'péndulo',
              note: `T = ${p.periodZeroCross.toFixed(3)} s (${p.cycles} ciclos, ${p.methodAgreement}).`,
            });
          }
        }
      }
      const drifted = rampRows.filter(r => r['driftedBeforeEnd'] === true).length;
      return finalize({
        tool: name,
        ok: true,
        summary: `${rampRows.length} trayectorias de movimiento (${drifted} con desvío final) y ${pendRows.length} de péndulo analizadas.`,
        data: {ramps: rampRows.slice(0, 10), pendulums: pendRows.slice(0, 6), driftedCount: drifted},
        evidence: evidence.slice(0, 6),
        uncertainty: rampRows.some(r => r['agreement'] === 'difieren')
          ? 'En alguna trayectoria OLS y Theil-Sen difieren: revisa posibles oclusiones o frenazos bruscos.'
          : rampRows.some(r => r['calibrated'] === false)
            ? 'Alguna trayectoria se midió en unidades de imagen (sin calibración métrica real).'
            : undefined,
      });
    }

    case 'compare_periods': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const metric = (['objectCount', 'speed', 'transit_time', 'anomalyCount', 'changeScore', 'lateral_drift', 'period'].includes(String(rawArgs['metric']))
        ? String(rawArgs['metric'])
        : 'objectCount') as MetricKey;
      const series = list.map(s => ({s, m: readSessionMetric(s, metric)})).filter((x): x is {s: SessionRecord; m: {value: number; unit: string}} => x.m !== null);
      if (series.length < 2) {
        return {tool: name, ok: false, summary: 'Se necesitan al menos 2 sesiones con esa métrica para comparar períodos.', data: {}, evidence: [], missingData: 'Faltan sesiones con esa métrica.', uncertainty: 'Faltan sesiones para establecer un contraste temporal.'};
      }
      const split = Number.isInteger(rawArgs['splitIndex'])
        ? Math.max(1, Math.min(series.length - 1, Number(rawArgs['splitIndex'])))
        : Math.floor(series.length / 2);
      const early = series.slice(0, split);
      const late = series.slice(split);
      const meanEarly = early.reduce((a, x) => a + x.m.value, 0) / early.length;
      const meanLate = late.reduce((a, x) => a + x.m.value, 0) / late.length;
      const deltaPct = Math.abs(meanEarly) > 1e-6 ? ((meanLate - meanEarly) / Math.abs(meanEarly)) * 100 : 0;
      const unit = series[0]!.m.unit;
      return finalize({
        tool: name,
        ok: true,
        summary: `${metric}: período inicial ${meanEarly.toFixed(2)} ${unit} (n=${early.length}) frente a período reciente ${meanLate.toFixed(2)} ${unit} (n=${late.length}, ${deltaPct >= 0 ? '+' : ''}${deltaPct.toFixed(1)} %).`,
        data: {metric, unit, earlyCount: early.length, lateCount: late.length, meanEarly, meanLate, deltaPct: Number(deltaPct.toFixed(1))},
        evidence: [
          {sessionId: early[0]!.s.id, sessionTitle: early[0]!.s.title, metric, note: `Inicio período 1: ${early[0]!.m.value.toFixed(2)} ${unit}.`},
          {sessionId: late[0]!.s.id, sessionTitle: late[0]!.s.title, metric, note: `Inicio período 2: ${late[0]!.m.value.toFixed(2)} ${unit}.`},
          {sessionId: late.at(-1)!.s.id, sessionTitle: late.at(-1)!.s.title, metric, note: `Última sesión: ${late.at(-1)!.m.value.toFixed(2)} ${unit}.`},
        ],
        uncertainty: series.length < 6 ? `Solo hay ${series.length} sesiones en la comparativa: el cambio podría reflejar variación puntual.` : undefined,
      });
    }

    case 'detect_change_point': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const requestedMetric = typeof rawArgs['metric'] === 'string' ? rawArgs['metric'] as MetricKey : undefined;
      const metricsToCheck: MetricKey[] = requestedMetric
        ? [requestedMetric]
        : ['objectCount', 'speed', 'transit_time', 'anomalyCount', 'changeScore', 'lateral_drift'];

      let best: {
        metric: MetricKey;
        unit: string;
        cp: ReturnType<typeof detectChangePoint>;
        series: {s: SessionRecord; value: number}[];
      } | null = null;

      for (const mk of metricsToCheck) {
        const ser = list.map(s => {
          const m = readSessionMetric(s, mk);
          return m ? {s, value: m.value, unit: m.unit} : null;
        }).filter((x): x is {s: SessionRecord; value: number; unit: string} => x !== null);
        if (ser.length < 4) continue;
        const cp = detectChangePoint(ser.map(x => x.value));
        if (cp.found && (!best || cp.varianceReduction > best.cp.varianceReduction)) {
          best = {metric: mk, unit: ser[0]!.unit, cp, series: ser.map(({s, value}) => ({s, value}))};
        }
      }

      if (!best) {
        const anomalous = list.filter(s => s.summary.anomalyCount > 0);
        return finalize({
          tool: name,
          ok: true,
          summary: anomalous.length
            ? `No hubo un cambio sostenido de régimen, pero sí ${anomalous.length} sesión(es) con anomalías puntuales (la primera: ${anomalous[0]!.title}).`
            : `No se detectó un punto de cambio significativo en las ${list.length} sesiones analizadas.`,
          data: {found: false, anomalousSessions: anomalous.map(s => ({id: s.id, title: s.title, anomalies: s.summary.anomalyCount}))},
          evidence: anomalous.slice(0, 3).map(s => ({
            sessionId: s.id, sessionTitle: s.title, atSec: s.events.find(e => e.severity === 'anomaly')?.atSec,
            note: s.events.find(e => e.severity === 'anomaly')?.title ?? s.summary.headline,
          })),
          uncertainty: list.length < 4 ? `Se necesitan al menos 4 sesiones cronológicas de la misma escena para confirmar un punto de cambio (actuales: ${list.length}).` : 'El comportamiento parece estable salvo incidencias aisladas.',
        });
      }

      const pivot = best.series[best.cp.index]!.s;
      const beforeList = best.series.slice(0, best.cp.index).map(x => x.s);
      const afterList = best.series.slice(best.cp.index).map(x => x.s);
      const cofactors: string[] = [];
      const avgChangeBefore = beforeList.reduce((a, s) => a + s.summary.changeScore, 0) / beforeList.length;
      const avgChangeAfter = afterList.reduce((a, s) => a + s.summary.changeScore, 0) / afterList.length;
      if (Math.abs(avgChangeAfter - avgChangeBefore) >= 0.12) {
        cofactors.push(`cambio visual medio pasó de ${Math.round(avgChangeBefore * 100)} % a ${Math.round(avgChangeAfter * 100)} %`);
      }
      const camMovedAfter = afterList.filter(s => s.events.some(e => e.kind === 'camera_moved')).length;
      const camMovedBefore = beforeList.filter(s => s.events.some(e => e.kind === 'camera_moved')).length;
      if (camMovedAfter > camMovedBefore) {
        cofactors.push(`se registraron desplazamientos de encuadre/cámara en ${camMovedAfter}/${afterList.length} sesiones posteriores`);
      }
      const tiltsBefore = beforeList.map(s => s.sensor?.tiltDeg).filter((v): v is number => typeof v === 'number');
      const tiltsAfter = afterList.map(s => s.sensor?.tiltDeg).filter((v): v is number => typeof v === 'number');
      if (tiltsBefore.length && tiltsAfter.length) {
        const tb = tiltsBefore.reduce((a, b) => a + b, 0) / tiltsBefore.length;
        const ta = tiltsAfter.reduce((a, b) => a + b, 0) / tiltsAfter.length;
        if (Math.abs(ta - tb) >= 1.5) cofactors.push(`inclinación media pasó de ${tb.toFixed(1)}° a ${ta.toFixed(1)}°`);
      }
      for (const src of ctx.sources.filter(x => !x.deleted)) {
        const rowMap = new Map<string, Record<string, string | number>>();
        for (const row of src.rows) {
          const sid = String(row['session_id'] ?? row['sesion'] ?? row['id'] ?? '').trim();
          if (sid) rowMap.set(sid, row);
        }
        for (const col of src.columns) {
          if (['session_id', 'sesion', 'id'].includes(norm(col))) continue;
          const bVals = beforeList.map(s => Number(rowMap.get(s.id)?.[col])).filter(Number.isFinite);
          const aVals = afterList.map(s => Number(rowMap.get(s.id)?.[col])).filter(Number.isFinite);
          if (bVals.length && aVals.length) {
            const mb = bVals.reduce((a, b) => a + b, 0) / bVals.length;
            const ma = aVals.reduce((a, b) => a + b, 0) / aVals.length;
            if (Math.abs(ma - mb) / Math.max(1e-3, Math.abs(mb)) >= 0.15) {
              cofactors.push(`en ${src.name}, «${col}» pasó de ${mb.toFixed(1)} a ${ma.toFixed(1)}`);
            }
          }
        }
      }

      const pivotEv = pivot.events.find(e => e.severity === 'anomaly') ?? pivot.events[0];
      return finalize({
        tool: name,
        ok: true,
        summary: `Punto de cambio en «${best.metric}» a partir de ${pivot.title}: pasó de ${best.cp.beforeMean.toFixed(2)} a ${best.cp.afterMean.toFixed(2)} ${best.unit} (${best.cp.deltaPct >= 0 ? '+' : ''}${best.cp.deltaPct.toFixed(0)} %, reducción de varianza ${Math.round(best.cp.varianceReduction * 100)} %).`,
        data: {
          found: true, metric: best.metric, unit: best.unit,
          pivotSessionId: pivot.id, pivotSessionTitle: pivot.title, pivotIndex: best.cp.index,
          beforeMean: Number(best.cp.beforeMean.toFixed(3)), afterMean: Number(best.cp.afterMean.toFixed(3)),
          deltaPct: Number(best.cp.deltaPct.toFixed(1)), varianceReduction: Number(best.cp.varianceReduction.toFixed(3)),
          cofactors,
        },
        evidence: [
          {
            sessionId: pivot.id, sessionTitle: pivot.title, eventId: pivotEv?.id, atSec: pivotEv?.atSec ?? 0,
            metric: best.metric,
            note: `Inicio del cambio: ${best.series[best.cp.index]!.value.toFixed(2)} ${best.unit}` + (cofactors[0] ? ` (${cofactors[0]})` : ''),
          },
          ...(beforeList.at(-1) ? [{
            sessionId: beforeList.at(-1)!.id, sessionTitle: beforeList.at(-1)!.title,
            metric: best.metric,
            note: `Última sesión antes del cambio: ${best.series[best.cp.index - 1]!.value.toFixed(2)} ${best.unit}.`,
          }] : []),
        ],
        uncertainty: 'La coincidencia temporal de factores indica asociación, no causalidad demostrada: conviene aislar una sola variable en la próxima prueba.',
      });
    }

    case 'disentangle_causes': {
      // Contrasta causas candidatas (p. ej. bajada de luz en CSV vs cambio de encuadre/cámara vs inclinación)
      // comparando en qué sesión exacta cambió cada factor respecto a la métrica objetivo.
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      if (list.length < 4) {
        return {
          tool: name, ok: false,
          summary: `Se necesitan al menos 4 sesiones para separar causas rivales (actuales: ${list.length}).`,
          data: {}, evidence: [], missingData: `Solo hay ${list.length} sesiones disponibles.`,
          uncertainty: 'Con menos de 4 sesiones no es posible distinguir el orden temporal de dos factores.',
        };
      }
      const targetMetric = (['objectCount', 'speed', 'transit_time', 'anomalyCount', 'lateral_drift'].includes(String(rawArgs['metric']))
        ? String(rawArgs['metric'])
        : 'objectCount') as MetricKey;
      const targetSeries = list.map(s => readSessionMetric(s, targetMetric)?.value ?? s.summary.objectCount);
      const targetCp = detectChangePoint(targetSeries);

      interface CauseEval {
        name: string;
        kind: 'framing' | 'light_or_csv' | 'sensor';
        cpIndex: number;
        cpSessionId?: string;
        cpSessionTitle?: string;
        r: number;
        rho: number;
        matchesOnset: boolean;
        detail: string;
      }
      const candidates: CauseEval[] = [];

      // Factor 1: Encuadre / movimiento de cámara (eventos camera_moved + changeScore)
      const camSeries = list.map(s => s.events.filter(e => e.kind === 'camera_moved').length);
      const firstCamIdx = camSeries.findIndex(v => v > 0);
      const camCp = detectChangePoint(camSeries.some(v => v > 0) ? camSeries : list.map(s => s.summary.changeScore));
      const camOnset = firstCamIdx >= 0 ? firstCamIdx : camCp.index;
      const camP = pearson(camSeries.some(v => v > 0) ? camSeries : list.map(s => s.summary.changeScore), targetSeries);
      const camRho = spearman(camSeries.some(v => v > 0) ? camSeries : list.map(s => s.summary.changeScore), targetSeries);
      candidates.push({
        name: firstCamIdx >= 0 ? 'cambio de encuadre (cámara movida)' : 'variación visual del encuadre',
        kind: 'framing',
        cpIndex: camOnset,
        cpSessionId: camOnset >= 0 ? list[camOnset]!.id : undefined,
        cpSessionTitle: camOnset >= 0 ? list[camOnset]!.title : undefined,
        r: camP?.r ?? 0,
        rho: camRho ?? 0,
        matchesOnset: targetCp.found && camOnset === targetCp.index,
        detail: camOnset >= 0
          ? `inicio en #${camOnset + 1} (${list[camOnset]!.title}), r = ${(camP?.r ?? 0).toFixed(2)}`
          : `sin desplazamiento de encuadre detectado (r = ${(camP?.r ?? 0).toFixed(2)})`,
      });

      // Factor 2: Columnas numéricas de CSV (p. ej. luz_lux, temperatura, ángulo)
      for (const src of ctx.sources.filter(s => !s.deleted)) {
        const byId = new Map<string, Record<string, string | number>>();
        for (const row of src.rows) {
          const sid = String(row['session_id'] ?? row['sesion'] ?? row['id'] ?? '').trim();
          if (sid) byId.set(sid, row);
        }
        for (const col of src.columns) {
          if (['session_id', 'sesion', 'id'].includes(norm(col))) continue;
          const vals = list.map(s => Number(byId.get(s.id)?.[col]));
          if (vals.filter(Number.isFinite).length < 4) continue;
          const cleanVals = vals.map(v => Number.isFinite(v) ? v : 0);
          const cp = detectChangePoint(cleanVals);
          const p = pearson(cleanVals, targetSeries);
          const rho = spearman(cleanVals, targetSeries);
          candidates.push({
            name: `${col} (${src.name})`,
            kind: 'light_or_csv',
            cpIndex: cp.index,
            cpSessionId: cp.found ? list[cp.index]!.id : undefined,
            cpSessionTitle: cp.found ? list[cp.index]!.title : undefined,
            r: p?.r ?? 0,
            rho: rho ?? 0,
            matchesOnset: targetCp.found && cp.found && cp.index === targetCp.index,
            detail: cp.found
              ? `cambio en #${cp.index + 1} (${list[cp.index]!.title}: ${cp.beforeMean.toFixed(1)} → ${cp.afterMean.toFixed(1)}), r = ${(p?.r ?? 0).toFixed(2)}`
              : `sin corte brusco (r = ${(p?.r ?? 0).toFixed(2)})`,
          });
        }
      }

      // Factor 3: Calidad de captura / referencia no fiable (captureQuality)
      const lowQualSeries = list.map(s => s.captureQuality?.grade === 'baja' ? 2 : s.captureQuality?.grade === 'media' ? 1 : 0);
      if (lowQualSeries.some(v => v > 0)) {
        const firstLowIdx = lowQualSeries.findIndex(v => v > 0);
        const qP = pearson(lowQualSeries, targetSeries);
        const qRho = spearman(lowQualSeries, targetSeries);
        candidates.push({
          name: 'caída de calidad de captura',
          kind: 'framing',
          cpIndex: firstLowIdx,
          cpSessionId: firstLowIdx >= 0 ? list[firstLowIdx]!.id : undefined,
          cpSessionTitle: firstLowIdx >= 0 ? list[firstLowIdx]!.title : undefined,
          r: qP?.r ?? 0,
          rho: qRho ?? 0,
          matchesOnset: targetCp.found && firstLowIdx === targetCp.index,
          detail: `degradación desde #${firstLowIdx + 1} (${list[firstLowIdx]!.captureQuality?.note ?? 'calidad reducida'}), r = ${(qP?.r ?? 0).toFixed(2)}`,
        });
      }

      // Factor 4: Inclinación registrada por el sensor del dispositivo
      const tiltVals = list.map(s => s.sensor?.tiltDeg);
      if (tiltVals.filter((v): v is number => typeof v === 'number').length >= 4) {
        const cleanTilts = tiltVals.map(v => typeof v === 'number' ? v : 0);
        const tCp = detectChangePoint(cleanTilts);
        const tP = pearson(cleanTilts, targetSeries);
        const tRho = spearman(cleanTilts, targetSeries);
        candidates.push({
          name: 'inclinación del dispositivo (sensor)',
          kind: 'sensor',
          cpIndex: tCp.index,
          cpSessionId: tCp.found ? list[tCp.index]!.id : undefined,
          cpSessionTitle: tCp.found ? list[tCp.index]!.title : undefined,
          r: tP?.r ?? 0,
          rho: tRho ?? 0,
          matchesOnset: targetCp.found && tCp.found && tCp.index === targetCp.index,
          detail: tCp.found
            ? `cambio en #${tCp.index + 1} (${tCp.beforeMean.toFixed(1)}° → ${tCp.afterMean.toFixed(1)}°), r = ${(tP?.r ?? 0).toFixed(2)}`
            : `sin cambio brusco de inclinación (r = ${(tP?.r ?? 0).toFixed(2)})`,
        });
      }

      // Comprobación de comparabilidad entre sesiones (escenas mezcladas o baja calidad)
      const sceneSet = new Set(list.map(s => s.sceneTag));
      const lowQualityCount = list.filter(s => s.captureQuality?.grade === 'baja' || s.captureQuality?.referenceReliable === false).length;
      const qualityCaveats: string[] = [];
      if (sceneSet.size > 1) qualityCaveats.push(`se mezclan ${sceneSet.size} escenas distintas (${[...sceneSet].join(', ')})`);
      if (lowQualityCount > 0) qualityCaveats.push(`${lowQualityCount}/${list.length} sesión(es) tienen calidad de captura baja o referencia desplazada`);

      // Ordenar por coincidencia exacta de inicio + fuerza de correlación
      candidates.sort((a, b) => Number(b.matchesOnset) - Number(a.matchesOnset) || Math.abs(b.r) - Math.abs(a.r));
      const winner = candidates[0];
      const runnerUp = candidates[1];
      const pivotTitle = targetCp.found ? list[targetCp.index]!.title : 'la serie';
      const tieOnset = Boolean(winner && runnerUp && winner.matchesOnset && runnerUp.matchesOnset);

      const summary = !targetCp.found
        ? `No hubo un cambio brusco de «${targetMetric}» en estas sesiones; el factor más correlacionado es ${winner?.name ?? 'ninguno'}.`
        : tieOnset
          ? `Ambas causas (${winner!.name} y ${runnerUp!.name}) cambiaron a la vez en ${pivotTitle}: los datos actuales no permiten separarlas sin una prueba controlada.`
          : winner?.matchesOnset
            ? `El corte de «${targetMetric}» en ${pivotTitle} coincide temporalmente con «${winner.name}» (${winner.detail})` +
              (runnerUp ? `, mientras que «${runnerUp.name}» (${runnerUp.detail}) no coincide con el inicio del fallo.` : '.')
            : `El corte de «${targetMetric}» ocurrió en ${pivotTitle}, pero ninguno de los factores medidos coincide exactamente con ese inicio.`;

      const evidence: EvidenceRef[] = [];
      if (targetCp.found) {
        const piv = list[targetCp.index]!;
        evidence.push({
          sessionId: piv.id, sessionTitle: piv.title, atSec: piv.events[0]?.atSec ?? 0,
          metric: targetMetric, note: `Inicio del cambio en ${targetMetric}: ${targetCp.beforeMean.toFixed(1)} → ${targetCp.afterMean.toFixed(1)}.`,
        });
      }
      for (const c of candidates.slice(0, 2)) {
        if (c.cpSessionId && c.cpSessionTitle) {
          evidence.push({sessionId: c.cpSessionId, sessionTitle: c.cpSessionTitle, metric: c.name, note: `${c.name}: ${c.detail}`});
        }
      }

      const baseUncertainty = tieOnset
        ? `Confusión temporal: ${winner!.name} y ${runnerUp!.name} cambiaron en la misma sesión. Hace falta variar solo uno de los dos.`
        : 'Un desfase temporal descarta el factor tardío como causa inicial, pero no prueba causalidad directa sin intervención controlada.';

      return finalize({
        tool: name,
        ok: true,
        summary,
        data: {
          targetMetric,
          targetChangePointIndex: targetCp.index,
          targetPivotTitle: targetCp.found ? list[targetCp.index]!.title : null,
          confounded: tieOnset,
          winner: tieOnset ? 'confounded' : (winner?.matchesOnset ? winner.name : null),
          comparableScenesCount: sceneSet.size,
          lowQualitySessions: lowQualityCount,
          candidates,
        },
        evidence,
        uncertainty: qualityCaveats.length ? `${baseUncertainty} Atención: ${qualityCaveats.join('; ')}.` : baseUncertainty,
      });
    }

    case 'find_recurring_situations': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const seqFilter = typeof rawArgs['sequence'] === 'string' && rawArgs['sequence'].trim() ? norm(rawArgs['sequence']) : '';
      const patternCounts = new Map<string, {count: number; sessions: SessionRecord[]; exampleAt: number; detail: string}>();
      const addPat = (key: string, s: SessionRecord, atSec: number, detail: string) => {
        if (seqFilter && !norm(key + ' ' + detail).includes(seqFilter)) return;
        const cur = patternCounts.get(key) ?? {count: 0, sessions: [], exampleAt: atSec, detail};
        cur.count++;
        if (!cur.sessions.some(x => x.id === s.id)) cur.sessions.push(s);
        patternCounts.set(key, cur);
      };

      for (const s of list) {
        const evs = [...s.events].sort((a, b) => a.atSec - b.atSec);
        for (let i = 0; i + 1 < evs.length; i++) {
          const a = evs[i]!, b = evs[i + 1]!;
          if (b.atSec - a.atSec <= 6) {
            const key = `${a.kind} → ${b.kind}`;
            addPat(key, s, b.atSec, `${a.title} seguido de ${b.title} (+${(b.atSec - a.atSec).toFixed(1)} s)`);
          }
        }
        for (const e of evs) {
          if (e.severity !== 'info') addPat(`evento:${e.title}`, s, e.atSec, e.detail);
        }
        for (const tr of s.trajectories) {
          const r = tr.ramp ?? analyzeRamp(tr.points);
          if (r.valid && r.driftedBeforeEnd) {
            addPat(`desvío final hacia la ${r.lateralDirection}`, s, Math.min(s.durationSec, tr.endSec), `${tr.label} se desvió hacia la ${r.lateralDirection} en el tramo final.`);
          }
        }
      }

      const recurring = [...patternCounts.entries()]
        .filter(([, v]) => seqFilter ? v.count >= 1 : (v.sessions.length >= 2 || v.count >= 3))
        .sort((a, b) => b[1].sessions.length - a[1].sessions.length || b[1].count - a[1].count)
        .slice(0, 6);

      return finalize({
        tool: name,
        ok: true,
        summary: recurring.length
          ? `${recurring.length} situación(es) repetida(s) entre sesiones; la más frecuente: «${recurring[0]![0]}» (${recurring[0]![1].sessions.length} sesiones).`
          : `No se encontraron patrones repetidos${seqFilter ? ` para «${seqFilter}»` : ''} en ${list.length} sesiones.`,
        data: {
          recurring: recurring.map(([pattern, v]) => ({
            pattern, occurrences: v.count, sessionCount: v.sessions.length, detail: v.detail,
          })),
        },
        evidence: recurring.slice(0, 4).map(([pattern, v]) => ({
          sessionId: v.sessions[0]!.id, sessionTitle: v.sessions[0]!.title, atSec: v.exampleAt,
          note: `${pattern} (${v.sessions.length} sesiones): ${v.detail}`,
        })),
        uncertainty: list.length < 3 ? 'Con menos de 3 sesiones es difícil separar hábitos reales de coincidencias.' : undefined,
      });
    }

    case 'correlate_sources': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const activeSrc = ctx.sources.filter(s => !s.deleted);
      const findings = correlateSourcesWithSessions(activeSrc, list).map(f => ({...f, spearman: null as number | null}));

      const tilted = list.filter(s => typeof s.sensor?.tiltDeg === 'number' && sessionPrimaryMetric(s) !== null);
      if (tilted.length >= 3) {
        const xs = tilted.map(s => s.sensor!.tiltDeg!);
        const ys = tilted.map(s => sessionPrimaryMetric(s)!.value);
        const p = pearson(xs, ys);
        const rho = spearman(xs, ys);
        if (p && Math.abs(p.r) >= 0.45) {
          const metricName = sessionPrimaryMetric(tilted[0]!)!.name;
          findings.push({
            sourceName: 'sensor-dispositivo', column: 'tiltDeg', metric: metricName,
            n: tilted.length, r: Number(p.r.toFixed(3)), slope: Number(p.slope.toFixed(4)), intercept: Number(p.intercept.toFixed(4)),
            strength: Math.abs(p.r) >= 0.8 ? 'fuerte' : Math.abs(p.r) >= 0.55 ? 'moderada' : 'débil',
            summary: `Sensor inclinación ↔ ${metricName}: Pearson r = ${p.r.toFixed(2)}${rho !== null ? `, Spearman ρ = ${rho.toFixed(2)}` : ''} (n=${tilted.length}).`,
            spearman: rho !== null ? Number(rho.toFixed(3)) : null,
          });
        }
      }

      findings.sort((a, b) => Math.abs(b.r) - Math.abs(a.r));
      return finalize({
        tool: name,
        ok: true,
        summary: findings.length
          ? `${findings.length} relación(es) detectada(s); la mayor: ${findings[0]!.summary}`
          : 'No se hallaron correlaciones suficientes entre fuentes externas/sensores y sesiones.',
        data: {correlations: findings.slice(0, 6)},
        evidence: list.slice(0, 3).map(s => ({
          sessionId: s.id, sessionTitle: s.title,
          note: `${s.title}${s.sensor?.tiltDeg !== undefined ? ` (${s.sensor.tiltDeg}°)` : ''}: ${s.summary.headline}`,
        })),
        uncertainty: findings.length ? 'Correlación con pocas sesiones puede verse influida por valores atípicos o variables no registradas.' : 'Importa un CSV con columna session_id o graba más sesiones con sensor.',
      });
    }

    case 'evaluate_rule_retroactive': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      let rule: WatchRule | null = null;
      if (typeof rawArgs['ruleId'] === 'string') {
        rule = ctx.rules.find(r => !r.deleted && r.id === rawArgs['ruleId']) ?? null;
      }
      if (!rule && typeof rawArgs['naturalText'] === 'string' && rawArgs['naturalText'].trim()) {
        const compiled = compileNaturalRule(rawArgs['naturalText'], list[0]?.zones ?? []);
        rule = {...compiled, id: 'adhoc', createdAt: Date.now(), updatedAt: Date.now()};
      }
      if (!rule) rule = ctx.rules.find(r => !r.deleted && r.enabled) ?? null;
      if (!rule) return {tool: name, ok: false, summary: 'No hay regla especificada ni reglas activas.', data: {}, evidence: [], missingData: 'Crea primero una regla en Mediciones.'};

      const baseline: number[] = [];
      const hits: {sessionId: string; sessionTitle: string; atSec: number; value: number; unit: string; alert: boolean; zScore?: number; summary: string}[] = [];
      for (const s of list) {
        const res = evaluateRuleOnSession(rule, s, baseline);
        for (const h of res) {
          hits.push({
            sessionId: s.id, sessionTitle: s.title, atSec: h.atSec,
            value: Number(h.value.toFixed(3)), unit: h.unit, alert: h.alert,
            zScore: h.zScore !== undefined ? Number(h.zScore.toFixed(2)) : undefined, summary: h.summary,
          });
          if (Number.isFinite(h.value)) baseline.push(h.value);
        }
      }
      const alerts = hits.filter(h => h.alert);
      return finalize({
        tool: name,
        ok: true,
        summary: `Regla «${rule.name}»: ${hits.length} mediciones retroactivas y ${alerts.length} alerta(s).`,
        data: {ruleName: rule.name, totalHits: hits.length, alertCount: alerts.length, hits: hits.slice(0, 10)},
        evidence: (alerts.length ? alerts : hits).slice(0, 4).map(h => ({
          sessionId: h.sessionId, sessionTitle: h.sessionTitle, atSec: h.atSec, metric: rule!.measure, note: h.summary,
        })),
      });
    }

    case 'query_knowledge_graph': {
      const q = String(rawArgs['query'] ?? sceneTag ?? '').trim();
      const graph = buildKnowledgeGraph(ctx.sessions, ctx.sources, ctx.rules, ctx.hypotheses);
      const sub = queryGraphNeighborhood(graph, q);
      const evidence: EvidenceRef[] = [];
      for (const e of sub.edges.slice(0, 5)) {
        const sid = e.provenance.sessionIds[0];
        const s = sid ? ctx.sessions.find(x => x.id === sid) : undefined;
        if (s) evidence.push({sessionId: s.id, sessionTitle: s.title, atSec: e.provenance.atSec, note: e.summary});
      }
      return finalize({
        tool: name,
        ok: true,
        summary: `Grafo (${graph.summary.scenes} escenas, ${graph.summary.objects} objetos, ${graph.summary.edges} relaciones): ${sub.edges.length} conexión(es) relevantes para «${q || 'todo'}».`,
        data: {
          graphSummary: graph.summary,
          nodes: sub.nodes.slice(0, 8),
          edges: sub.edges.slice(0, 10).map(e => ({relation: e.relation, summary: e.summary, derivedBy: e.provenance.derivedBy})),
        },
        evidence,
      });
    }

    case 'design_discriminating_experiment': {
      const resolved = resolveSessions(ctx, sceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const list = resolved.list;
      const expA = typeof rawArgs['explanationA'] === 'string' && rawArgs['explanationA'].trim()
        ? rawArgs['explanationA'].trim()
        : (ctx.hypotheses.find(h => !h.deleted)?.title ?? 'factor físico del montaje (inclinación, rozamiento o iluminación)');
      const expB = typeof rawArgs['explanationB'] === 'string' && rawArgs['explanationB'].trim()
        ? rawArgs['explanationB'].trim()
        : (ctx.hypotheses.filter(h => !h.deleted)[1]?.title ?? 'artefacto de medición (encuadre, perspectiva u oclusión de cámara)');

      const hasDrift = list.some(s => s.trajectories.some(t => (t.ramp ?? analyzeRamp(t.points)).driftedBeforeEnd));
      const hasCountDrop = detectChangePoint(list.map(s => s.summary.objectCount)).found;
      const protocol = hasCountDrop
        ? [
            '1. Fija el teléfono exactamente en el mismo punto y repite 2 sesiones seguidas cambiando SOLO la iluminación o despejando la línea de visión (sin cambiar el flujo real).',
            '2. Compara el recuento automático frente a un recuento manual de 60 s en la misma zona.',
            `Si el recuento se recupera al estabilizar luz/encuadre, apoya «${expB}»; si sigue bajo en idéntica luz, apoya «${expA}».`,
          ]
        : hasDrift
          ? [
              '1. Rota el soporte/rampa 180° (o intercambia el objeto por otro simétrico) manteniendo la cámara en el mismo plano calibrado.',
              '2. Registra 3 bajadas consecutivas y mide el signo del desvío lateral en el último 40 %.',
              `Si el desvío cambia de signo al invertir la rampa, apoya «${expA}»; si mantiene el mismo signo en imagen, apunta a «${expB}».`,
            ]
          : [
              `1. Mantén constantes todas las variables salvo la asociada a «${expA}» en 3 sesiones cortas.`,
              `2. Repite otras 3 sesiones variando únicamente el factor asociado a «${expB}».`,
              '3. Compara la diferencia de medias e IC 95 % con compare_periods para descartar la explicación que no produce desplazamiento.',
            ];

      const last = list.at(-1);
      return finalize({
        tool: name,
        ok: true,
        summary: `Experimento discriminante entre «${expA}» y «${expB}»: ${protocol[0]}`,
        data: {explanationA: expA, explanationB: expB, steps: protocol},
        evidence: last ? [{sessionId: last.id, sessionTitle: last.title, note: `Última referencia para diseñar la prueba: ${last.summary.headline}`}] : [],
        uncertainty: 'Hasta ejecutar la prueba controlada con una sola variable modificada, ambas explicaciones siguen siendo compatibles con los datos históricos.',
      });
    }

    case 'analyze_flow_dynamics': {
      const targetSessionId = typeof rawArgs['sessionId'] === 'string' ? rawArgs['sessionId'] : undefined;
      const targetSceneTag = typeof rawArgs['sceneTag'] === 'string' ? rawArgs['sceneTag'] : sceneTag;
      const resolved = resolveSessions(ctx, targetSceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const target = targetSessionId
        ? ctx.sessions.find(s => !s.deleted && s.id === targetSessionId)
        : resolved.list.at(-1);
      if (!target) {
        return {tool: name, ok: false, summary: 'No hay ninguna sesión disponible para analizar dinámica de flujo.', data: {}, evidence: [], missingData: 'Graba o importa un vídeo primero.'};
      }
      const flow = analyzeFlowDynamics(target);
      const peakTxt = flow.peakWindow ? `pico entre ${flow.peakWindow.startSec} s y ${flow.peakWindow.endSec} s (${flow.peakWindow.count})` : 'sin pico concentrado';
      return finalize({
        tool: name,
        ok: true,
        summary: `Flujo en «${target.title}»: ${flow.totalElements} elementos (${flow.flowRatePerMin}/min), dirección ${flow.dominantDirection}, ráfagas CV=${flow.congestionIndex}, ${peakTxt}.`,
        data: {flow},
        evidence: [{
          sessionId: target.id,
          sessionTitle: target.title,
          atSec: flow.peakWindow ? Number(((flow.peakWindow.startSec + flow.peakWindow.endSec) / 2).toFixed(2)) : target.events[0]?.atSec,
          metric: 'flowRatePerMin',
          note: `${flow.flowRatePerMin}/min · ${flow.dominantDirection} · ${peakTxt}`,
        }],
        uncertainty: target.calibrated ? undefined : 'Velocidades expresadas en unidades relativas (u/s) porque la sesión no tiene referencia métrica calibrada.',
      });
    }

    case 'generate_intelligence_briefing': {
      const targetSessionId = typeof rawArgs['sessionId'] === 'string' ? rawArgs['sessionId'] : undefined;
      const targetSceneTag = typeof rawArgs['sceneTag'] === 'string' ? rawArgs['sceneTag'] : sceneTag;
      const resolved = resolveSessions(ctx, targetSceneTag);
      if (resolved.missingScene) return missingSceneOutput(name, resolved.missingScene, resolved.availableScenes);
      const focusId = targetSessionId ?? resolved.list.at(-1)?.id ?? null;
      const brief = buildLocalBriefing(resolved.list, ctx.sources, ctx.rules, ctx.hypotheses, focusId);
      return finalize({
        tool: name,
        ok: true,
        summary: brief.executiveSummary,
        data: {briefing: brief},
        evidence: brief.evidence,
        uncertainty: brief.uncertainty,
      });
    }
    case 'search_timeline':
    case 'inventory_objects':
    case 'view_frames': {
      const id = String(rawArgs['session_id'] ?? rawArgs['sessionId'] ?? '');
      const session = ctx.sessions.find(x => x.id === id && !x.deleted)
        ?? (!id ? ctx.sessions.filter(x => !x.deleted && x.videoScan).sort((a, b) => b.startedAt - a.startedAt)[0] : undefined);
      if (!session) {
        return {tool: name, ok: false, summary: `No existe la sesión «${id}».`, data: {sesiones: ctx.sessions.filter(x => !x.deleted).slice(-8).map(x => ({id: x.id, titulo: x.title}))}, evidence: [], missingData: 'session_id'};
      }
      if (name === 'view_frames') {
        const secs = (Array.isArray(rawArgs['seconds']) ? rawArgs['seconds'] : [rawArgs['seconds']])
          .map(Number).filter(n => Number.isFinite(n) && n >= 0 && n <= session.durationSec + 0.05).slice(0, 4);
        if (session.privacyMode === 'aggregate') return {tool: name, ok: false, summary: 'Calle agregada: esta sesión no guarda vídeo ni fotogramas.', data: {}, evidence: []};
        return finalize({tool: name, ok: secs.length > 0, summary: secs.length ? `Fotogramas solicitados en ${secs.map(x => x.toFixed(1)).join(', ')} s de «${session.title}».` : 'Ningún instante válido dentro de la duración de la grabación.',
          data: {session_id: session.id, seconds: secs}, evidence: secs.map(t => ({sessionId: session.id, sessionTitle: session.title, atSec: t, note: 'Fotograma revisado por Mistral'}))});
      }
      const scan = session.videoScan;
      if (!scan) return {tool: name, ok: false, summary: `«${session.title}» no tiene cronología de vídeo (sin vídeo local o aún sin analizar).`, data: {session_id: session.id}, evidence: [], missingData: 'videoScan'};
      if (name === 'inventory_objects') {
        return finalize({tool: name, ok: true,
          summary: scan.inventory.length
            ? `En «${session.title}» aparecen: ${scan.inventory.slice(0, 8).map(i => `${i.label} (${i.firstSec.toFixed(1)}–${i.lastSec.toFixed(1)} s)`).join(', ')}.`
            : `El detector no encontró objetos en «${session.title}» (solo luz y movimiento).`,
          data: {session_id: session.id, inventario: scan.inventory.slice(0, 25), tramos: scan.segments.slice(0, 30), detector: scan.detector},
          evidence: scan.inventory.slice(0, 4).map(i => ({sessionId: session.id, sessionTitle: session.title, atSec: i.firstSec, note: `Primera aparición de ${i.label}`}))});
      }
      const q = norm(String(rawArgs['query'] ?? ''));
      const hits = scan.samples.filter(smp => {
        if (!q) return smp.cut || smp.motion > 0;
        if (q.includes('oscur')) return smp.luma < 0.12;
        if (q.includes('corte') || q.includes('plano')) return Boolean(smp.cut);
        if (q.includes('movim') || q.includes('activ')) return smp.motion >= 0.02;
        if (q.includes('calma') || q.includes('quiet')) return smp.motion < 0.006;
        return [...smp.objects.map(([l]) => l), ...(smp.scene ?? [])].some(l => norm(l).includes(q) || q.includes(norm(l)));
      });
      return finalize({tool: name, ok: true,
        summary: hits.length ? `«${q}» aparece en ${hits.length} de ${scan.samples.length} instantes de «${session.title}», entre ${hits[0]!.t.toFixed(1)} y ${hits.at(-1)!.t.toFixed(1)} s.` : `«${q}» no aparece en la cronología de «${session.title}».`,
        data: {session_id: session.id, coincidencias: hits.slice(0, 40).map(h => ({t: h.t, luz: h.luma, mov: h.motion, obj: h.objects, ...(h.scene?.length ? {escena: h.scene} : {})})), total: hits.length, muestras: scan.samples.length},
        evidence: hits.slice(0, 4).map(h => ({sessionId: session.id, sessionTitle: session.title, atSec: h.t, note: `Coincidencia de «${q}»`}))});
    }
    case 'search_all_recordings': {
      const q = norm(String(rawArgs['query'] ?? ''));
      if (!q) return {tool: name, ok: false, summary: 'Falta el texto a buscar.', data: {}, evidence: [], missingData: 'query'};
      const found: {session_id: string; titulo: string; instantes: number[]; fuente: string}[] = [];
      for (const ses of ctx.sessions.filter(x => !x.deleted)) {
        const times = new Set<number>();
        let fuente = '';
        for (const smp of ses.videoScan?.samples ?? []) if ([...smp.objects.map(([l]) => l), ...(smp.scene ?? [])].some(l => norm(l).includes(q) || q.includes(norm(l)))) { times.add(smp.t); fuente = 'cronología'; }
        for (const ev of ses.events) if (norm(`${ev.title} ${ev.detail}`).includes(q)) { times.add(ev.atSec); fuente = fuente ? fuente + ' y eventos' : 'eventos'; }
        if (!times.size && norm(`${ses.title} ${ses.sceneTag}`).includes(q)) fuente = 'título';
        if (times.size || fuente) found.push({session_id: ses.id, titulo: ses.title, instantes: [...times].sort((a, b) => a - b).slice(0, 12), fuente});
      }
      return finalize({tool: name, ok: true,
        summary: found.length ? `«${q}» aparece en ${found.length} grabación(es): ${found.slice(0, 5).map(f => f.titulo).join('; ')}.` : `«${q}» no aparece en ninguna grabación analizada.`,
        data: {coincidencias: found.slice(0, 20)},
        evidence: found.slice(0, 5).filter(f => f.instantes.length).map(f => ({sessionId: f.session_id, sessionTitle: f.titulo, atSec: f.instantes[0], note: `«${q}» en ${f.fuente}`}))});
    }
  }
}

/** Construye un índice ultra-compacto del estado actual para que Mistral elija qué herramientas llamar. */
export function buildAgentOverview(ctx: ToolContext): Record<string, unknown> {
  const active = ctx.sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const scenes = new Map<string, {count: number; anomalies: number; lastTitle: string}>();
  for (const s of active) {
    const cur = scenes.get(s.sceneTag) ?? {count: 0, anomalies: 0, lastTitle: s.title};
    cur.count++;
    cur.anomalies += s.summary.anomalyCount;
    cur.lastTitle = s.title;
    scenes.set(s.sceneTag, cur);
  }
  const demo = active.filter(s => s.id.startsWith('demo-')).length;
  return {
    total_sesiones: active.length,
    ...(demo ? {sesiones_de_ejemplo: `${demo} de ${active.length} son datos de ejemplo cargados por el usuario (id «demo-…»), no mediciones suyas: dilo si los citas.`} : {}),
    escenas: [...scenes.entries()].map(([tag, v]) => ({escena: tag, sesiones: v.count, anomalias: v.anomalies, ultima: v.lastTitle})),
    fuentes_csv: ctx.sources.filter(s => !s.deleted).map(s => ({nombre: s.name, filas: s.rows.length, columnas: s.columns})),
    reglas: ctx.rules.filter(r => !r.deleted).map(r => ({id: r.id, nombre: r.name, activa: r.enabled})),
    hipotesis: ctx.hypotheses.filter(h => !h.deleted).slice(0, 6).map(h => ({titulo: h.title, estado: h.status})),
    herramientas: TOOL_CATALOG,
  };
}

export function sessionZScore(session: SessionRecord, peers: SessionRecord[], metric: MetricKey): number {
  const target = readSessionMetric(session, metric);
  if (!target) return 0;
  const baseline = peers.map(p => readSessionMetric(p, metric)?.value).filter((v): v is number => typeof v === 'number');
  return robustAnomalyZ(target.value, baseline);
}
