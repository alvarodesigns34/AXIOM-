// Investigador retroactivo local (0 USD) basado en el catálogo de 14 herramientas componibles (tools.ts).
// Planifica dinámicamente qué herramientas ejecutar para preguntas previstas e imprevistas,
// detecta escenas inexistentes sin inventar respuestas, contrasta causas rivales y declara la incertidumbre.
import type {DataSourceRecord, EvidenceRef, HypothesisRecord, InvestigationResult, SessionRecord, WatchRule} from './types.ts';
import {analyzeRamp} from '../lab/physics.ts';
import {sessionPrimaryMetric} from './sources.ts';
import {runTool, verifyEvidenceRef, type MetricKey, type ToolContext, type ToolName, type ToolOutput} from './tools.ts';
import {num} from './es.ts';

const norm = (s: string) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').trim();

const SCENE_STOPWORDS = new Set([
  'esta', 'este', 'esa', 'ese', 'otra', 'otro', 'misma', 'mismo', 'ultima', 'ultimo',
  'actual', 'general', 'todas', 'todos', 'cualquier', 'una', 'uno', 'las', 'los', 'del',
  'de', 'la', 'el', 'con', 'sin', 'por', 'para', 'que', 'donde', 'cuando', 'como', 'mas',
  'menos', 'sesion', 'sesiones', 'escena', 'escenas', 'cambio', 'cambios', 'recuento',
  'luz', 'encuadre', 'inclinacion', 'velocidad', 'final', 'inicio', 'tramo', 'datos',
]);

/**
 * Deduce si la pregunta apunta a una etiqueta de escena concreta.
 * Primero busca coincidencias con escenas existentes; si no coincide pero el usuario nombra
 * explícitamente una escena («en la escena cocina», «escena garaje», «en el laboratorio-b»),
 * devuelve ese nombre literal para que las herramientas reporten `missingData` en lugar de
 * sustituirlo en silencio por sesiones de otra escena.
 */
export function detectSceneTag(q: string, sessions: SessionRecord[]): string | undefined {
  const tags = [...new Set(sessions.filter(s => !s.deleted).map(s => s.sceneTag))];
  for (const t of tags) {
    const nt = norm(t);
    if (nt.length >= 3 && q.includes(nt)) return t;
    const base = nt.split('-')[0];
    if (base && base.length >= 4 && q.includes(base)) return t;
  }

  // Patrones explícitos de escena nombrada (incluso si aún no existe en la memoria)
  const explicitPatterns = [
    /(?:escena|zona de|entorno)\s+[«"']?([a-z0-9][a-z0-9_-]{2,32})[»"']?/,
    /(?:en la escena|de la escena|sobre la escena)\s+[«"']?([a-z0-9][a-z0-9_-]{2,32})[»"']?/,
    /(?:en el|en la)\s+(cocina|garaje|salon|jardin|taller|patio|entrada|pasillo|oficina|almacen|trastero|calle-[a-z0-9_-]+|laboratorio-[a-z0-9_-]+)/,
  ];
  for (const re of explicitPatterns) {
    const m = q.match(re);
    const candidate = m?.[1]?.trim();
    if (candidate && candidate.length >= 3 && !SCENE_STOPWORDS.has(candidate)) {
      return candidate;
    }
  }
  return undefined;
}

/** Deduce qué métrica interesa más a la pregunta para herramientas de series temporales. */
function detectMetric(q: string): MetricKey | undefined {
  if (/recuento|cuenta|contar|objetos|cantidad|flujo|paso/.test(q)) return 'objectCount';
  if (/velocidad|rapido|lento|aceler/.test(q)) return 'speed';
  if (/tarda|tiempo|transito|cruc|duracion/.test(q)) return 'transit_time';
  if (/desvi|recto|lateral|torc/.test(q)) return 'lateral_drift';
  if (/pendul|oscil|periodo|frecuen/.test(q)) return 'period';
  if (/anomal|fall|error|raro/.test(q)) return 'anomalyCount';
  if (/luz|cambio|escena|ruido/.test(q)) return 'changeScore';
  return undefined;
}

/**
 * Término buscado en preguntas de localización («¿dónde aparece una bicicleta?», «¿en qué grabaciones sale el gato?»,
 * «busca playa»). Devuelve null si la pregunta no es de ese tipo.
 */
export function extractSearchTerm(question: string): string | null {
  const q = norm(question).replace(/[¿?¡!.,;:«»"]/g, ' ').replace(/\s+/g, ' ').trim();
  const verbo = '(?:aparece|aparecen|aparecio|sale|salen|salio|hay|habia|se ve|se ven|se vio|vi|veo|esta|estan|estaba|estaban)';
  const articulo = '(?:(?:el|la|los|las|un|una|unos|unas|algun|alguna)\\s+)?';
  const cola = '(?:\\s+(?:en (?:mis |las |todas las )?(?:grabaciones|videos|sesiones)|alguna vez))?$';
  // «¿dónde/cuándo …?» exige un verbo de aparición; «busca …» y «¿en qué grabaciones …?» no.
  const m = q.match(new RegExp(`^(?:en )?(?:donde|cuando)\\s+${verbo}\\s+${articulo}(.{2,40}?)${cola}`))
    ?? q.match(new RegExp(`^(?:en que (?:grabacion|grabaciones|sesion|sesiones|momento|momentos|video|videos)|busca|buscar|encuentra|encontrar)\\s+(?:${verbo}\\s+)?${articulo}(.{2,40}?)${cola}`));
  const term = m?.[1]?.trim();
  if (!term || /^(que|quien|quienes|cuanto|cuantos|cuantas)\b/.test(term)) return null;
  return term;
}

/** Planifica qué herramientas componibles ejecutar según la pregunta del usuario. */
export function planLocalTools(question: string, ctx: ToolContext): {name: ToolName; args: Record<string, unknown>}[] {
  const q = norm(question);
  const sceneTag = detectSceneTag(q, ctx.sessions);
  const metric = detectMetric(q);
  const plan: {name: ToolName; args: Record<string, unknown>}[] = [];
  const push = (name: ToolName, args: Record<string, unknown> = {}) => {
    if (!plan.some(p => p.name === name)) plan.push({name, args});
  };

  // 00. Localización en todas las grabaciones: objetos del detector y conceptos de escena del vocabulario abierto.
  const term = extractSearchTerm(question);
  if (term) push('search_all_recordings', {query: term});

  // 0. Preguntas causales combinadas: ¿luz o encuadre? ¿inclinación o luz? ¿qué cambió primero?
  if (/(luz|ilumin|brillo|sombra).*(encuadre|camara|movi|sacud|angulo|inclin)|(encuadre|camara|movi|sacud).*(luz|ilumin|brillo|recuento)|desenred|causa.*rival|o cuando cambio el encuadre|al bajar la luz/.test(q)) {
    push('disentangle_causes', {sceneTag, metric: metric ?? 'objectCount'});
    push('detect_change_point', {sceneTag, metric: metric ?? 'objectCount'});
    push('correlate_sources', {sceneTag});
  }

  // 0b. Comparación directa entre dos sesiones
  if (/compara.*dos sesiones|comparar sesiones|diferencia entre.*sesion|lado a lado|primera.*ultima sesion/.test(q)) {
    push('compare_two_sessions', {sceneTag});
  }

  // 1. Preguntas de cambio de régimen / fallo de recuento / qué explica un cambio
  if (/cuando.*empez|explica.*cambio|por que.*cambi|falla.*recuento|recuento|cambio de regimen|empezo a fallar|bajo el|subio el|caer el/.test(q)) {
    push('detect_change_point', {sceneTag, metric});
    push('disentangle_causes', {sceneTag, metric: metric ?? 'objectCount'});
    push('compare_periods', {sceneTag, metric: metric ?? 'objectCount'});
    push('correlate_sources', {sceneTag});
  }

  // 2. Preguntas de distinguir dos explicaciones o qué observar después
  if (/distinguir|dos explicaciones|que observacion|experimento|comprobar|hipotesis|contrastar/.test(q)) {
    push('design_discriminating_experiment', {sceneTag});
    push('query_knowledge_graph', {query: question});
    push('detect_change_point', {sceneTag, metric});
  }

  // 3. Situaciones que se repiten / patrones recurrentes / secuencias
  if (/repite|repeti|frecuente|patron|habitual|siempre pasa|suele|secuencia/.test(q)) {
    push('find_recurring_situations', {sceneTag});
    push('query_knowledge_graph', {query: question});
  }

  // 4. Desvío lateral / rampa / velocidad / péndulo / trayectorias
  if (/desvi|lateral|torc|recto|final|rampa|velocidad|aceler|pendul|oscil|periodo|trayectoria/.test(q)) {
    push('analyze_trajectories', {sceneTag});
  }

  // 5. Correlación / CSV / inclinación / sensor / relación
  if (/correl|csv|tabla|hoja|inclin|angulo|relacion|sensor|variable|influy|depende/.test(q)) {
    push('correlate_sources', {sceneTag});
  }

  // 6. Reglas / alertas / tránsitos / cruces
  if (/regla|alerta|cruce|zona|tarda|salga de lo habitual/.test(q)) {
    push('evaluate_rule_retroactive', {sceneTag});
  }

  // 7. Orden cronológico / qué pasó / anomalías
  if (/orden|paso|ocurri|evento|anomal|raro|que cambio/.test(q)) {
    push('list_sessions', {sceneTag, limit: 8});
    if (!sceneTag && ctx.sessions.some(s => !s.deleted)) {
      const target = ctx.sessions.filter(s => !s.deleted).sort((a, b) => b.summary.anomalyCount - a.summary.anomalyCount || b.startedAt - a.startedAt)[0];
      if (target) push('inspect_session', {sessionId: target.id});
    }
  }

  // Si la pregunta era completamente imprevista, combinamos varias herramientas exploratorias
  if (plan.length === 0) {
    push('detect_change_point', {sceneTag, metric});
    push('find_recurring_situations', {sceneTag});
    push('correlate_sources', {sceneTag});
    push('query_knowledge_graph', {query: question});
    push('analyze_trajectories', {sceneTag});
  }

  return plan.slice(0, 4);
}

/** Investiga cualquier pregunta en español ejecutando herramientas componibles sobre las sesiones, fuentes, reglas e hipótesis. */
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
      answer: 'Todavía no hay sesiones grabadas para investigar. Empieza observando una escena, importa un vídeo, mide una rampa/péndulo o carga el ejemplo interactivo.',
      findings: [],
      evidence: [],
      uncertainty: 'Sin sesiones registradas no hay evidencia local que contrastar.',
      missingData: 'No hay ninguna sesión grabada en la memoria.',
      toolsUsed: [],
      nextObservation: 'Graba al menos dos sesiones de la misma escena (o importa un vídeo corto) para detectar cambios y patrones.',
      source: 'local',
    };
  }

  const ctx: ToolContext = {sessions: active, sources, rules, hypotheses};
  const plan = planLocalTools(question, ctx);
  const outputs: ToolOutput[] = plan.map(step => runTool(step.name, step.args, ctx));
  const toolsUsed = outputs.map(o => ({name: o.tool, summary: o.summary}));

  // Si todas o la herramienta principal indican que la escena solicitada no existe, lo declaramos sin inventar
  const missingOut = outputs.find(o => !o.ok && o.missingData);
  if (missingOut && outputs.every(o => !o.ok || o.evidence.length === 0)) {
    const missingScene = String(missingOut.data['missingScene'] ?? '');
    return {
      question,
      answer: missingOut.summary,
      findings: [],
      evidence: [],
      uncertainty: missingOut.uncertainty ?? 'No se encontraron sesiones que coincidan con la escena consultada.',
      missingData: missingOut.missingData,
      toolsUsed,
      nextObservation: missingScene
        ? `Crea una configuración de escena «${missingScene}» y graba al menos dos sesiones (o importa un vídeo) antes de investigar esa escena.`
        : 'Graba o importa una sesión etiquetada con la escena que quieres consultar.',
      source: 'local',
    };
  }

  // Recoger evidencias deduplicadas y verificadas estrictamente contra la duración real
  const seenEv = new Set<string>();
  const evidence: EvidenceRef[] = [];
  for (const out of outputs) {
    for (const rawEv of out.evidence) {
      const ev = verifyEvidenceRef(rawEv, active);
      if (!ev) continue;
      const key = `${ev.sessionId}|${ev.atSec ?? ''}|${ev.note.slice(0, 40)}`;
      if (seenEv.has(key)) continue;
      seenEv.add(key);
      evidence.push(ev);
    }
  }

  const findings: string[] = [];
  const uncertainties: string[] = [];
  const missingList: string[] = [];
  for (const out of outputs) {
    if (out.ok && out.summary) findings.push(out.summary);
    if (out.uncertainty) uncertainties.push(out.uncertainty);
    if (out.missingData) missingList.push(out.missingData);
  }

  const byTool = new Map<ToolName, ToolOutput>(outputs.map(o => [o.tool, o]));
  let answer = '';
  let nextObservation = 'Profundiza con Mistral Agente si quieres cruzar hipótesis más complejas o graba una sesión nueva controlando una sola variable.';
  let suggestedHypothesis: InvestigationResult['suggestedHypothesis'];

  // Caso L: localización en todas las grabaciones («¿dónde aparece …?»)
  const findOut = byTool.get('search_all_recordings');
  if (findOut?.ok && extractSearchTerm(question)) {
    answer = findOut.summary;
    const sinAnalizar = active.filter(x => x.privacyMode !== 'aggregate' && x.videoName && !x.videoScan).length;
    const conEscena = active.some(x => x.videoScan?.tagger);
    nextObservation = sinAnalizar
      ? `Hay ${sinAnalizar} grabación(es) con vídeo aún sin analizar: abre su Informe y pulsa «Analizar» para buscar también en lo que se ve.`
      : conEscena ? 'Toca una evidencia para ir al instante exacto.'
        : 'Activa el motor de alta precisión antes de analizar una grabación para buscar también por conceptos de escena (más de mil).';
  }

  // Caso 0: desenredo de causas rivales (luz vs encuadre vs inclinación)
  const disOut = byTool.get('disentangle_causes');
  if (disOut && disOut.ok && /(luz|ilumin|brillo|sombra|encuadre|camara|sacud|o cuando cambio|al bajar la luz|desenred)/.test(q)) {
    answer = disOut.summary;
    const winner = disOut.data['winner'] as string | null | undefined;
    if (winner && winner !== 'confounded') {
      suggestedHypothesis = {
        title: `Factor dominante en el cambio: ${winner}`,
        statement: disOut.summary,
      };
    }
    nextObservation = 'Graba una sesión de control dejando fija la cámara y variando solo la iluminación (o al revés) para aislar de forma definitiva ambas causas.';
  }

  // Caso 0b: comparación lado a lado de dos sesiones
  const cmp2Out = byTool.get('compare_two_sessions');
  if (!answer && cmp2Out && cmp2Out.ok) {
    answer = cmp2Out.summary;
  }

  // Caso A: desvío lateral antes del final (mantiene respuesta directa «Sí:» / «No:»)
  const trajOut = byTool.get('analyze_trajectories');
  if (!answer && trajOut && /desvi|lateral|torc|recto|final/.test(q)) {
    const ramps = (trajOut.data['ramps'] as {driftedBeforeEnd: boolean; direction: string; lateralEnd: number; unit: string}[] | undefined) ?? [];
    const drifted = ramps.filter(r => r.driftedBeforeEnd);
    if (ramps.length) {
      if (drifted.length) {
        const dir = drifted[0]!.direction;
        answer = `Sí: en ${drifted.length} de ${ramps.length} trayectorias analizadas retroactivamente el objeto se desvió hacia la ${dir} en el tramo final (último 40 % del recorrido).`;
        suggestedHypothesis = {
          title: `Desvío sistemático hacia la ${dir}`,
          statement: `En la escena analizada el objeto se desvía hacia la ${dir} en el tramo final en ${drifted.length}/${ramps.length} ensayos.`,
        };
        nextObservation = 'Rota el soporte 180° y repite 2 ensayos para comprobar si la causa es la superficie o el objeto.';
      } else {
        answer = `No: en las ${ramps.length} trayectorias analizadas no se detectó una desviación lateral sostenida antes del final.`;
      }
    }
  }

  // Caso B: punto de cambio / qué explica el cambio / cuándo empezó a fallar el recuento
  const cpOut = byTool.get('detect_change_point');
  if (!answer && cpOut && /cuando.*empez|explica.*cambio|por que.*cambi|falla.*recuento|recuento|empezo a fallar|cambio|caer el/.test(q)) {
    if (cpOut.data['found'] === true) {
      const cofactors = (cpOut.data['cofactors'] as string[] | undefined) ?? [];
      const pivotTitle = String(cpOut.data['pivotSessionTitle']);
      const metric = String(cpOut.data['metric']);
      const deltaPct = Number(cpOut.data['deltaPct']);
      answer = `El cambio en «${metric}» comenzó en ${pivotTitle} (${deltaPct >= 0 ? '+' : ''}${num(deltaPct, 0)} % respecto a las sesiones previas).` +
        (cofactors.length ? ` Coincide en ese mismo corte con: ${cofactors.join('; ')}.` : ' No se registró ningún co-factor de sensor o CSV en ese corte.');
      if (disOut?.ok) answer += ` ${disOut.summary}`;
      if (cofactors.length) {
        suggestedHypothesis = {
          title: `Cambio de «${metric}» asociado a ${pivotTitle}`,
          statement: `A partir de ${pivotTitle}, ${metric} cambió ${num(deltaPct, 0)} % coincidiendo con ${cofactors[0]}.`,
        };
      }
      nextObservation = 'Repite una sesión manteniendo fija la cámara e iluminación para aislar si el cambio es del entorno o del propio proceso.';
    } else {
      answer = cpOut.summary;
    }
  }

  // Caso C: experimento discriminante entre dos explicaciones
  const expOut = byTool.get('design_discriminating_experiment');
  if (!answer && expOut && /distinguir|dos explicaciones|que observacion|experimento/.test(q)) {
    const steps = (expOut.data['steps'] as string[] | undefined) ?? [];
    answer = expOut.summary + (steps.length > 1 ? ' ' + steps.slice(1).join(' ') : '');
    nextObservation = steps[0] ?? nextObservation;
  }

  // Caso D: situaciones que se repiten
  const recOut = byTool.get('find_recurring_situations');
  if (!answer && recOut && /repite|repeti|frecuente|patron|habitual|secuencia/.test(q)) {
    answer = recOut.summary;
    const list = (recOut.data['recurring'] as {pattern: string; detail: string; sessionCount: number}[] | undefined) ?? [];
    if (list[0]) {
      suggestedHypothesis = {
        title: `Patrón repetido: ${list[0].pattern}`,
        statement: `${list[0].detail} (observado en ${list[0].sessionCount} sesiones).`,
      };
    }
  }

  // Caso E: correlación con CSV / sensores
  const corrOut = byTool.get('correlate_sources');
  if (!answer && corrOut && /correl|csv|tabla|hoja|inclin|angulo|relacion|sensor/.test(q)) {
    answer = corrOut.summary;
    const corrs = (corrOut.data['correlations'] as {column: string; metric: string; r: number; summary: string}[] | undefined) ?? [];
    if (corrs[0]) {
      suggestedHypothesis = {
        title: `Relación ${corrs[0].column} ↔ ${corrs[0].metric}`,
        statement: corrs[0].summary,
      };
    }
  }

  // Caso F: péndulo
  if (!answer && trajOut && /pendul|oscil|periodo|frecuen/.test(q)) {
    const pends = (trajOut.data['pendulums'] as {periodZeroCross: number; periodPeaks: number | null; equivalentLengthCm: number | null; cycles: number; agreement: string}[] | undefined) ?? [];
    if (pends[0]) {
      const p = pends[0];
      answer = `Período medido: ${num(p.periodZeroCross, 3)} s (${p.cycles} ciclos, métodos ${p.agreement}` +
        (p.periodPeaks ? `, picos ${num(p.periodPeaks, 3)} s` : '') +
        (p.equivalentLengthCm ? `, longitud equivalente ≈ ${p.equivalentLengthCm} cm` : '') + ').';
    }
  }

  // Síntesis general para cualquier pregunta no prevista
  if (!answer) {
    answer = findings.length
      ? findings.slice(0, 2).join(' ')
      : `Revisadas ${active.length} sesiones sin un hallazgo concluyente para esa consulta concreta.`;
  }

  const uncertainty = uncertainties.length
    ? [...new Set(uncertainties)].slice(0, 2).join(' ')
    : (active.length < 4
      ? `Solo existen ${active.length} sesiones registradas: las conclusiones son provisionales hasta acumular más ensayos.`
      : 'Los datos locales muestran asociaciones y medidas con incertidumbre acotada; las causas requieren contraste controlado.');

  return {
    question,
    answer,
    findings: findings.slice(0, 6),
    evidence: evidence.slice(0, 6),
    uncertainty,
    missingData: missingList[0],
    toolsUsed,
    suggestedHypothesis,
    nextObservation,
    source: 'local',
  };
}

/** Construye un dossier compacto (< 3800 caracteres) con la evidencia local relevante para Mistral Investigador. */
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
      privacidad: s.privacyMode,
      duracion_s: s.durationSec,
      inclinacion_deg: s.sensor?.tiltDeg ?? null,
      metrica: m ? `${num(m.value, 2)} ${m.unit}` : null,
      anomalias: s.summary.anomalyCount,
      rampas: ramps,
      eventos_clave: s.events.filter(e => e.severity !== 'info').slice(0, 3).map(e => ({s: e.atSec, titulo: e.title, z: e.zScore})),
    };
  });
  return JSON.stringify({
    pregunta: question,
    analisis_local: {
      respuesta: local.answer,
      hallazgos: local.findings.slice(0, 4),
      incertidumbre: local.uncertainty,
      datos_faltantes: local.missingData ?? null,
      herramientas: local.toolsUsed,
    },
    sesiones: compactSessions,
    fuentes_csv: sources.filter(s => !s.deleted).slice(0, 3).map(s => ({nombre: s.name, columnas: s.columns, filas: s.rows.length})),
    hipotesis_abiertas: hypotheses.filter(h => !h.deleted).slice(0, 4).map(h => ({titulo: h.title, estado: h.status})),
  }).slice(0, 3800);
}
