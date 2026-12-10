// Agente investigador multipaso con Mistral:
// - Permite elegir entre las 18 herramientas deterministas (incluidas las de vídeo: cronología, inventario, búsqueda y fotogramas), comprobar resultados y cambiar de rumbo si hay contradicción.
// - Valida TODA cita de Mistral contra las sesiones reales y su duración exacta [0, durationSec] (descarta citas fuera de rango).
// - Registra cada envío saliente en el diario auditable (recordOutboundAudit) para saber exactamente qué salió del dispositivo.
// - Antes de la primera llamada ejecuta gratis las herramientas que el planificador local considera pertinentes, para que
//   Mistral razone sobre datos reales desde el primer paso (menos pasos y menos coste).
// - Verifica cada cifra de la respuesta contra los datos locales; si alguna no tiene respaldo, pide una corrección (1 paso).
import type {EvidenceRef, InvestigationResult} from './types.ts';
import {buildAgentOverview, runTool, TOOL_CATALOG, verifyEvidenceRef, type ToolContext, type ToolName, type ToolOutput} from './tools.ts';
import type {AgentStepResponse} from '../cloud/client.ts';
import {recordOutboundAudit} from './runtime.ts';
import {planLocalTools} from './query.ts';
import {auditNumbers, buildVerificationReport, collectKnownNumbers} from './verify.ts';

export type AgentCaller = (question: string, context: unknown, images?: string[]) => Promise<AgentStepResponse>;

/** Proveedor de fotogramas para «view_frames»: devuelve JPEG con la marca de tiempo impresa (vacío si no hay vídeo). */
export type FrameProvider = (sessionId: string, seconds: number[]) => Promise<{dataUrl: string; t: number}[]>;

export interface AgentRunResult {
  result: InvestigationResult;
  model: string;
  hypotheses: {title: string; statement: string}[];
  refusal: string;
  totalCostMicroUsd: number;
  cachedSteps: number;
  discardedCitations: number;
}

const VALID_TOOLS = new Set<string>(TOOL_CATALOG.map(t => t.name));

/** Argumentos en forma canónica (claves ordenadas) para reconocer llamadas repetidas aunque cambie el orden. */
export function canonicalArgs(raw: string): string {
  const sort = (v: unknown): unknown => Array.isArray(v) ? v.map(sort)
    : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v as object).sort().map(k => [k, sort((v as Record<string, unknown>)[k])])) : v;
  return JSON.stringify(sort(parseArgs(raw)));
}

function parseArgs(raw: string): Record<string, unknown> {
  try {
    const parsed = JSON.parse(raw || '{}');
    return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed as Record<string, unknown> : {};
  } catch {
    return {};
  }
}

/** Ejecuta hasta 3 rondas de investigación agéntica con selección autónoma de herramientas locales y auditoría saliente. */
export async function runMistralAgent(
  question: string,
  ctx: ToolContext,
  options?: {
    maxSteps?: number;
    caller?: AgentCaller;
    onProgress?: (msg: string) => void;
    /** Permite a Mistral ver fotogramas reales (nunca en Calle agregada: el proveedor devuelve vacío). */
    frames?: FrameProvider;
  },
): Promise<AgentRunResult> {
  const maxSteps = Math.min(5, Math.max(1, options?.maxSteps ?? 4));
  const caller: AgentCaller = options?.caller ?? (await import('../cloud/client.ts')).agentStepRemote;
  const overview = buildAgentOverview(ctx);
  const trace: {paso: number; herramienta: string; razon: string; ok: boolean; resumen: string; datos: Record<string, unknown>; incertidumbre?: string}[] = [];
  const toolsUsed: {name: string; summary: string}[] = [];
  const localEvidence: EvidenceRef[] = [];
  let totalCost = 0;
  let cachedSteps = 0;
  let discardedCitations = 0;
  let lastModel = 'mistral-large-4-0';
  let stepsDone = 0;
  let correctionRequested = false;
  let forceFinal = false;
  let pendingImages: {dataUrl: string; t: number; sessionId: string}[] = [];
  const executed = new Map<string, (typeof trace)[number]>();

  // Evidencia local previa (0 USD): las herramientas que el planificador local elegiría para esta pregunta.
  for (const planned of planLocalTools(question, ctx).slice(0, 3)) {
    const out: ToolOutput = runTool(planned.name, planned.args, ctx);
    toolsUsed.push({name: out.tool, summary: out.summary});
    const entry = {paso: 0, herramienta: out.tool, razon: 'Evidencia local previa (0 USD)', ok: out.ok, resumen: out.summary, datos: out.data, incertidumbre: out.uncertainty};
    trace.push(entry);
    executed.set(planned.name + ' ' + canonicalArgs(JSON.stringify(planned.args ?? {})), entry);
    for (const ev of out.evidence) localEvidence.push(ev);
  }

  for (let step = 1; step <= maxSteps; step++) {
    stepsDone = step;
    options?.onProgress?.(step === 1 ? 'Mistral está eligiendo qué herramientas ejecutar…' : `Paso ${step}/${maxSteps}: contrastando evidencia…`);
    const contextPayload = {
      paso: step,
      es_ultimo_paso: step === maxSteps || forceFinal,
      resumen_datos: overview,
      traza_herramientas: trace.slice(-6),
    };
    const images = pendingImages.slice(0, 4);
    pendingImages = [];
    if (images.length) {
      (contextPayload as Record<string, unknown>)['fotogramas_adjuntos'] = images.map((im, i) => ({orden: i + 1, session_id: im.sessionId, segundo: im.t}));
    }
    const payloadBytes = JSON.stringify({question, contextPayload}).length + images.reduce((a, im) => a + im.dataUrl.length, 0);
    const resp = await caller(question, contextPayload, images.length ? images.map(im => im.dataUrl) : undefined);
    lastModel = resp.model;
    if (resp.cached) cachedSteps++;
    if (typeof resp.cost === 'number') totalCost += resp.cost;
    const ans = resp.answer;

    await recordOutboundAudit({
      mode: 'agent_step',
      model: resp.model,
      bytesSent: payloadBytes,
      summary: `Paso ${step}: «${question.slice(0, 72)}» (${images.length} foto(s) · ${trace.length} resultado(s) de herramienta)`,
      toolsIncluded: trace.map(t => t.herramienta),
      costMicroUsd: resp.cost,
      cached: resp.cached,
    });

    if (ans.refusal) {
      return {
        result: {
          question,
          answer: ans.refusal,
          findings: [],
          evidence: [],
          uncertainty: 'Solicitud rechazada por política civil y de privacidad.',
          toolsUsed,
          source: 'mistral',
          costMicroUsd: totalCost,
          steps: stepsDone,
        },
        model: lastModel,
        hypotheses: [],
        refusal: ans.refusal,
        totalCostMicroUsd: totalCost,
        cachedSteps,
        discardedCitations,
      };
    }

    if (ans.action === 'call_tools' && ans.tool_calls.length > 0 && step < maxSteps && !forceFinal) {
      let fresh = 0;
      for (const tc of ans.tool_calls.slice(0, 3)) {
        if (!VALID_TOOLS.has(tc.name)) continue;
        // Llamada repetida (misma herramienta y argumentos): no se vuelve a ejecutar; se recuerda su resultado. Si todo el
        // paso es repetido, el siguiente será el último, para no gastar consultas de Mistral dando vueltas.
        const key = tc.name + ' ' + canonicalArgs(tc.args_json);
        const previous = executed.get(key);
        if (previous) {
          trace.push({...previous, paso: step, razon: `Repetida: ya se ejecutó en el paso ${previous.paso}; se reutiliza su resultado.`});
          continue;
        }
        fresh++;
        options?.onProgress?.(`Ejecutando ${tc.name} localmente…`);
        const out: ToolOutput = runTool(tc.name as ToolName, parseArgs(tc.args_json), ctx);
        if (out.tool === 'view_frames' && out.ok && options?.frames) {
          const sid = String(out.data['session_id']);
          const secs = (out.data['seconds'] as number[]) ?? [];
          options.onProgress?.(`Extrayendo ${secs.length} fotograma(s) del vídeo…`);
          const got = await options.frames(sid, secs.slice(0, Math.max(0, 4 - pendingImages.length))).catch(() => []);
          pendingImages.push(...got.map(g => ({...g, sessionId: sid})));
          out.summary = got.length ? `${got.length} fotograma(s) adjuntos en el paso siguiente (${got.map(g => g.t.toFixed(1) + ' s').join(', ')}).` : 'No se pudieron extraer fotogramas (vídeo ausente en este dispositivo).';
          out.ok = got.length > 0;
        } else if (out.tool === 'view_frames') {
          out.ok = false;
          out.summary = 'Fotogramas no disponibles en este contexto.';
        }
        toolsUsed.push({name: out.tool, summary: out.summary});
        const entry = {
          paso: step,
          herramienta: out.tool,
          razon: tc.reason,
          ok: out.ok,
          resumen: out.summary,
          datos: out.data,
          incertidumbre: out.uncertainty,
        };
        trace.push(entry);
        if (out.tool !== 'view_frames') executed.set(key, entry); // los fotogramas sí se pueden volver a pedir
        for (const ev of out.evidence) localEvidence.push(ev);
      }
      if (!fresh) forceFinal = true;
      continue;
    }

    // Verificación de cifras: cada número de la respuesta debe aparecer en los datos locales enviados o calculados.
    const known = collectKnownNumbers(overview, trace.filter(t => t.herramienta !== 'verificador_local').map(t => ({resumen: t.resumen, datos: t.datos})), localEvidence.map(e => e.note + ' ' + (e.metric ?? '')));
    const audit = auditNumbers([ans.answer, ...ans.findings], known, question);
    if (audit.unsupported.length && !correctionRequested && step < maxSteps) {
      correctionRequested = true;
      forceFinal = true;
      trace.push({
        paso: step,
        herramienta: 'verificador_local',
        razon: 'Comprobación automática de cifras (0 USD)',
        ok: false,
        resumen: `Estas cifras de tu respuesta no aparecen en ningún dato local: ${audit.unsupported.join(', ')}. Corrígelas con valores de la traza o elimínalas; no inventes cifras.`,
        datos: {cifras_sin_respaldo: audit.unsupported, borrador: ans.answer.slice(0, 600)},
      });
      options?.onProgress?.('Verificando cifras: se pide a Mistral que corrija las no respaldadas…');
      continue;
    }

    // Verificación estricta de citas contra sesiones reales y duración exacta [0, durationSec]
    const mergedEvidence: EvidenceRef[] = [];
    const seen = new Set<string>();
    const pushEv = (ev: EvidenceRef) => {
      const k = `${ev.sessionId}|${ev.atSec ?? ''}|${ev.note.slice(0, 36)}`;
      if (seen.has(k)) return;
      seen.add(k);
      mergedEvidence.push(ev);
    };

    for (const r of ans.evidence_refs) {
      const sec = r.at_sec.trim() ? Number(String(r.at_sec).replace(',', '.')) : undefined;
      const verified = verifyEvidenceRef({
        sessionId: r.session_id,
        sessionTitle: r.session_id,
        atSec: sec,
        metric: r.metric || undefined,
        note: r.note,
      }, ctx.sessions);
      if (verified) pushEv(verified);
      else discardedCitations++;
    }
    for (const ev of localEvidence) {
      const verified = verifyEvidenceRef(ev, ctx.sessions);
      if (verified) pushEv(verified);
    }

    // Priorizar citas con instante exacto `atSec` para saltar directamente al fotograma/evento correcto
    const sortBySpecificity = (a: EvidenceRef, b: EvidenceRef) =>
      Number(b.atSec !== undefined) - Number(a.atSec !== undefined);
    const uniqueSummaries = [...new Set(toolsUsed.map(t => t.summary).filter(Boolean))];
    const orderedEvidence = [...mergedEvidence].sort(sortBySpecificity).slice(0, 6);

    const extraUnc = discardedCitations > 0
      ? ` Se descartaron ${discardedCitations} cita(s) remota(s) fuera de la duración real de la sesión.`
      : '';
    const finalAnswer = ans.answer.trim() || uniqueSummaries.join(' ') || 'Sin hallazgos concluyentes.';
    const report = buildVerificationReport(audit, ans.evidence_refs.length - discardedCitations, discardedCitations);
    const unsupportedNote = audit.unsupported.length ? ` Cifras sin respaldo en tus datos: ${audit.unsupported.join(', ')} (tómalas con cautela).` : '';
    return {
      result: {
        question,
        answer: finalAnswer,
        findings: ans.findings.length ? ans.findings : uniqueSummaries.slice(0, 5),
        evidence: orderedEvidence,
        uncertainty: (ans.uncertainty || 'Las conclusiones de Mistral son hipótesis contrastables; verifica las sesiones citadas.') + extraUnc + unsupportedNote,
        toolsUsed,
        nextObservation: ans.next_observation || undefined,
        source: 'mistral',
        costMicroUsd: totalCost,
        steps: stepsDone,
        verification: {score: report.score, label: report.label, unsupported: report.unsupported, corrected: correctionRequested},
      },
      model: lastModel,
      hypotheses: ans.hypotheses,
      refusal: '',
      totalCostMicroUsd: totalCost,
      cachedSteps,
      discardedCitations,
    };
  }

  const uniqueFallback = [...new Set(toolsUsed.map(t => t.summary).filter(Boolean))];
  const dedupEv: EvidenceRef[] = [];
  const seenFallback = new Set<string>();
  for (const ev of localEvidence) {
    const v = verifyEvidenceRef(ev, ctx.sessions);
    if (!v) continue;
    const k = `${v.sessionId}|${v.atSec ?? ''}|${v.note.slice(0, 36)}`;
    if (seenFallback.has(k)) continue;
    seenFallback.add(k);
    dedupEv.push(v);
  }
  dedupEv.sort((a, b) => Number(b.atSec !== undefined) - Number(a.atSec !== undefined));

  return {
    result: {
      question,
      answer: uniqueFallback.length ? uniqueFallback.join(' ') : 'No se pudo completar la síntesis remota.',
      findings: uniqueFallback.slice(0, 5),
      evidence: dedupEv.slice(0, 6),
      uncertainty: 'El agente alcanzó el máximo de pasos antes de emitir conclusión final; se muestran los cálculos locales ejecutados y verificados.',
      toolsUsed,
      source: 'mistral',
      costMicroUsd: totalCost,
      steps: stepsDone,
    },
    model: lastModel,
    hypotheses: [],
    refusal: '',
    totalCostMicroUsd: totalCost,
    cachedSteps,
    discardedCitations,
  };
}
