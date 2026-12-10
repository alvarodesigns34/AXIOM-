// Motor de Informes de Inteligencia y Análisis de Flujo de AXIOM.
// Convierte vídeos (p. ej. calle agregada o laboratorio), sesiones, tablas CSV, reglas e hipótesis en un informe
// estructurado y verificable: primero en local al instante (0 USD) y ampliable con Mistral Large 4 (incluyendo
// hasta 2 fotogramas clave limpios sin EXIF si el usuario lo autoriza y NO está en modo Calle agregada).
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, SessionRecord, WatchRule} from './types.ts';
import {buildKnowledgeGraph} from './ontology.ts';
import {correlateSourcesWithSessions} from './sources.ts';
import {analyzePendulum, analyzeRamp, detectChangePoint} from '../lab/physics.ts';
import type {BriefingAnswer, BriefingResponse} from '../cloud/client.ts';
import {auditNumbers, buildVerificationReport, collectKnownNumbers} from './verify.ts';
import {cleanJpegSegments} from './jpeg.ts';


/** Coma decimal en los textos del informe («2,8 s», «0,27 m/s»): los datos numéricos siguen siendo números. */
export {deci} from './es.ts';
import {deci} from './es.ts';

export interface FlowDynamics {
  sessionId: string;
  sessionTitle: string;
  durationSec: number;
  totalElements: number;
  flowRatePerMin: number;
  dominantDirection: 'izquierda → derecha' | 'derecha → izquierda' | 'arriba → abajo' | 'abajo → arriba' | 'mixta / bidireccional' | 'sin movimiento suficiente';
  directionShares: {right: number; left: number; down: number; up: number};
  meanSpeed: number;
  peakSpeed: number;
  speedUnit: string;
  meanDwellSec: number;
  stopsCount: number;
  congestionIndex: number; // coeficiente de variación en ventanas temporales (0 = uniforme, > 0.6 = ráfagas/congestión)
  peakWindow: {startSec: number; endSec: number; count: number} | null;
  windows: {startSec: number; endSec: number; count: number}[];
  privacyMode: 'standard' | 'aggregate';
  captureGrade: string;
}

export interface IntelligenceBriefing {
  id: string;
  createdAt: number;
  source: 'local' | 'mistral_frontier';
  model?: string;
  costMicroUsd?: number | null;
  cached?: boolean;
  keyframesAttached: number;
  title: string;
  executiveSummary: string;
  situationPicture: string;
  keyMetrics: {label: string; value: string; context: string}[];
  timelineHighlights: {sessionId: string; sessionTitle: string; atSec?: number; title: string; detail: string; severity: 'info' | 'notable' | 'anomaly'}[];
  anomalies: {title: string; explanation: string; sessionId: string; sessionTitle: string; atSec?: number}[];
  causalHypotheses: {title: string; statement: string; status: 'principal' | 'rival' | 'por_comprobar'}[];
  recommendedActions: string[];
  flowSummary?: FlowDynamics;
  confidence: 'baja' | 'media' | 'alta';
  uncertainty: string;
  refusal?: string;
  evidence: EvidenceRef[];
  /** Verificación local de cifras y citas del informe de IA (0 USD). */
  verification?: {score: number; label: string; unsupported: string[]; droppedMetrics: number; discardedCitations: number};
  /** Origen de los fotogramas enviados: miniaturas de eventos o fotogramas del vídeo grabado. */
  keyframeSource?: 'eventos' | 'video';
  /** Hojas de contacto (mosaicos con marca de tiempo) que vio Mistral. */
  contactSheets?: number;
  /** Cobertura visual real de la revisión por tramos en la que se basa el informe (si la hubo). */
  coverage?: import('./review.ts').Coverage;
  /** Lo que se ve en la grabación, descrito a partir de las viñetas y la cronología. */
  sceneDescription?: string;
  /** Capítulos de la grabación, con su tramo exacto. */
  chapters?: {startSec?: number; endSec?: number; title: string; summary: string}[];
  /** Objetos presentes y cuándo aparecen. */
  objectInventory?: {name: string; firstSec?: number; lastSec?: number; presence: string; note: string}[];
  /** Observaciones visuales con su instante y su fuente (fotograma, datos o ambos). */
  visualObservations?: {atSec?: number; observation: string; source: 'fotograma' | 'datos' | 'ambos'}[];
  /** Datos que faltarían para concluir con más seguridad. */
  dataGaps?: string[];
  /**
   * Afirmaciones centrales con su tipo epistémico, intervalo y evidencia. `checked` indica si AXIOM pudo comprobar
   * localmente el intervalo y las cifras; si no, la afirmación se muestra rebajada.
   */
  claims?: {statement: string; kind: import('../cloud/client.ts').ClaimKind; startSec?: number; endSec?: number; evidence: string; checked: boolean}[];
  /** Revisión de las observaciones provisionales anotadas durante la grabación. */
  provisionalReview?: {text: string; verdict: 'confirmada' | 'descartada' | 'sin_datos'; atSec?: number; reason: string}[];
  /** Sesión principal del informe. */
  sessionId?: string;
}

/** Analiza dinámica de flujo, dirección dominante, ráfagas/congestión y ventana pico de una sesión o vídeo. */
export function analyzeFlowDynamics(session: SessionRecord): FlowDynamics {
  const dur = Math.max(0.5, session.durationSec);
  const privacyMode = session.privacyMode === 'aggregate' ? 'aggregate' : 'standard';
  const totalElements = Math.max(session.summary.objectCount, session.trajectories.length);
  const flowRatePerMin = Number(((totalElements / dur) * 60).toFixed(1));

  let right = 0, left = 0, down = 0, up = 0;
  const speeds: number[] = [];
  let stopsCount = 0;
  let dwellSum = 0;

  for (const tr of session.trajectories) {
    dwellSum += tr.dwellSec;
    if (tr.points.length < 2) continue;
    const p0 = tr.points[0]!;
    const p1 = tr.points[tr.points.length - 1]!;
    const dx = p1.x - p0.x;
    const dy = p1.y - p0.y;
    const dist = Math.hypot(dx, dy);
    const dt = Math.max(0.05, p1.t - p0.t);
    speeds.push(dist / dt);
    if (dist < 0.04 && tr.dwellSec >= 1.2) stopsCount++;
    if (dist >= 0.05) {
      if (Math.abs(dx) >= Math.abs(dy)) {
        if (dx > 0) right++; else left++;
      } else {
        if (dy > 0) down++; else up++;
      }
    }
  }

  const totalDir = right + left + down + up;
  let dominantDirection: FlowDynamics['dominantDirection'] = 'sin movimiento suficiente';
  if (totalDir > 0) {
    const shares = [
      {dir: 'izquierda → derecha' as const, n: right},
      {dir: 'derecha → izquierda' as const, n: left},
      {dir: 'arriba → abajo' as const, n: down},
      {dir: 'abajo → arriba' as const, n: up},
    ].sort((a, b) => b.n - a.n);
    dominantDirection = shares[0]!.n / totalDir >= 0.55 ? shares[0]!.dir : 'mixta / bidireccional';
  }

  // Ventanas temporales (4 a 8 ventanas) para detectar ráfagas y ventana pico
  const winCount = Math.min(8, Math.max(4, Math.round(dur / 3)));
  const winLen = dur / winCount;
  const windows: {startSec: number; endSec: number; count: number}[] = Array.from({length: winCount}, (_, i) => ({
    startSec: Number((i * winLen).toFixed(1)),
    endSec: Number(((i + 1) * winLen).toFixed(1)),
    count: 0,
  }));

  if (session.aggregate?.bins?.length) {
    for (const b of session.aggregate.bins) {
      const idx = Math.min(winCount - 1, Math.max(0, Math.floor(b.tSec / winLen)));
      windows[idx]!.count += b.count;
    }
  } else if (session.trajectories.length) {
    for (const tr of session.trajectories) {
      const mid = (tr.startSec + tr.endSec) / 2;
      const idx = Math.min(winCount - 1, Math.max(0, Math.floor(mid / winLen)));
      windows[idx]!.count += 1;
    }
  } else {
    for (const ev of session.events) {
      const idx = Math.min(winCount - 1, Math.max(0, Math.floor(ev.atSec / winLen)));
      windows[idx]!.count += 1;
    }
  }

  const counts = windows.map(w => w.count);
  const meanC = counts.reduce((a, b) => a + b, 0) / Math.max(1, counts.length);
  const stdC = Math.sqrt(counts.reduce((a, c) => a + (c - meanC) ** 2, 0) / Math.max(1, counts.length));
  const congestionIndex = meanC > 0 ? Number((stdC / meanC).toFixed(2)) : 0;
  const peakWindow = [...windows].sort((a, b) => b.count - a.count)[0] ?? null;

  const mainTraj = session.trajectories[0];
  const meanSpeed = speeds.length ? Number((speeds.reduce((a, b) => a + b, 0) / speeds.length).toFixed(2))
    : (mainTraj?.ramp?.valid ? Number(mainTraj.ramp.speedRobust.toFixed(2)) : 0);
  const peakSpeed = speeds.length ? Number(Math.max(...speeds).toFixed(2)) : meanSpeed;
  const speedUnit = mainTraj?.ramp?.unit === 'm' || session.calibrated ? 'm/s' : 'u/s';
  const meanDwellSec = session.aggregate?.meanDwellSec
    ?? (session.trajectories.length ? Number((dwellSum / session.trajectories.length).toFixed(2)) : 0);

  return {
    sessionId: session.id,
    sessionTitle: session.title,
    durationSec: Number(dur.toFixed(2)),
    totalElements,
    flowRatePerMin,
    dominantDirection,
    directionShares: {
      right: totalDir ? Math.round((right / totalDir) * 100) : 0,
      left: totalDir ? Math.round((left / totalDir) * 100) : 0,
      down: totalDir ? Math.round((down / totalDir) * 100) : 0,
      up: totalDir ? Math.round((up / totalDir) * 100) : 0,
    },
    meanSpeed,
    peakSpeed,
    speedUnit,
    meanDwellSec,
    stopsCount,
    congestionIndex,
    peakWindow: peakWindow && peakWindow.count > 0 ? peakWindow : null,
    windows,
    privacyMode,
    captureGrade: session.captureQuality?.grade ?? 'no medida',
  };
}

/** Capítulos e inventario a partir de la cronología local del vídeo (sin IA): tramos de actividad/calma/oscuridad. */
export function localVideoSections(scan: NonNullable<SessionRecord['videoScan']>): Pick<IntelligenceBriefing, 'chapters' | 'objectInventory' | 'dataGaps'> {
  const names = {actividad: 'Actividad', calma: 'Calma', oscuro: 'Poca luz', corte: 'Cambio brusco de plano'} as const;
  const merged: {startSec: number; endSec: number; kind: keyof typeof names}[] = [];
  for (const seg of scan.segments) {
    const last = merged.at(-1);
    const short = seg.endSec - seg.startSec + scan.stepSec < scan.stepSec * 1.5 && seg.kind !== 'corte' && seg.kind !== 'oscuro';
    if (last && (last.kind === seg.kind || short)) last.endSec = Math.max(last.endSec, seg.endSec);
    else merged.push({...seg});
  }
  const objectsIn = (a: number, b: number) => {
    const c = new Map<string, number>();
    for (const smp of scan.samples) if (smp.t >= a - 1e-6 && smp.t <= b + 1e-6) for (const [l] of smp.objects) c.set(l, (c.get(l) ?? 0) + 1);
    return [...c.entries()].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([l]) => l);
  };
  const chapters = merged.slice(0, 12).map(m => {
    const objs = objectsIn(m.startSec, m.endSec);
    return {startSec: m.startSec, endSec: m.endSec, title: names[m.kind],
      summary: deci(`${(m.endSec - m.startSec + scan.stepSec).toFixed(1)} s${objs.length ? ` · se ve: ${objs.join(', ')}` : ''}.`)};
  });
  return {
    chapters,
    objectInventory: scan.inventory.slice(0, 20).map(i => ({name: i.label, firstSec: i.firstSec, lastSec: i.lastSec,
      presence: `${Math.round(i.presence * 100)} % de la grabación`, note: i.maxCount > 1 ? `hasta ${i.maxCount} a la vez` : ''})),
    dataGaps: scan.detector === 'ninguno' ? ['El detector de objetos no estaba disponible: la cronología solo mide luz y movimiento.'] : [],
  };
}

/** Construye un Informe de Inteligencia completo 100 % local (0 ms, 0 USD) listo para leer o elevar con Mistral Large 4. */
export function buildLocalBriefing(
  sessions: SessionRecord[],
  sources: DataSourceRecord[],
  rules: WatchRule[],
  hypotheses: HypothesisRecord[],
  focusSessionId?: string | null,
): IntelligenceBriefing {
  const active = sessions.filter(s => !s.deleted).sort((a, b) => a.startedAt - b.startedAt);
  const focus = focusSessionId ? active.find(s => s.id === focusSessionId) ?? active.at(-1) ?? null : active.at(-1) ?? null;
  const scope = focus ? active.filter(s => s.sceneTag === focus.sceneTag) : active;
  const targetSessions = scope.length ? scope : active;
  const graph = buildKnowledgeGraph(targetSessions, sources, rules, hypotheses);
  const flow = focus ? analyzeFlowDynamics(focus) : undefined;
  const corrs = correlateSourcesWithSessions(sources, targetSessions);

  const totalAnoms = targetSessions.reduce((sum, s) => sum + s.summary.anomalyCount, 0);
  const totalObjs = targetSessions.reduce((sum, s) => sum + s.summary.objectCount, 0);
  const totalDur = targetSessions.reduce((sum, s) => sum + s.durationSec, 0);
  const cp = targetSessions.length >= 4 ? detectChangePoint(targetSessions.map(s => s.summary.objectCount)) : {found: false, index: -1, beforeMean: 0, afterMean: 0, effectSize: 0};

  const title = focus
    ? `Informe · ${focus.title}`
    : `Informe de ${targetSessions.length} sesiones`;

  const keyMetrics: IntelligenceBriefing['keyMetrics'] = [];
  if (flow) {
    keyMetrics.push(
      {label: 'Elementos detectados', value: String(flow.totalElements), context: deci(`${flow.flowRatePerMin} / min en ${flow.durationSec} s (${flow.privacyMode === 'aggregate' ? 'agregado privado' : 'seguimiento local'})`)},
      {label: 'Flujo predominante', value: flow.dominantDirection, context: flow.peakWindow ? deci(`Pico entre ${flow.peakWindow.startSec} s y ${flow.peakWindow.endSec} s (${flow.peakWindow.count})`) : 'Sin pico concentrado'},
      {label: 'Ritmo y ráfagas', value: `CV ${flow.congestionIndex}`, context: flow.congestionIndex >= 0.6 ? 'Actividad por ráfagas / congestión' : 'Flujo relativamente estable'},
      {label: 'Calidad de captura', value: flow.captureGrade, context: focus?.captureQuality?.note ?? 'Referencia visual local'},
    );
  }
  const focusTraj = focus?.trajectories[0];
  if (focusTraj) {
    const pend = focusTraj.pendulum ?? analyzePendulum(focusTraj.points);
    const ramp = focusTraj.ramp ?? analyzeRamp(focusTraj.points);
    if (pend.valid && pend.periodZeroCross > 0) {
      keyMetrics.push({label: 'Período oscilatorio', value: deci(`${pend.periodZeroCross.toFixed(2)} s`), context: deci(`${pend.cycles} ciclos (${pend.frequencyHz.toFixed(2)} Hz)`)});
    } else if (ramp.valid && ramp.speedRobust > 0) {
      const unitLbl = ramp.unit === 'm' ? 'm/s' : 'u/s';
      keyMetrics.push({label: 'Velocidad medida', value: deci(`${ramp.speedRobust.toFixed(2)} ${unitLbl}`), context: `${focus!.trajectories.length} trayectorias (${ramp.driftedBeforeEnd ? 'con desvío final' : 'trayectoria estable'})`});
    }
  }
  keyMetrics.push({label: 'Cobertura del dossier', value: `${targetSessions.length} ses. · ${graph.summary.edges} vínculos`, context: deci(`${totalObjs} elementos, ${totalAnoms} anomalías en ${totalDur.toFixed(1)} s`)});

  const timelineHighlights: IntelligenceBriefing['timelineHighlights'] = [];
  const anomalies: IntelligenceBriefing['anomalies'] = [];
  const evidence: EvidenceRef[] = [];

  for (const s of [...targetSessions].reverse().slice(0, 4)) {
    for (const ev of s.events) {
      if (timelineHighlights.length < 8 && (ev.severity !== 'info' || s.id === focus?.id)) {
        timelineHighlights.push({
          sessionId: s.id,
          sessionTitle: s.title,
          atSec: ev.atSec,
          title: ev.title,
          detail: ev.detail,
          severity: ev.severity,
        });
        evidence.push({sessionId: s.id, sessionTitle: s.title, atSec: ev.atSec, note: `${ev.title}: ${ev.detail}`});
      }
      if (ev.severity === 'anomaly' && anomalies.length < 5) {
        anomalies.push({title: ev.title, explanation: ev.detail, sessionId: s.id, sessionTitle: s.title, atSec: ev.atSec});
      }
    }
  }

  // Observaciones provisionales de la grabación enfocada: se listan marcadas como tales (el informe local no las confirma).
  for (const o of (focus?.provisional ?? []).filter(o => o.kind === 'concepto').sort((a, b) => b.support - a.support).slice(0, 3)) {
    if (timelineHighlights.length >= 10 || !focus) break;
    timelineHighlights.push({
      sessionId: focus.id,
      sessionTitle: focus.title,
      atSec: o.startSec,
      title: `${o.text} (provisional)`,
      detail: deci(`Anotado en directo entre ${o.startSec.toFixed(0)} s y ${o.endSec.toFixed(0)} s, con ${o.support} muestras locales. Sin confirmar.`),
      severity: 'info',
    });
  }

  if (cp.found && targetSessions[cp.index]) {
    const pivot = targetSessions[cp.index]!;
    anomalies.unshift({
      title: `Cambio de régimen en «${pivot.sceneTag}»`,
      explanation: deci(`La media de elementos pasó de ${cp.beforeMean.toFixed(1)} a ${cp.afterMean.toFixed(1)} a partir de «${pivot.title}».`),
      sessionId: pivot.id,
      sessionTitle: pivot.title,
      atSec: pivot.events[0]?.atSec,
    });
    evidence.unshift({sessionId: pivot.id, sessionTitle: pivot.title, atSec: pivot.events[0]?.atSec, note: deci(`Cambio de régimen: ${cp.beforeMean.toFixed(1)} → ${cp.afterMean.toFixed(1)}`)});
  }

  const causalHypotheses: IntelligenceBriefing['causalHypotheses'] = [];
  for (const h of hypotheses.filter(x => !x.deleted).slice(0, 3)) {
    causalHypotheses.push({title: h.title, statement: h.statement, status: h.status === 'supported' ? 'principal' : 'por_comprobar'});
  }
  if (corrs.length) {
    const top = corrs[0]!;
    causalHypotheses.push({
      title: `Correlación con ${top.column}`,
      statement: deci(`«${top.column}» (${top.sourceName}) correlaciona con r=${top.r.toFixed(2)} (n=${top.n}) con «${top.metric}». Conviene contrastar si es causa directa o factor concurrente.`),
      status: 'principal',
    });
  }
  if (!causalHypotheses.length && flow) {
    causalHypotheses.push({
      title: flow.congestionIndex >= 0.6 ? 'Flujo intermitente por ráfagas' : 'Actividad continua estable',
      statement: flow.congestionIndex >= 0.6
        ? `La actividad se concentra en ventanas puntuales (CV ${flow.congestionIndex}); puede deberse a semáforos, retenciones o cambios de paso.`
        : `La cadencia se mantiene uniforme (CV ${flow.congestionIndex}, ${flow.flowRatePerMin}/min) sin rupturas marcadas.`,
      status: 'por_comprobar',
    });
    causalHypotheses.push({
      title: 'Hipótesis rival: variación de captura o iluminación',
      statement: `Calidad de captura «${flow.captureGrade}»: si hubo sombras rápidas o sacudidas, parte de la variabilidad podría ser óptica y no del flujo real.`,
      status: 'rival',
    });
  }

  const executiveSummary = focus && flow
    ? deci(`Análisis de «${focus.title}» (${flow.durationSec} s, escena «${focus.sceneTag}»): ${flow.totalElements === 1 ? 'se registró 1 elemento' : `se registraron ${flow.totalElements} elementos`} (${flow.flowRatePerMin}/min) con flujo ${flow.dominantDirection} y ${focus.summary.anomalyCount} anomalía(s). ${flow.peakWindow ? `El tramo de mayor actividad ocurrió entre ${flow.peakWindow.startSec} s y ${flow.peakWindow.endSec} s.` : ''} ${cp.found && targetSessions[cp.index] ? `En el histórico de la escena destaca un cambio de régimen desde «${targetSessions[cp.index]!.title}» (${cp.beforeMean.toFixed(1)} → ${cp.afterMean.toFixed(1)}).` : ''}`.trim())
    : 'Todavía no hay sesiones grabadas o importadas. Importa un vídeo o graba una observación para generar un informe completo.';

  const situationPicture = focus && flow
    ? deci(`${flow.privacyMode === 'aggregate' ? 'Modo privado: solo recuentos, sin guardar a nadie por separado. ' : ''}${flow.speedUnit === 'u/s'
      ? `Los objetos se movieron a ${flow.meanSpeed} anchos de imagen por segundo de media (máximo ${flow.peakSpeed}); sin una medida de referencia no se puede pasar a km/h.`
      : `Velocidad media ${flow.meanSpeed} ${flow.speedUnit} (máximo ${flow.peakSpeed}).`} Cada objeto estuvo a la vista ${flow.meanDwellSec} s de media${flow.stopsCount ? ` y hubo ${flow.stopsCount} ${flow.stopsCount === 1 ? 'parada' : 'paradas'}` : ''}.`)
    : 'Sin datos activos.';

  const recommendedActions: string[] = [];
  if (focus && !focus.calibrated) {
    recommendedActions.push('Para saber velocidades reales (km/h), mide antes algo de tamaño conocido en la escena con «Medir».');
  }
  if (focus && focus.zones.length === 0) {
    recommendedActions.push('Dibuja una línea de cruce o zona de interés y pulsa «Re-analizar» para medir caudales y tiempos de paso exactos sin grabar de nuevo.');
  }
  recommendedActions.push('Si quieres que alguien mire de verdad las imágenes, pide el informe a Mistral: describe lo que se ve y lo contrasta con estas cifras.');

  return {
    id: `brf:${Date.now().toString(36)}`,
    createdAt: Date.now(),
    source: 'local',
    keyframesAttached: 0,
    sessionId: focus?.id,
    ...(focus?.videoScan ? localVideoSections(focus.videoScan) : {}),
    title,
    executiveSummary,
    situationPicture,
    keyMetrics: keyMetrics.slice(0, 6),
    timelineHighlights,
    anomalies,
    causalHypotheses: causalHypotheses.slice(0, 4),
    recommendedActions: recommendedActions.slice(0, 4),
    flowSummary: flow,
    confidence: targetSessions.length >= 3 ? 'alta' : targetSessions.length >= 1 ? 'media' : 'baja',
    uncertainty: focus?.captureQuality?.grade === 'baja'
      ? `Calidad de captura baja (${focus.captureQuality.note}); conviene repetir con cámara fija antes de extraer conclusiones causales fuertes.`
      : 'Hecho en el dispositivo con medidas de la grabación. No mira el contenido de las imágenes, así que las causas que propone son solo posibles.',
    evidence: evidence.slice(0, 8),
  };
}

/** Recoge hasta 2 fotogramas JPEG limpios (sin EXIF/ICC/comentarios) de eventos relevantes, respetando siempre privacyMode='aggregate'. */
export function selectCleanKeyframes(session: SessionRecord | null | undefined, allowImages: boolean): string[] {
  if (!allowImages || !session || session.privacyMode === 'aggregate') return [];
  const thumbs = session.events
    .map(ev => ev.thumb)
    .filter((t): t is string => typeof t === 'string' && t.startsWith('data:image/jpeg;base64,'));
  if (!thumbs.length) return [];
  const picked = thumbs.length === 1 ? [thumbs[0]!] : [thumbs[0]!, thumbs[thumbs.length - 1]!];
  return picked.map(cleanJpegSegments);
}

export type BriefingCaller = (
  question: string,
  context: unknown,
  images?: string[],
) => Promise<BriefingResponse>;

/** Genera un Informe de Inteligencia con Mistral Large 4 (frontera) fusionando métricas locales + hasta 2 fotogramas limpios. */
export async function generateFrontierBriefing(
  opts: {
    sessions: SessionRecord[];
    sources: DataSourceRecord[];
    rules: WatchRule[];
    hypotheses: HypothesisRecord[];
    focusSessionId?: string | null;
    customFocus?: string;
    includeKeyframes?: boolean;
    /** Fotogramas JPEG extraídos del vídeo grabado (nítidos y realzados si había poca luz); sustituyen a las miniaturas. */
    keyframes?: string[];
    /** Hojas de contacto del vídeo (mosaicos JPEG con la marca de tiempo impresa en cada viñeta), hasta 3. */
    contactSheets?: string[];
    /** Revisión temporal exhaustiva por tramos (si existe): la síntesis parte de ella y declara su cobertura real. */
    review?: import('./review.ts').ReviewState;
  },
  caller?: BriefingCaller,
): Promise<IntelligenceBriefing> {
  const remoteCaller: BriefingCaller = caller ?? (await import('../cloud/client.ts')).generateBriefingRemote;
  const local = buildLocalBriefing(opts.sessions, opts.sources, opts.rules, opts.hypotheses, opts.focusSessionId);
  const active = opts.sessions.filter(s => !s.deleted);
  const focus = opts.focusSessionId ? active.find(s => s.id === opts.focusSessionId) ?? active.at(-1) : active.at(-1);
  const allowImages = opts.includeKeyframes !== false && Boolean(focus) && focus!.privacyMode !== 'aggregate';
  const fromVideo = allowImages && opts.keyframes?.length ? opts.keyframes.slice(0, 2).map(cleanJpegSegments) : [];
  const sheets = allowImages && opts.contactSheets?.length ? opts.contactSheets.slice(0, 3).map(cleanJpegSegments) : [];
  const frames = fromVideo.length ? fromVideo : selectCleanKeyframes(focus, opts.includeKeyframes !== false);
  const images = [...sheets, ...frames].slice(0, 5);
  const scan = focus?.privacyMode !== 'aggregate' ? focus?.videoScan : undefined;

  const contextPayload = {
    informe_local_base: {
      titulo: local.title,
      resumen: local.executiveSummary,
      situacion: local.situationPicture,
      metricas: local.keyMetrics,
      flujo: local.flowSummary ?? null,
      hitos: local.timelineHighlights,
      anomalias: local.anomalies,
      hipotesis: local.causalHypotheses,
    },
    sesiones_disponibles: active.slice(-8).map(s => ({
      session_id: s.id,
      titulo: s.title,
      ...(s.id.startsWith('demo-') ? {ejemplo: true} : {}),
      escena: s.sceneTag,
      modo: s.mode,
      privacidad: s.privacyMode ?? 'standard',
      duracion_s: s.durationSec,
      elementos: s.summary.objectCount,
      anomalias: s.summary.anomalyCount,
      calidad: s.captureQuality ?? null,
      zonas: s.zones.map(z => z.name),
      eventos: s.events.slice(0, 10).map(e => ({at_sec: e.atSec, tipo: e.kind, titulo: e.title, detalle: e.detail, severidad: e.severity})),
    })),
    fuentes_csv: opts.sources.filter(s => !s.deleted).map(s => ({nombre: s.name, filas: s.rows.length, columnas: s.columns})),
    reglas_activas: opts.rules.filter(r => !r.deleted && r.enabled).map(r => r.name),
    sesion_principal: focus ? {session_id: focus.id, titulo: focus.title, duracion_s: focus.durationSec} : null,
    cronologia_video: scan ? (await import('./videoscan.ts')).scanForModel(scan) : null,
    // Lo que el motor local anotó durante la grabación. Son PROVISIONALES: el informe debe confirmarlas o descartarlas
    // con lo que se ve en las imágenes, nunca darlas por ciertas.
    observaciones_provisionales: focus?.provisional?.slice(0, 8).map(o => ({
      texto: o.text, desde_s: o.startSec, hasta_s: o.endSec, apoyo: `${o.support} muestras`, estado: 'provisional',
    })) ?? [],
    // Presencia humana: solo estadística agregada y anónima por tramos (sin imágenes, posiciones ni identidades).
    presencia_humana_agregada: focus?.people?.length ? {
      nota: 'Estimación local del detector; cuenta de menos en multitudes y oclusiones (error medio ≈ 1 persona por imagen).',
      resumen: (await import('../perception/people.ts')).summarizePeople(focus.people),
      tramos: focus.people.slice(0, 60).map(b => ({desde_s: b.startSec, hasta_s: b.endSec, media: b.mean, max: b.max, densidad: b.density})),
    } : null,
    revision_temporal: opts.review ? {
      instrucciones_sintesis: 'Mistral ya revisó la grabación tramo a tramo con memoria. Integra todos los tramos en una visión de conjunto: qué aparece, qué cambia y cuándo, qué aparece y desaparece, relaciones espaciales, movimiento, patrones, anomalías, qué no detectó el sistema local, hipótesis plausibles y qué no puede demostrarse. Cada afirmación con su intervalo. Declara en "uncertainty" el porcentaje de cobertura y los intervalos sin evidencia: no afirmes nada de ellos.',
      ...(await import('./review.ts')).reviewDigest(opts.review),
    } : null,
    hojas_de_contacto: sheets.length,
    fotogramas_adjuntos: frames.length,
    orden_imagenes: [
      ...sheets.map((_, i) => `imagen ${i + 1}: hoja de contacto ${i + 1} (viñetas en orden de lectura con su segundo impreso)`),
      ...frames.map((_, i) => `imagen ${sheets.length + i + 1}: fotograma clave`),
    ],
    origen_fotogramas: fromVideo.length ? 'vídeo grabado en el dispositivo (realzado si había poca luz)' : frames.length ? 'miniaturas de eventos' : 'ninguno',
  };

  const reviewNote = opts.review ? 'Integra la revisión por tramos («revision_temporal») siguiendo sus «instrucciones_sintesis». ' : '';
  const question = (opts.customFocus?.trim() ? reviewNote + opts.customFocus.trim() : '')
    || (focus
      ? `${reviewNote}Elabora un informe de inteligencia exhaustivo y verificable sobre «${focus.title}» (escena «${focus.sceneTag}»). ${sheets.length ? 'Mira las hojas de contacto: describe lo que se ve, divide la grabación en capítulos y haz inventario de objetos con su segundo, contrastándolo con la cronología local. ' : ''}${focus.provisional?.length ? 'Confirma o descarta, con el segundo y la imagen que lo prueban, cada observación provisional anotada durante la grabación. ' : ''}Incluye dinámica observada, anomalías citadas al segundo exacto, hipótesis rivales, lagunas de datos y acciones concretas.`
      : 'Elabora un informe de inteligencia ejecutivo y verificable del conjunto de sesiones disponibles.');

  const res = await remoteCaller(question, contextPayload, images.length ? images : undefined);
  const a: BriefingAnswer = res.answer;

  const byId = new Map(active.map(s => [s.id, s]));
  const parseSec = (raw: string, maxDur: number): number | undefined => {
    const n = Number(String(raw ?? '').replace(',', '.').replace(/[^\d.-]/g, ''));
    if (!Number.isFinite(n) || n < 0 || n > maxDur + 0.05) return undefined;
    return Number(Math.min(maxDur, n).toFixed(2));
  };

  // Una sesión citada que no existe se descarta (antes se atribuía en silencio a la sesión enfocada).
  let discardedCitations = 0;
  const resolve = (id: string) => {
    const s = byId.get(id) ?? (active.length === 1 ? focus : undefined);
    if (!s) discardedCitations++;
    return s;
  };
  const timelineHighlights: IntelligenceBriefing['timelineHighlights'] = [];
  const evidence: EvidenceRef[] = [];
  for (const h of a.timeline_highlights) {
    const s = resolve(h.session_id);
    if (!s) continue;
    const atSec = parseSec(h.at_sec, s.durationSec);
    timelineHighlights.push({sessionId: s.id, sessionTitle: s.title, atSec, title: h.title, detail: h.detail, severity: h.severity});
    evidence.push({sessionId: s.id, sessionTitle: s.title, atSec, note: `${h.title}: ${h.detail}`});
  }

  const anomalies: IntelligenceBriefing['anomalies'] = [];
  for (const an of a.anomalies) {
    const s = resolve(an.session_id);
    if (!s) continue;
    const atSec = parseSec(an.at_sec, s.durationSec);
    anomalies.push({title: an.title, explanation: an.explanation, sessionId: s.id, sessionTitle: s.title, atSec});
    evidence.push({sessionId: s.id, sessionTitle: s.title, atSec, note: `${an.title}: ${an.explanation}`});
  }

  // Verificación de cifras: resumen, panorama y métricas deben salir de los datos enviados; las métricas inventadas se retiran.
  const known = collectKnownNumbers(contextPayload);
  const audit = auditNumbers([a.executive_summary, a.situation_picture, ...a.key_metrics.map(m => `${m.value} ${m.context}`)], known, question);
  const badRaw = new Set(audit.unsupported);
  const metricHasBad = (m: {value: string; context: string}) => auditNumbers([`${m.value} ${m.context}`], known, question).unsupported.some(n => badRaw.has(n));
  const keptMetrics = a.key_metrics.filter(m => !metricHasBad(m));
  const droppedMetrics = a.key_metrics.length - keptMetrics.length;
  const report = buildVerificationReport(audit, timelineHighlights.length + anomalies.length, discardedCitations);
  const verificationNote = audit.unsupported.length
    ? ` Cifras del informe sin respaldo en tus datos: ${audit.unsupported.slice(0, 5).join(', ')}${droppedMetrics ? ` (se retiraron ${droppedMetrics} métrica(s))` : ''}.`
    : '';

  const focusDur = focus?.durationSec ?? Math.max(0, ...active.map(x => x.durationSec));
  const chapters = (a.chapters ?? []).map(c => ({startSec: parseSec(c.start_sec, focusDur), endSec: parseSec(c.end_sec, focusDur), title: c.title, summary: c.summary}))
    .filter(c => c.title.trim());
  const objectInventory = (a.object_inventory ?? []).map(o => ({name: o.name, firstSec: parseSec(o.first_sec, focusDur), lastSec: parseSec(o.last_sec, focusDur), presence: o.presence, note: o.note}))
    .filter(o => o.name.trim());
  const visualObservations = (a.visual_observations ?? []).map(v => ({atSec: parseSec(v.at_sec, focusDur), observation: v.observation, source: v.source}))
    .filter(v => v.observation.trim());
  if (focus) for (const v of visualObservations) if (v.atSec !== undefined) evidence.push({sessionId: focus.id, sessionTitle: focus.title, atSec: v.atSec, note: v.observation});
  // Afirmaciones: el intervalo debe caer en la grabación y las cifras deben constar en los datos; si no, se marcan sin
  // comprobar y un «confirmado» se rebaja a «inferencia» (AXIOM no da por confirmado lo que no puede respaldar).
  const claims = (a.claims ?? []).filter(c => c.statement.trim()).map(c => {
    const startSec = parseSec(c.start_sec, focusDur);
    const endSec = parseSec(c.end_sec, focusDur);
    const numbersOk = auditNumbers([c.statement], known, question).unsupported.length === 0;
    const checked = startSec !== undefined && numbersOk && (endSec === undefined || endSec >= startSec);
    const kind = c.kind === 'confirmado' && !checked ? 'inferencia' as const : c.kind;
    return {statement: c.statement, kind, startSec, endSec, evidence: c.evidence, checked};
  });
  const provisionalReview = (a.provisional_review ?? []).filter(r => r.text.trim())
    .map(r => ({text: r.text, verdict: r.verdict, atSec: parseSec(r.at_sec, focusDur), reason: r.reason}));

  return {
    id: `brf:${Date.now().toString(36)}`,
    createdAt: Date.now(),
    source: 'mistral_frontier',
    sessionId: focus?.id,
    contactSheets: sheets.length,
    sceneDescription: a.scene_description?.trim() || undefined,
    chapters,
    objectInventory,
    visualObservations,
    claims: claims.length ? claims : undefined,
    provisionalReview: provisionalReview.length ? provisionalReview : undefined,
    dataGaps: (a.data_gaps ?? []).filter(x => x.trim()),
    model: res.model,
    costMicroUsd: res.cost,
    cached: res.cached,
    keyframesAttached: frames.length,
    title: a.title || local.title,
    executiveSummary: a.executive_summary || local.executiveSummary,
    situationPicture: a.situation_picture || local.situationPicture,
    keyMetrics: keptMetrics.length ? keptMetrics : local.keyMetrics,
    timelineHighlights: timelineHighlights.length ? timelineHighlights : local.timelineHighlights,
    anomalies: anomalies.length ? anomalies : local.anomalies,
    causalHypotheses: a.causal_hypotheses.length ? a.causal_hypotheses : local.causalHypotheses,
    recommendedActions: a.recommended_actions.length ? a.recommended_actions : local.recommendedActions,
    flowSummary: local.flowSummary,
    confidence: a.confidence,
    uncertainty: (a.uncertainty || local.uncertainty) + verificationNote,
    refusal: a.refusal || undefined,
    evidence: evidence.length ? evidence.slice(0, 16) : local.evidence,
    verification: {score: report.score, label: report.label, unsupported: report.unsupported, droppedMetrics, discardedCitations},
    keyframeSource: fromVideo.length ? 'video' : images.length ? 'eventos' : undefined,
    ...(opts.review ? {coverage: (await import('./review.ts')).coverageOf(opts.review)} : {}),
  };
}

/** Nombres legibles del tipo epistémico y del veredicto. */
export const CLAIM_LABEL: Record<import('../cloud/client.ts').ClaimKind, string> = {
  observacion: 'Observación', inferencia: 'Inferencia', hipotesis: 'Hipótesis', prediccion: 'Predicción', confirmado: 'Confirmado',
};
export const VERDICT_LABEL = {confirmada: 'Confirmada', descartada: 'Descartada', sin_datos: 'Sin datos'} as const;

/** Intervalo legible («4–9 s», «12 s» o «sin intervalo»). */
export function intervalText(start?: number, end?: number): string {
  if (start === undefined) return 'sin intervalo';
  return end !== undefined && end !== start ? deci(`${start}–${end} s`) : deci(`${start} s`);
}

/** Exporta el informe en Markdown limpio listo para compartir o archivar. */
export function exportBriefingMarkdown(b: IntelligenceBriefing): string {
  const lines = [
    `# ${b.title}`,
    '',
    `- **Generado:** ${new Date(b.createdAt).toLocaleString('es')}`,
    `- **Motor:** ${b.source === 'mistral_frontier' ? `${b.model ?? 'Mistral'}` : 'En el dispositivo'}`,
    `- **Confianza:** ${b.confidence}`,
    ...(b.keyframesAttached > 0 ? [`- **Fotogramas clave analizados:** ${b.keyframesAttached}`] : []),
    '',
    '## Resumen ejecutivo',
    b.executiveSummary,
    '',
    '## Panorama de situación',
    b.situationPicture,
    '',
    ...(b.sceneDescription ? ['## Lo que se ve', b.sceneDescription, ''] : []),
    ...(b.chapters?.length ? ['## Capítulos', ...b.chapters.map(c => `- **${c.startSec ?? '?'}–${c.endSec ?? '?'} s · ${c.title}:** ${c.summary}`), ''] : []),
    ...(b.objectInventory?.length ? ['## Objetos en la grabación', ...b.objectInventory.map(o => `- **${o.name}** (${o.firstSec ?? '?'}–${o.lastSec ?? '?'} s): ${[o.presence, o.note].filter(Boolean).join(' · ')}`), ''] : []),
    ...(b.visualObservations?.length ? ['## Observaciones visuales', ...b.visualObservations.map(v => `- **${v.atSec ?? '?'} s** (${v.source}): ${v.observation}`), ''] : []),
    ...(b.claims?.length ? ['## Afirmaciones y su respaldo', ...b.claims.map(c => `- **${CLAIM_LABEL[c.kind]} · ${intervalText(c.startSec, c.endSec)}:** ${c.statement} _(evidencia: ${c.evidence || '—'}${c.checked ? '' : '; sin comprobar localmente'})_`), ''] : []),
    ...(b.provisionalReview?.length ? ['## Revisión de lo anotado en directo', ...b.provisionalReview.map(r => `- **${VERDICT_LABEL[r.verdict]}** · ${r.text} (${intervalText(r.atSec)}): ${r.reason}`), ''] : []),
    '## Métricas clave',
    ...b.keyMetrics.map(m => `- **${m.label}:** ${m.value} — ${m.context}`),
    '',
    '## Hitos temporales citables',
    ...(b.timelineHighlights.length
      ? b.timelineHighlights.map(h => `- **[${h.sessionTitle}${h.atSec !== undefined ? ` · ${h.atSec} s` : ''}] ${h.title}:** ${h.detail}`)
      : ['- Sin hitos registrados.']),
    '',
    '## Anomalías',
    ...(b.anomalies.length
      ? b.anomalies.map(a => `- **${a.title}** (${a.sessionTitle}${a.atSec !== undefined ? ` · ${a.atSec} s` : ''}): ${a.explanation}`)
      : ['- No se detectaron anomalías destacadas.']),
    '',
    '## Hipótesis rivales',
    ...b.causalHypotheses.map(h => `- **[${h.status}] ${h.title}:** ${h.statement}`),
    '',
    '## Próximos pasos recomendados',
    ...b.recommendedActions.map((act, i) => `${i + 1}. ${act}`),
    '',
    ...(b.dataGaps?.length ? ['## Qué falta para concluir', ...b.dataGaps.map(g => `- ${g}`), ''] : []),
    '## Incertidumbre y límites',
    b.uncertainty,
    '',
  ];
  return lines.join('\n');
}

const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/** Exporta un documento HTML independiente con tipografía Apple claro listo para imprimir o guardar como PDF desde Safari. */
export function exportBriefingHtml(b: IntelligenceBriefing): string {
  return `<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>${esc(b.title)} · AXIOM</title>
<style>
  body { font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif; background: #f5f5f7; color: #1d1d1f; margin: 0; padding: 32px 20px; line-height: 1.55; }
  main { max-width: 820px; margin: 0 auto; background: #fff; border-radius: 22px; padding: 36px; box-shadow: 0 12px 36px rgba(0,0,0,0.06); }
  h1 { font-size: 28px; letter-spacing: -0.025em; margin: 0 0 8px; }
  .meta { color: #6e6e73; font-size: 13px; margin-bottom: 24px; }
  h2 { font-size: 15px; text-transform: uppercase; letter-spacing: 0.06em; color: #6e6e73; margin: 28px 0 10px; border-top: 1px solid #e5e5ea; padding-top: 16px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
  .kpi { background: #f5f5f7; border-radius: 14px; padding: 14px; }
  .kpi b { display: block; font-size: 20px; color: #0071e3; }
  .kpi small { color: #6e6e73; font-size: 12px; }
  ul { padding-left: 18px; }
  li { margin-bottom: 6px; }
  .note { background: #f5f5f7; border-left: 3px solid #0071e3; padding: 12px 16px; border-radius: 10px; font-size: 14px; }
  @media print { body { background: #fff; padding: 0; } main { box-shadow: none; padding: 0; } }
</style>
</head>
<body>
<main>
  <h1>${esc(b.title)}</h1>
  <div class="meta">AXIOM · ${esc(new Date(b.createdAt).toLocaleString('es'))} · Motor: ${esc(b.source === 'mistral_frontier' ? `${b.model ?? 'Mistral Large 4'}` : 'Local')} · Confianza: ${esc(b.confidence)}</div>
  <p style="font-size:17px;font-weight:500">${esc(b.executiveSummary)}</p>
  <p style="color:#424245">${esc(b.situationPicture)}</p>
  ${b.sceneDescription ? `<h2>Lo que se ve</h2><p>${esc(b.sceneDescription)}</p>` : ''}
  ${b.chapters?.length ? `<h2>Capítulos</h2><ul>${b.chapters.map(c => `<li><strong>${c.startSec ?? '?'}–${c.endSec ?? '?'} s · ${esc(c.title)}:</strong> ${esc(c.summary)}</li>`).join('')}</ul>` : ''}
  ${b.objectInventory?.length ? `<h2>Objetos en la grabación</h2><ul>${b.objectInventory.map(o => `<li><strong>${esc(o.name)}</strong> (${o.firstSec ?? '?'}–${o.lastSec ?? '?'} s): ${esc([o.presence, o.note].filter(Boolean).join(' · '))}</li>`).join('')}</ul>` : ''}
  ${b.visualObservations?.length ? `<h2>Observaciones visuales</h2><ul>${b.visualObservations.map(v => `<li><strong>${v.atSec ?? '?'} s</strong> (${esc(v.source)}): ${esc(v.observation)}</li>`).join('')}</ul>` : ''}
  ${b.claims?.length ? `<h2>Afirmaciones y su respaldo</h2><ul>${b.claims.map(c => `<li><strong>${CLAIM_LABEL[c.kind]} · ${esc(intervalText(c.startSec, c.endSec))}:</strong> ${esc(c.statement)} <em>(evidencia: ${esc(c.evidence || '—')}${c.checked ? '' : '; sin comprobar localmente'})</em></li>`).join('')}</ul>` : ''}
  ${b.provisionalReview?.length ? `<h2>Revisión de lo anotado en directo</h2><ul>${b.provisionalReview.map(r => `<li><strong>${VERDICT_LABEL[r.verdict]}</strong> · ${esc(r.text)} (${esc(intervalText(r.atSec))}): ${esc(r.reason)}</li>`).join('')}</ul>` : ''}
  <h2>Métricas clave</h2>
  <div class="grid">${b.keyMetrics.map(m => `<div class="kpi"><small>${esc(m.label)}</small><b>${esc(m.value)}</b><small>${esc(m.context)}</small></div>`).join('')}</div>
  <h2>Hitos temporales</h2>
  <ul>${b.timelineHighlights.map(h => `<li><strong>${esc(h.sessionTitle)}${h.atSec !== undefined ? ` (${h.atSec} s)` : ''} · ${esc(h.title)}:</strong> ${esc(h.detail)}</li>`).join('') || '<li>Sin hitos destacados.</li>'}</ul>
  <h2>Anomalías detectadas</h2>
  <ul>${b.anomalies.map(a => `<li><strong>${esc(a.title)}</strong> (${esc(a.sessionTitle)}${a.atSec !== undefined ? ` · ${a.atSec} s` : ''}): ${esc(a.explanation)}</li>`).join('') || '<li>Sin anomalías.</li>'}</ul>
  <h2>Hipótesis rivales</h2>
  <ul>${b.causalHypotheses.map(h => `<li><strong>[${esc(h.status)}] ${esc(h.title)}:</strong> ${esc(h.statement)}</li>`).join('')}</ul>
  <h2>Próximos pasos</h2>
  <ul>${b.recommendedActions.map(a => `<li>${esc(a)}</li>`).join('')}</ul>
  ${b.dataGaps?.length ? `<h2>Qué falta para concluir</h2><ul>${b.dataGaps.map(g => `<li>${esc(g)}</li>`).join('')}</ul>` : ''}
  <h2>Incertidumbre</h2>
  <div class="note">${esc(b.uncertainty)}</div>
</main>
</body>
</html>`;
}
