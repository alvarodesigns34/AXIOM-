// Agente investigador multipaso con Mistral:
// - Permite elegir entre las 12 herramientas deterministas, comprobar resultados y cambiar de rumbo si hay contradicción.
// - Valida TODA cita de Mistral contra las sesiones reales y su duración exacta [0, durationSec] (descarta citas fuera de rango).
// - Registra cada envío saliente en el diario auditable (recordOutboundAudit) para saber exactamente qué salió del dispositivo.
import type {EvidenceRef, InvestigationResult} from './types.ts';
import {buildAgentOverview, runTool, TOOL_CATALOG, verifyEvidenceRef, type ToolContext, type ToolName, type ToolOutput} from './tools.ts';
import type {AgentStepResponse} from '../cloud/client.ts';
import {recordOutboundAudit} from './runtime.ts';

export type AgentCaller = (question: string, context: unknown) => Promise<AgentStepResponse>;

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
  },
): Promise<AgentRunResult> {
  const maxSteps = Math.min(3, Math.max(1, options?.maxSteps ?? 3));
  const caller: AgentCaller = options?.caller ?? (await import('../cloud/client.ts')).agentStepRemote;
  const overview = buildAgentOverview(ctx);
  const trace: {paso: number; herramienta: string; razon: string; ok: boolean; resumen: string; datos: Record<string, unknown>; incertidumbre?: string}[] = [];
  const toolsUsed: {name: string; summary: string}[] = [];
  const localEvidence: EvidenceRef[] = [];
  let totalCost = 0;
  let cachedSteps = 0;
  let discardedCitations = 0;
  let lastModel = 'ministral-14b-2512';
  let stepsDone = 0;

  for (let step = 1; step <= maxSteps; step++) {
    stepsDone = step;
    options?.onProgress?.(step === 1 ? 'Mistral está eligiendo qué herramientas ejecutar…' : `Paso ${step}/${maxSteps}: contrastando evidencia…`);
    const contextPayload = {
      paso: step,
      es_ultimo_paso: step === maxSteps,
      resumen_datos: overview,
      traza_herramientas: trace.slice(-6),
    };
    const payloadBytes = JSON.stringify({question, contextPayload}).length;
    const resp = await caller(question, contextPayload);
    lastModel = resp.model;
    if (resp.cached) cachedSteps++;
    if (typeof resp.cost === 'number') totalCost += resp.cost;
    const ans = resp.answer;

    await recordOutboundAudit({
      mode: 'agent_step',
      model: resp.model,
      bytesSent: payloadBytes,
      summary: `Paso ${step}: «${question.slice(0, 72)}» (0 fotos · ${trace.length} resultado(s) de herramienta)`,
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

    if (ans.action === 'call_tools' && ans.tool_calls.length > 0 && step < maxSteps) {
      for (const tc of ans.tool_calls.slice(0, 3)) {
        if (!VALID_TOOLS.has(tc.name)) continue;
        options?.onProgress?.(`Ejecutando ${tc.name} localmente…`);
        const out: ToolOutput = runTool(tc.name as ToolName, parseArgs(tc.args_json), ctx);
        toolsUsed.push({name: out.tool, summary: out.summary});
        trace.push({
          paso: step,
          herramienta: out.tool,
          razon: tc.reason,
          ok: out.ok,
          resumen: out.summary,
          datos: out.data,
          incertidumbre: out.uncertainty,
        });
        for (const ev of out.evidence) localEvidence.push(ev);
      }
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
    return {
      result: {
        question,
        answer: finalAnswer,
        findings: ans.findings.length ? ans.findings : uniqueSummaries.slice(0, 5),
        evidence: orderedEvidence,
        uncertainty: (ans.uncertainty || 'Las conclusiones de Mistral son hipótesis contrastables; verifica las sesiones citadas.') + extraUnc,
        toolsUsed,
        nextObservation: ans.next_observation || undefined,
        source: 'mistral',
        costMicroUsd: totalCost,
        steps: stepsDone,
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
