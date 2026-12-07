// Motor de investigación retroactiva (100 % local, 0 USD) y generador de dossiers de evidencia para Mistral.
// Responde preguntas formuladas días o semanas después recalculando sobre trayectorias crudas, eventos y CSVs guardados.
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, InvestigationResult, SessionRecord, WatchRule} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones} from '../lab/physics.ts';
import {evaluateRuleOnSession} from './rules.ts';
import {correlateSourcesWithSessions, sessionPrimaryMetric} from './sources.ts';

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

/** Investiga una pregunta en español sobre todas las sesiones, trayectorias, reglas, hipótesis y CSVs guardados. */
export function investigateLocally(
  question: string,
  sessions: SessionRecord[],
  sources: DataSourceRecord[] = [],
  rules: WatchRule[] = [],
  hypotheses: HypothesisRecord[] = [],
): InvestigationResult {
  const active = sessions.filter(s => !s.deleted).sort((a, b) => b.startedAt - a.startedAt);
  const q = norm(question);
  if (!active.length) {
    return {
      question,
      answer: 'Todavía no hay sesiones grabadas para investigar. Empieza observando una escena, mide una rampa/péndulo o carga el conjunto de ejemplo interactivo.',
      findings: [],
      evidence: [],
      nextObservation: 'Graba al menos 2 sesiones de la misma escena o experimento para activar comparaciones y detección de anomalías.',
      source: 'local',
    };
  }

  // 1. Pregunta retroactiva sobre desviación lateral antes del final (p. ej. «¿se desviaba antes de llegar al final?»).
  if (/desvi|curva|torc|lateral|carril|recto/.test(q)) {
    const analyzed: {session: SessionRecord; trLabel: string; endSec: number; ramp: ReturnType<typeof analyzeRamp>}[] = [];
    for (const s of active) {
      for (const tr of s.trajectories) {
        const ramp = analyzeRamp(tr.points);
        if (ramp.valid) analyzed.push({session: s, trLabel: tr.label, endSec: tr.endSec, ramp});
      }
    }
    if (!analyzed.length) {
      return {
        question,
        answer: 'Revisé las sesiones guardadas, pero ninguna tiene trayectorias con suficientes puntos (≥ 8) para medir desviación lateral.',
        findings: [],
        evidence: [],
        nextObservation: 'Graba una pasada completa en Rampa o en modo Observar manteniendo el teléfono quieto.',
        source: 'local',
      };
    }
    const drifted = analyzed.filter(a => a.ramp.driftedBeforeEnd);
    const findings: string[] = [];
    const evidence: EvidenceRef[] = [];
    for (const a of analyzed.slice(0, 6)) {
      const unit = a.ramp.unit === 'm' ? 'cm' : 'u';
      const scale = a.ramp.unit === 'm' ? 100 : 1;
      const early = (a.ramp.lateralEarlyMax * scale).toFixed(a.ramp.unit === 'm' ? 1 : 3);
      const end = (a.ramp.lateralEndMax * scale).toFixed(a.ramp.unit === 'm' ? 1 : 3);
      const line = a.ramp.driftedBeforeEnd
        ? `${a.session.title} (${a.trLabel}): SÍ se desvió hacia la ${a.ramp.lateralDirection} en el tramo final (${end} ${unit} vs ${early} ${unit} al inicio).`
        : `${a.session.title} (${a.trLabel}): trayectoria estable (${end} ${unit} al final vs ${early} ${unit} al inicio).`;
      findings.push(line);
      evidence.push({
        sessionId: a.session.id, sessionTitle: a.session.title, atSec: a.endSec,
        metric: `${end} ${unit}`, note: line,
      });
    }
    const answer = drifted.length > 0
      ? `Sí: en ${drifted.length} de ${analyzed.length} trayectorias analizadas retroactivamente el objeto se desvió antes de llegar al final (predominantemente hacia la ${drifted[0]!.ramp.lateralDirection}).`
      : `No: en las ${analyzed.length} trayectorias analizadas el objeto mantuvo un rumbo estable hasta el final sin desviación lateral significativa.`;
    return {
      question, answer, findings, evidence,
      suggestedHypothesis: drifted.length >= 2 ? {
        title: `Desviación hacia la ${drifted[0]!.ramp.lateralDirection} en el tramo final`,
        statement: `La desviación aparece de forma repetida en el último 40 % del trayecto (${drifted.length}/${analyzed.length} ensayos).`,
      } : undefined,
      nextObservation: drifted.length > 0
        ? 'Prueba a invertir la orientación del objeto o nivelar transversalmente la rampa y repite 2 pasadas para aislar la causa.'
        : 'Si quieres comprobar mayor sensibilidad, calibra con una referencia más larga y registra desde vista cenital.',
      source: 'local',
    };
  }

  // 2. Pregunta sobre anomalías / cambios / orden cronológico («qué cambió», «qué pasó», «en qué orden», «anomalía»).
  if (/anomali|raro|cambio|cambi|paso|ocurrio|orden|secuencia|resumen/.test(q)) {
    const anomalies: EvidenceRef[] = [];
    const findings: string[] = [];
    for (const s of active.slice(0, 6)) {
      const anomEvents = s.events.filter(e => e.severity === 'anomaly');
      for (const e of anomEvents) {
        anomalies.push({
          sessionId: s.id, sessionTitle: s.title, eventId: e.id, atSec: e.atSec,
          metric: e.zScore ? `z=${e.zScore.toFixed(1)}` : e.metricValue !== undefined ? `${e.metricValue.toFixed(2)} ${e.metricUnit ?? ''}`.trim() : undefined,
          note: `${e.title}: ${e.detail}`,
        });
      }
      const chronological = [...s.events].sort((a, b) => a.atSec - b.atSec).slice(0, 4)
        .map(e => `t=${e.atSec.toFixed(1)} s ${e.title}`).join(' → ');
      findings.push(`${s.title} (${s.durationSec.toFixed(1)} s, ${s.events.length} eventos, ${anomEvents.length} anomalías): ${chronological || s.summary.headline}`);
    }
    const latest = active[0]!;
    const timelineRefs: EvidenceRef[] = [...latest.events].sort((a, b) => a.atSec - b.atSec).slice(0, 5).map(e => ({
      sessionId: latest.id, sessionTitle: latest.title, eventId: e.id, atSec: e.atSec,
      metric: e.metricValue !== undefined ? `${e.metricValue.toFixed(2)} ${e.metricUnit ?? ''}`.trim() : undefined,
      note: `${e.title} — ${e.detail}`,
    }));
    const answer = anomalies.length
      ? `Encontré ${anomalies.length} anomalía(s) a través de ${active.length} sesiones. En la sesión más reciente («${latest.title}») se registraron ${latest.events.length} eventos en orden cronológico y un índice de cambio de escena de ${Math.round(latest.summary.changeScore * 100)} %.`
      : `Sin anomalías fuera de lo habitual en las ${active.length} sesiones revisadas. En «${latest.title}» ocurrieron ${latest.events.length} eventos ordenados (cambio de escena ${Math.round(latest.summary.changeScore * 100)} %).`;
    return {
      question, answer, findings,
      evidence: anomalies.length ? [...anomalies.slice(0, 5), ...timelineRefs.slice(0, 3)] : timelineRefs,
      nextObservation: 'Toca cualquier hallazgo para saltar al instante exacto en la línea de tiempo y ver su recorte y trayectoria.',
      source: 'local',
    };
  }

  // 3. Pregunta sobre correlación con hojas de cálculo / CSV / ángulo / sensores / hipótesis.
  if (/csv|hoja|dato|correlac|angulo|inclin|sensor|relacion|hipotes|predicc/.test(q)) {
    const corrs = correlateSourcesWithSessions(sources, active);
    const findings: string[] = corrs.map(c => c.summary);
    const evidence: EvidenceRef[] = [];
    for (const s of active.slice(0, 5)) {
      const m = sessionPrimaryMetric(s);
      const tilt = s.sensor?.tiltDeg !== undefined ? ` · inclinación ${s.sensor.tiltDeg.toFixed(1)}°` : '';
      if (m) {
        evidence.push({
          sessionId: s.id, sessionTitle: s.title, atSec: 0,
          metric: `${m.value.toFixed(2)} ${m.unit}`,
          note: `${s.title}: ${m.name} ${m.value.toFixed(2)} ${m.unit}${tilt}`,
        });
      }
    }
    const evaluatedH = hypotheses.filter(h => !h.deleted && h.prediction?.evaluatedSessionId);
    for (const h of evaluatedH.slice(0, 3)) {
      findings.push(`Hipótesis «${h.title}»: ${h.prediction!.matched ? 'CONFIRMADA' : 'REFUTADA'} (esperado ${h.prediction!.expectedRange[0]}–${h.prediction!.expectedRange[1]} ${h.prediction!.unit}, medido ${h.prediction!.actualValue?.toFixed(2)} ${h.prediction!.unit}).`);
    }
    const answer = corrs.length
      ? `Detecté ${corrs.length} relación(es) estadísticamente relevantes entre tus datos importados y las mediciones de cámara. La más fuerte: ${corrs[0]!.summary}`
      : evaluatedH.length
        ? `Hay ${evaluatedH.length} hipótesis con predicción ya contrastada frente a resultados reales.`
        : 'Aún no hay suficientes pares sesión + tabla CSV (mínimo 3) para calcular correlaciones robustas. Importa una hoja CSV en la pestaña Datos o registra inclinación en 3 sesiones.';
    return {
      question, answer, findings, evidence,
      nextObservation: corrs.length
        ? `Anota un valor extremo nuevo de «${corrs[0]!.column}» y graba una sesión para comprobar si la recta de tendencia sigue cumpliéndose.`
        : 'Importa un CSV con columnas como «sesion, angulo_deg, masa_g» para cruzarlo automáticamente con tus sesiones.',
      source: 'local',
    };
  }

  // 4. Pregunta sobre péndulo / período / frecuencia / oscilación.
  if (/pendul|period|oscil|frecuenc|longitud/.test(q)) {
    const findings: string[] = [];
    const evidence: EvidenceRef[] = [];
    for (const s of active) {
      for (const tr of s.trajectories) {
        const p = tr.pendulum ?? analyzePendulum(tr.points);
        if (!p.valid) continue;
        const agree = p.methodAgreement === 'coinciden' ? 'ambos métodos coinciden' : p.methodAgreement === 'difieren' ? 'los dos métodos difieren' : 'un solo método';
        const line = `${s.title}: T = ${p.periodZeroCross.toFixed(3)} s (IC 95 % ${p.periodIc95[0].toFixed(3)}–${p.periodIc95[1].toFixed(3)} s, ${p.cycles} ciclos, ${agree})` +
          (p.equivalentLengthM ? `, longitud equiv. ${(p.equivalentLengthM * 100).toFixed(1)} cm` : '') + '.';
        findings.push(line);
        evidence.push({sessionId: s.id, sessionTitle: s.title, atSec: tr.startSec, metric: `T=${p.periodZeroCross.toFixed(3)} s`, note: line});
      }
    }
    return {
      question,
      answer: findings.length ? `Analicé ${findings.length} oscilación(es) con contraste entre cruces por equilibrio y picos extremos.` : 'No hay sesiones con oscilaciones suficientes (≥ 2 ciclos completos).',
      findings, evidence,
      nextObservation: 'Para contrastar el péndulo, cambia la longitud del hilo en un 25 % y comprueba si el período escala como √L.',
      source: 'local',
    };
  }

  // 5. Pregunta sobre tiempos de tránsito / zonas / reglas / comparación general entre sesiones.
  const findings: string[] = [];
  const evidence: EvidenceRef[] = [];
  for (const r of rules.filter(x => !x.deleted && x.enabled).slice(0, 3)) {
    for (const s of active.slice(0, 5)) {
      for (const hit of evaluateRuleOnSession(r, s)) {
        findings.push(`${s.title} · ${hit.summary}`);
        evidence.push({sessionId: s.id, sessionTitle: s.title, atSec: hit.atSec, metric: `${hit.value.toFixed(2)} ${hit.unit}`, note: hit.summary});
      }
    }
  }
  for (const s of active.slice(0, 6)) {
    const m = sessionPrimaryMetric(s);
    const {transits} = analyzeZones(s.trajectories, s.zones);
    const extra = transits.length ? ` · ${transits.length} tránsitos (media ${(transits.reduce((a, b) => a + b.transitSec, 0) / transits.length).toFixed(2)} s)` : '';
    const line = `${s.title} [${s.sceneTag}]: ${m ? `${m.name} ${m.value.toFixed(2)} ${m.unit}` : s.summary.headline}${extra} · ${s.summary.anomalyCount} anomalías.`;
    findings.push(line);
    evidence.push({sessionId: s.id, sessionTitle: s.title, atSec: 0, metric: m ? `${m.value.toFixed(2)} ${m.unit}` : undefined, note: line});
  }
  return {
    question,
    answer: `Comparativa de ${active.length} sesiones (${active.reduce((a, s) => a + s.trajectories.length, 0)} trayectorias, ${active.reduce((a, s) => a + s.events.length, 0)} eventos). Puedes preguntar por desviación lateral al final, anomalías, orden cronológico, péndulo, zonas o correlaciones con CSV.`,
    findings: findings.slice(0, 8),
    evidence: evidence.slice(0, 8),
    nextObservation: 'Si conectas tu cuenta privada en Ajustes, puedes pedir también a Mistral que cruce todas estas pruebas para proponer nuevas hipótesis.',
    source: 'local',
  };
}

/** Construye un dossier compacto (< 3500 caracteres) con la evidencia local relevante para Mistral Investigador. */
export function buildInvestigationDigest(
  question: string,
  sessions: SessionRecord[],
  sources: DataSourceRecord[],
  rules: WatchRule[],
  hypotheses: HypothesisRecord[],
): string {
  const local = investigateLocally(question, sessions, sources, rules, hypotheses);
  const compactSessions = sessions.filter(s => !s.deleted).slice(0, 6).map(s => {
    const m = sessionPrimaryMetric(s);
    const ramps = s.trajectories.map(t => ({label: t.label, r: analyzeRamp(t.points)})).filter(x => x.r.valid).slice(0, 2)
      .map(x => ({
        objeto: x.label,
        v_ols: Number(x.r.speedOls.toFixed(3)),
        v_robusta: Number(x.r.speedRobust.toFixed(3)),
        acuerdo: x.r.methodAgreement,
        acel: Number(x.r.accel.toFixed(3)),
        desvio_inicio: Number(x.r.lateralEarlyMax.toFixed(3)),
        desvio_final: Number(x.r.lateralEndMax.toFixed(3)),
        dir_desvio: x.r.lateralDirection,
        unidad: x.r.unit,
      }));
    return {
      id: s.id,
      titulo: s.title,
      escena: s.sceneTag,
      duracion_s: Number(s.durationSec.toFixed(1)),
      inclinacion_deg: s.sensor?.tiltDeg ?? null,
      metrica: m ? `${m.name} ${m.value.toFixed(3)} ${m.unit}` : null,
      anomalias: s.summary.anomalyCount,
      trayectorias: ramps,
      eventos_clave: s.events.filter(e => e.severity !== 'info').slice(0, 4).map(e => ({t: Number(e.atSec.toFixed(1)), tipo: e.kind, titulo: e.title, detalle: e.detail})),
    };
  });
  const corrs = correlateSourcesWithSessions(sources, sessions).slice(0, 4).map(c => c.summary);
  const payload = {
    analisis_local: {respuesta: local.answer, hallazgos: local.findings.slice(0, 6)},
    sesiones: compactSessions,
    correlaciones_csv: corrs,
    hipotesis_activas: hypotheses.filter(h => !h.deleted).slice(0, 4).map(h => ({titulo: h.title, estado: h.status, prediccion: h.prediction ?? null})),
  };
  return JSON.stringify(payload).slice(0, 3800);
}
