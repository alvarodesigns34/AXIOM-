// Ciclo recurrente de aprendizaje autónomo sin molestar al usuario:
// 1) Recoge casos difíciles repetidos en segundo plano (margen bajo, etiquetas oscilantes, desacuerdos).
// 2) Agrupa patrones repetidos y propone mejoras auditables con métricas antes/después y vuelta atrás.
// 3) Al adoptar una mejora o un nuevo concepto/regla, re-escanea sesiones antiguas para descubrir nuevos hallazgos.
import type {HardCaseRecord, LearningCycleRecord, SessionRecord, WatchRule} from './types.ts';
import {evaluateRuleOnSession} from './rules.ts';
import {analyzeRamp} from '../lab/physics.ts';

export interface HardCaseCluster {
  key: string;
  label: string;
  count: number;
  meanMargin: number;
  meanScore: number;
  sampleIds: string[];
  kind: HardCaseRecord['kind'];
}

/** Agrupa casos difíciles recurrentes para priorizar qué merece diagnosticar o mejorar. */
export function clusterHardCases(cases: HardCaseRecord[]): HardCaseCluster[] {
  const groups = new Map<string, HardCaseRecord[]>();
  for (const c of cases) {
    const label = c.priorBest ?? c.detectorLabel ?? 'desconocido';
    const key = `${c.kind}:${label}`;
    const list = groups.get(key) ?? [];
    list.push(c);
    groups.set(key, list);
  }
  const out: HardCaseCluster[] = [];
  for (const [key, list] of groups) {
    if (list.length < 2) continue;
    out.push({
      key,
      label: list[0]!.priorBest ?? list[0]!.detectorLabel ?? 'desconocido',
      kind: list[0]!.kind,
      count: list.length,
      meanMargin: list.reduce((s, x) => s + x.priorMargin, 0) / list.length,
      meanScore: list.reduce((s, x) => s + x.priorScore, 0) / list.length,
      sampleIds: list.slice(-5).map(x => x.id),
    });
  }
  return out.sort((a, b) => b.count - a.count);
}

/**
 * Re-escanea sesiones antiguas tras adoptar una mejora (nueva regla, nueva línea base o nueva capacidad analítica)
 * para detectar hallazgos que antes pasaban desapercibidos.
 */
export function rescanOldSessions(
  sessions: SessionRecord[],
  rules: WatchRule[],
): {sessionId: string; sessionTitle: string; atSec: number; note: string}[] {
  const findings: {sessionId: string; sessionTitle: string; atSec: number; note: string}[] = [];
  const ordered = [...sessions].filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);

  // 1. Re-evaluar reglas habilitadas acumulando línea base progresiva sobre sesiones pasadas.
  for (const rule of rules.filter(r => !r.deleted && r.enabled)) {
    const baseline: number[] = [];
    for (const s of ordered) {
      const hits = evaluateRuleOnSession(rule, s, baseline);
      for (const h of hits) {
        if (h.alert) {
          findings.push({sessionId: s.id, sessionTitle: s.title, atSec: h.atSec, note: `Regla «${rule.name}»: ${h.summary}`});
        }
        baseline.push(h.value);
      }
    }
  }

  // 2. Detectar desviaciones laterales en el tramo final que no estaban marcadas como evento cuando se grabó la sesión.
  for (const s of ordered) {
    const alreadyNoted = s.events.some(e => /desvi/i.test(e.title + ' ' + e.detail));
    if (alreadyNoted) continue;
    for (const tr of s.trajectories) {
      const r = analyzeRamp(tr.points);
      if (r.valid && r.driftedBeforeEnd) {
        const unit = r.unit === 'm' ? 'cm' : 'u';
        const val = (r.lateralEndMax * (r.unit === 'm' ? 100 : 1)).toFixed(r.unit === 'm' ? 1 : 3);
        findings.push({
          sessionId: s.id, sessionTitle: s.title, atSec: tr.endSec,
          note: `Nuevo hallazgo retroactivo: ${tr.label} se desvió ${val} ${unit} hacia la ${r.lateralDirection} al final del trayecto.`,
        });
      }
    }
  }
  return findings;
}

/** Construye una propuesta de ciclo de mejora auditada lista para adoptar (con vuelta atrás). */
export function proposeLearningCycle(
  hardCases: HardCaseRecord[],
  sessions: SessionRecord[],
  rules: WatchRule[],
): Omit<LearningCycleRecord, 'id' | 'createdAt' | 'updatedAt'> | null {
  const clusters = clusterHardCases(hardCases);
  const retro = rescanOldSessions(sessions, rules);
  if (clusters.length > 0) {
    const top = clusters[0]!;
    return {
      kind: 'hard_case_cluster',
      status: 'proposed',
      title: `Reforzar casos ambiguos repetidos de «${top.label}»`,
      explanation: `AXIOM detectó ${top.count} observaciones repetidas con margen bajo (${top.meanMargin.toFixed(2)}) en «${top.label}». Se propone ajustar la línea base local y registrar esta familia para diagnóstico controlado.`,
      source: 'local',
      casesCount: top.count,
      beforeMetric: `margen medio ${top.meanMargin.toFixed(2)} (${top.count} casos dudosos)`,
      afterMetric: `re-escaneo retroactivo: ${retro.length} hallazgo(s) adicional(es) en sesiones previas`,
      retroactiveFindings: retro.slice(0, 6),
      rollbackSnapshot: {clusterKey: top.key, previousCases: top.count},
    };
  }
  if (retro.length > 0) {
    return {
      kind: 'pattern_discovery',
      status: 'proposed',
      title: `Re-análisis retroactivo de ${sessions.length} sesiones`,
      explanation: `Al aplicar el motor multimétodo y las reglas actuales sobre sesiones antiguas aparecieron ${retro.length} hallazgo(s) nuevos sin volver a grabar nada.`,
      source: 'local',
      casesCount: retro.length,
      beforeMetric: '0 hallazgos retroactivos',
      afterMetric: `${retro.length} hallazgo(s) descubiertos con evidencia`,
      retroactiveFindings: retro.slice(0, 6),
      rollbackSnapshot: {previousRetroCount: 0},
    };
  }
  return null;
}
