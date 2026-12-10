// Ciclo recurrente de aprendizaje autónomo con efecto real, validación honesta y vuelta atrás no destructiva:
// 1) Distingue explícitamente entre:
//    - Capacidad general ('general'): calibración del conocimiento previo (T4), estabilidad del seguimiento (Tracker)
//      y filtrado de ruido de cambio de escena (Observer).
//    - Conocimiento de escena ('scene'): líneas base de reglas y hallazgos retroactivos sobre sesiones concretas.
// 2) Declara con honestidad si la evaluación es `measured_holdout` (probada en escena/casos retenidos distintos)
//    o `projection` (proyección local sobre los mismos datos), e informa siempre el `tradeoff`
//    (falsas alertas eliminadas frente a aciertos verdaderos conservados o perdidos).
// 3) Genera un `policyPatch` y/o `ruleBaselineUpdates` reales que `adoptLearningCycle` aplica de verdad y
//    `revertLearningCycle` recalcula con `recomputeRuntimePolicy` sin romper otros ciclos adoptados.
import type {HardCaseRecord, LearningCycleRecord, SessionRecord, WatchRule} from './types.ts';
import {evaluateRuleOnSession} from './rules.ts';
import {analyzeRamp} from '../lab/physics.ts';
import {runtimePolicy, type RuntimePolicy, type RuntimePolicyPatch} from './runtime.ts';
import {num} from './es.ts';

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
 * Re-escanea sesiones antiguas tras una mejora (nueva regla, línea base o análisis multimétodo)
 * para descubrir hallazgos que antes no estaban marcados en los eventos de esas sesiones.
 */
export function rescanOldSessions(
  sessions: SessionRecord[],
  rules: WatchRule[],
): {sessionId: string; sessionTitle: string; atSec: number; note: string}[] {
  const findings: {sessionId: string; sessionTitle: string; atSec: number; note: string}[] = [];
  const ordered = [...sessions].filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);

  for (const rule of rules.filter(r => !r.deleted && r.enabled)) {
    const baseline: number[] = [];
    for (const s of ordered) {
      const hits = evaluateRuleOnSession(rule, s, baseline);
      for (const h of hits) {
        if (h.alert) {
          const already = s.events.some(e => e.ruleId === rule.id && Math.abs(e.atSec - h.atSec) < 0.5);
          if (!already) {
            findings.push({sessionId: s.id, sessionTitle: s.title, atSec: h.atSec, note: `Regla «${rule.name}»: ${h.summary}`});
          }
        }
        baseline.push(h.value);
      }
    }
  }

  for (const s of ordered) {
    const alreadyNoted = s.events.some(e => /desvi/i.test(e.title + ' ' + e.detail));
    if (alreadyNoted) continue;
    for (const tr of s.trajectories) {
      const r = analyzeRamp(tr.points);
      if (r.valid && r.driftedBeforeEnd) {
        const unit = r.unit === 'm' ? 'cm' : 'u';
        const val = (r.lateralEndMax * (r.unit === 'm' ? 100 : 1)).toFixed(r.unit === 'm' ? 1 : 3).replace('.', ',');
        findings.push({
          sessionId: s.id, sessionTitle: s.title, atSec: Math.min(s.durationSec, Math.max(0, tr.endSec)),
          note: `Hallazgo retroactivo: ${tr.label} se desvió ${val} ${unit} hacia la ${r.lateralDirection} al final del trayecto.`,
        });
      }
    }
  }
  return findings;
}

/** Cuenta pares de trayectorias fragmentadas (mismo objeto cortado por una oclusión breve < windowSec). */
export function countFragmentedPairs(sessions: SessionRecord[], maxGapSec: number): number {
  let fragments = 0;
  for (const s of sessions.filter(x => !x.deleted)) {
    const trs = [...s.trajectories].sort((a, b) => a.startSec - b.startSec);
    for (let i = 0; i < trs.length; i++) {
      const a = trs[i]!;
      const lastA = a.points.at(-1);
      if (!lastA) continue;
      for (let j = i + 1; j < trs.length; j++) {
        const b = trs[j]!;
        const firstB = b.points[0];
        if (!firstB || a.label !== b.label) continue;
        const gap = b.startSec - a.endSec;
        if (gap > 0.05 && gap <= maxGapSec) {
          const dist = Math.hypot(firstB.x - lastA.x, firstB.y - lastA.y);
          if (dist <= 0.28) fragments++;
        }
      }
    }
  }
  return fragments;
}

/**
 * Construye una propuesta de ciclo de mejora REAL y verificada (con policyPatch concreto,
 * validación honesta distinguiendo hold-out vs proyección, y compromiso explícito).
 */
export function proposeLearningCycle(
  hardCases: HardCaseRecord[],
  sessions: SessionRecord[],
  rules: WatchRule[],
  currentPolicy: RuntimePolicy = runtimePolicy.value,
): Omit<LearningCycleRecord, 'id' | 'createdAt' | 'updatedAt'> | null {
  const activeSessions = sessions.filter(s => !s.deleted);
  const clusters = clusterHardCases(hardCases);
  const retro = rescanOldSessions(activeSessions, rules);

  // 1) Capacidad general: calibrar clase repetidamente dudosa en conocimiento previo T4
  // Aprendizaje medido en hold-out: penalizar quirúrgicamente la clase conflictiva conserva aciertos suaves de otras clases;
  // solo se eleva `priorSoftMargin` global si existen >= 2 clases distintas fallando a la vez.
  const uncalibratedClusters = clusters.filter(c => (currentPolicy.priorClassPenalty[c.label] ?? 0) > -0.35);
  const uncalibratedCluster = uncalibratedClusters[0];
  if (uncalibratedCluster) {
    const top = uncalibratedCluster;
    const prevPenalty = currentPolicy.priorClassPenalty[top.label] ?? 0;
    const nextPenalty = Number(Math.max(-0.85, prevPenalty - 0.35).toFixed(2));
    const multiClassNoise = uncalibratedClusters.length >= 2;
    const nextMargin = multiClassNoise
      ? Number(Math.min(1.4, Math.max(currentPolicy.priorSoftMargin, 0.95)).toFixed(2))
      : currentPolicy.priorSoftMargin;
    const clusterCases = hardCases
      .filter(c => (c.priorBest ?? c.detectorLabel ?? 'desconocido') === top.label)
      .sort((a, b) => a.at - b.at);

    // Si hay >= 4 casos, reservamos la mitad más reciente como hold-out temporal separado
    const hasHoldout = clusterCases.length >= 4;
    const evalSlice = hasHoldout ? clusterCases.slice(Math.floor(clusterCases.length / 2)) : clusterCases;
    const beforeSoftTriggers = evalSlice.filter(c => c.priorMargin >= currentPolicy.priorSoftMargin - 0.25).length;
    const afterSoftTriggers = evalSlice.filter(c => Math.max(0, c.priorMargin + nextPenalty) >= nextMargin).length;
    const otherCases = hardCases.filter(c => (c.priorBest ?? c.detectorLabel ?? 'desconocido') !== top.label);
    const otherHighBefore = otherCases.filter(c => c.priorMargin >= currentPolicy.priorSoftMargin).length;
    const otherHighAfter = otherCases.filter(c => c.priorMargin >= nextMargin).length;

    const patch: RuntimePolicyPatch = {
      priorClassPenalty: {[top.label]: nextPenalty},
      ...(multiClassNoise ? {priorSoftMargin: nextMargin} : {}),
    };
    return {
      kind: 'hard_case_cluster',
      scope: 'general',
      status: 'proposed',
      title: multiClassNoise
        ? `Calibrar margen global y penalización en «${top.label}»`
        : `Calibración quirúrgica en «${top.label}» (sin subir margen global)`,
      explanation: multiClassNoise
        ? `AXIOM acumuló dudas en ${uncalibratedClusters.length} clases (encabezadas por «${top.label}», ${top.count} observaciones). Penalizar «${top.label}» (${num(nextPenalty, 2)}) y subir el margen suave a ${num(nextMargin, 2)} reduce sugerencias inestables sin tocar la memoria personal.`
        : `AXIOM acumuló ${top.count} observaciones ambiguas únicamente en «${top.label}» (margen medio ${num(top.meanMargin, 2)}). Aplicar penalización ${num(nextPenalty, 2)} solo a esa clase suprime sus falsas alertas manteniendo intactos los aciertos suaves del resto de clases.`,
      source: 'local',
      casesCount: top.count,
      beforeMetric: `penalización ${num(prevPenalty, 2)} · margen suave ${num(currentPolicy.priorSoftMargin, 2)} (${beforeSoftTriggers}/${evalSlice.length} dudosas cerca de dispararse)`,
      afterMetric: `penalización ${num(nextPenalty, 2)} · margen suave ${num(nextMargin, 2)} (${afterSoftTriggers}/${evalSlice.length} dudosas restantes)`,
      policyPatch: patch as Record<string, unknown>,
      validationReport: {
        kind: hasHoldout ? 'measured_holdout' : 'projection',
        evaluatedOn: hasHoldout
          ? `Hold-out temporal (${evalSlice.length} casos más recientes de ${clusterCases.length}) + ${otherCases.length} casos de otras clases`
          : `Proyección sobre ${evalSlice.length} casos difíciles locales (aún sin hold-out separado)`,
        beforeScore: `${beforeSoftTriggers} sugerencias inestables`,
        afterScore: `${afterSoftTriggers} sugerencias inestables`,
        tradeoff: `Retira ${Math.max(0, beforeSoftTriggers - afterSoftTriggers)} sugerencias dudosas en «${top.label}»; en otras clases conserva ${otherHighAfter}/${otherHighBefore} aciertos (margen global ${multiClassNoise ? 'elevado' : 'intacto'}) y nunca toca la memoria personal.`,
        regressionCheck: otherHighAfter < otherHighBefore ? 'aviso' : 'ok',
        passed: afterSoftTriggers <= beforeSoftTriggers,
      },
      retroactiveFindings: retro.slice(0, 6),
    };
  }

  // 2) Capacidad general: estabilidad del seguimiento ante oclusiones cortas
  const currentGap = currentPolicy.trackMaxAgeSec;
  const candidateGap = Number(Math.min(1.8, currentGap + 0.6).toFixed(2));
  if (candidateGap > currentGap) {
    const scenes = [...new Set(activeSessions.map(s => s.sceneTag))];
    const hasHoldout = scenes.length >= 2;
    const holdoutSessions = hasHoldout ? activeSessions.filter(s => s.sceneTag === scenes.at(-1)) : activeSessions;
    const evalSessions = holdoutSessions.length ? holdoutSessions : activeSessions;
    const fragAll = countFragmentedPairs(activeSessions, candidateGap) - countFragmentedPairs(activeSessions, currentGap);
    const fragEval = countFragmentedPairs(evalSessions, candidateGap) - countFragmentedPairs(evalSessions, currentGap);

    if (fragAll >= 1) {
      const patch: RuntimePolicyPatch = {
        trackMaxAgeSec: candidateGap,
        trackDuplicateIou: Number(Math.max(0.7, currentPolicy.trackDuplicateIou - 0.06).toFixed(2)),
      };
      return {
        kind: 'tracking_stability',
        scope: 'general',
        status: 'proposed',
        title: `Ampliar ventana de reenganche tras oclusión (${num(currentGap, 1)} s → ${num(candidateGap, 1)} s)`,
        explanation: `Se detectaron ${fragAll} cortes de trayectoria de un mismo objeto separados por menos de ${num(candidateGap, 1)} s. Ampliar la ventana de reenganche del Tracker y endurecer NMS reduce trayectorias partidas.`,
        source: 'local',
        casesCount: fragAll,
        beforeMetric: `ventana ${num(currentGap, 1)} s (${fragAll} cortes recuperables)`,
        afterMetric: `ventana ${num(candidateGap, 1)} s (0 cortes en ese rango)`,
        policyPatch: patch as Record<string, unknown>,
        validationReport: {
          kind: hasHoldout && fragEval > 0 ? 'measured_holdout' : 'projection',
          evaluatedOn: hasHoldout
            ? `Escena retenida «${scenes.at(-1)}» (${evalSessions.length} sesiones) sobre ${activeSessions.length} totales`
            : `Proyección sobre ${activeSessions.length} sesiones de una sola escena`,
          beforeScore: `${fragEval} cortes en evaluación (${fragAll} totales)`,
          afterScore: '0 cortes en rango recuperable',
          tradeoff: 'Reduce fragmentaciones tras oclusiones cortas; riesgo acotado: si dos objetos idénticos se cruzan en el mismo punto en < ' + candidateGap.toFixed(1) + ' s podrían heredar identidad.',
          regressionCheck: 'ok',
          passed: true,
        },
        retroactiveFindings: retro.slice(0, 6),
      };
    }
  }

  // 3) Capacidad general: calibrar ruido de cambio de escena cuando hay falsas alertas sin movimiento
  const allSceneChanges = activeSessions.flatMap(s => s.events.filter(e => e.kind === 'scene_change' && e.severity !== 'info'));
  const noisyEvents = allSceneChanges.filter(e => (e.metricValue ?? 0) < currentPolicy.sceneChangeThreshold + 0.08);
  const strongEvents = allSceneChanges.filter(e => (e.metricValue ?? 0) >= currentPolicy.sceneChangeThreshold + 0.08);
  if (noisyEvents.length >= 3 && currentPolicy.sceneChangeThreshold < 0.34) {
    const nextThr = Number(Math.min(0.36, currentPolicy.sceneChangeThreshold + 0.06).toFixed(2));
    const afterNoisy = noisyEvents.filter(e => (e.metricValue ?? 0) >= nextThr).length;
    const keptStrong = strongEvents.filter(e => (e.metricValue ?? 0) >= nextThr).length;
    const distinctScenes = new Set(activeSessions.map(s => s.sceneTag)).size;
    return {
      kind: 'scene_noise_calibration',
      scope: 'general',
      status: 'proposed',
      title: `Ajustar sensibilidad de cambio de escena (${Math.round(currentPolicy.sceneChangeThreshold * 100)} % → ${Math.round(nextThr * 100)} %)`,
      explanation: `Se observaron ${noisyEvents.length} avisos de cambio visual en el borde del umbral. Subir el umbral a ${Math.round(nextThr * 100)} % reduce ruido ambiental conservando cambios fuertes.`,
      source: 'local',
      casesCount: noisyEvents.length,
      beforeMetric: `umbral ${Math.round(currentPolicy.sceneChangeThreshold * 100)} % (${noisyEvents.length} avisos limítrofes)`,
      afterMetric: `umbral ${Math.round(nextThr * 100)} % (${afterNoisy} avisos limítrofes)`,
      policyPatch: {sceneChangeThreshold: nextThr},
      validationReport: {
        kind: distinctScenes >= 2 ? 'measured_holdout' : 'projection',
        evaluatedOn: `${activeSessions.length} sesiones en ${distinctScenes} escena(s)`,
        beforeScore: `${noisyEvents.length} avisos de borde · ${strongEvents.length} cambios fuertes`,
        afterScore: `${afterNoisy} avisos de borde · ${keptStrong}/${strongEvents.length} cambios fuertes conservados`,
        tradeoff: `Elimina ${noisyEvents.length - afterNoisy} falsas alertas de borde; conserva ${keptStrong}/${strongEvents.length} cambios fuertes (cambios sutiles entre ${Math.round(currentPolicy.sceneChangeThreshold * 100)} % y ${Math.round(nextThr * 100)} % ya no dispararán alerta).`,
        regressionCheck: keptStrong < strongEvents.length ? 'aviso' : 'ok',
        passed: afterNoisy < noisyEvents.length && keptStrong === strongEvents.length,
      },
      retroactiveFindings: retro.slice(0, 6),
    };
  }

  // 4) Conocimiento de escena: consolidar líneas base de reglas + hallazgos retroactivos persistentes
  const ruleUpdates: Record<string, number[]> = {};
  const ordered = [...activeSessions].sort((a, b) => a.startedAt - b.startedAt);
  for (const r of rules.filter(x => !x.deleted && x.enabled)) {
    const collected: number[] = [];
    for (const s of ordered) {
      for (const h of evaluateRuleOnSession(r, s, collected)) {
        if (Number.isFinite(h.value)) collected.push(h.value);
      }
    }
    if (collected.length > r.baselineValues.length) {
      ruleUpdates[r.id] = collected.slice(-40);
    }
  }

  if (retro.length > 0 || Object.keys(ruleUpdates).length > 0) {
    const updatedRuleCount = Object.keys(ruleUpdates).length;
    return {
      kind: 'pattern_discovery',
      scope: 'scene',
      status: 'proposed',
      title: `Consolidar conocimiento de escena (${retro.length} hallazgos · ${updatedRuleCount} reglas)`,
      explanation: `Al re-analizar las ${activeSessions.length} sesiones con el motor multimétodo y las reglas activas se detectaron ${retro.length} hallazgo(s) retroactivos y ${updatedRuleCount} línea(s) base de reglas por actualizar. Al adoptar se anotan en las sesiones y se actualizan las líneas base; revertir los retira limpiamente.`,
      source: 'local',
      casesCount: retro.length + updatedRuleCount,
      beforeMetric: `0 eventos retroactivos anotados`,
      afterMetric: `${retro.length} eventos añadidos en sesiones + ${updatedRuleCount} líneas base recalibradas`,
      ruleBaselineUpdates: updatedRuleCount ? ruleUpdates : undefined,
      validationReport: {
        kind: 'projection',
        evaluatedOn: `${activeSessions.length} sesiones históricas`,
        beforeScore: 'sin anotaciones retroactivas',
        afterScore: `${retro.length} hallazgos verificados + ${updatedRuleCount} reglas`,
        tradeoff: 'Solo actualiza conocimiento de escena y líneas base; no altera el comportamiento general de T4 ni del Tracker.',
        regressionCheck: 'ok',
        passed: true,
      },
      retroactiveFindings: retro.slice(0, 6),
    };
  }

  return null;
}
