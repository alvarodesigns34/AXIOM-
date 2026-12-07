// Agente investigador multipaso con Mistral:
// Mistral recibe el índice de escenas/fuentes y el catálogo de 10 herramientas locales, elige cuáles invocar,
// AXIOM ejecuta cada herramienta determinista en el dispositivo sobre los datos crudos, y devuelve los resultados
// compactos hasta que Mistral sintetiza la respuesta con citas clicables, hipótesis e incertidumbre explícita.
import type {EvidenceRef, InvestigationResult} from './types.ts';
import {buildAgentOverview, runTool, TOOL_CATALOG, type ToolContext, type ToolName, type ToolOutput} from './tools.ts';
import type {AgentStepResponse} from '../cloud/client.ts';

export type AgentCaller = (question: string, context: unknown) => Promise<AgentStepResponse>;

export interface AgentRunResult {
  result: InvestigationResult;
  model: string;
  hypotheses: {title: string; statement: string}[];
  refusal: string;
  totalCostMicroUsd: number;
  cachedSteps: number;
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

/** Ejecuta hasta 3 rondas de investigación agéntica con selección autónoma de herramientas locales. */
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
  const trace: {paso: number; herramienta: string; razon: string; resumen: string; datos: Record<string, unknown>; incertidumbre?: string}[] = [];
  const toolsUsed: {name: string; summary: string}[] = [];
  const localEvidence: EvidenceRef[] = [];
  let totalCost = 0;
  let cachedSteps = 0;
  let lastModel = 'ministral-14b-2512';
  let stepsDone = 0;

  for (let step = 1; step <= maxSteps; step++) {
    stepsDone = step;
    options?.onProgress?.(step === 1 ? 'Mistral está eligiendo qué herramientas ejecutar…' : `Paso ${step}/${maxSteps}: interpretando resultados…`);
    const contextPayload = {
      paso: step,
      es_ultimo_paso: step === maxSteps,
      resumen_datos: overview,
      traza_herramientas: trace.slice(-6),
    };
    const resp = await caller(question, contextPayload);
    lastModel = resp.model;
    if (resp.cached) cachedSteps++;
    if (typeof resp.cost === 'number') totalCost += resp.cost;
    const ans = resp.answer;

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
          resumen: out.summary,
          datos: out.data,
          uncertainty: out.uncertainty,
        } as unknown as typeof trace[number]);
        for (const ev of out.evidence) localEvidence.push(ev);
      }
      continue;
    }

    // Respuesta final verificada: combina citas devueltas por Mistral con las evidencias deterministas de las herramientas
    const activeSessions = ctx.sessions.filter(s => !s.deleted);
    const mergedEvidence: EvidenceRef[] = [];
    const seen = new Set<string>();
    const pushEv = (ev: EvidenceRef) => {
      const k = `${ev.sessionId}|${ev.atSec ?? ''}|${ev.note.slice(0, 36)}`;
      if (seen.has(k)) return;
      seen.add(k);
      mergedEvidence.push(ev);
    };

    for (const r of ans.evidence_refs) {
      const matched = activeSessions.find(s => s.id === r.session_id);
      const sec = Number(String(r.at_sec).replace(',', '.'));
      if (matched) {
        pushEv({
          sessionId: matched.id,
          sessionTitle: matched.title,
          atSec: Number.isFinite(sec) ? sec : undefined,
          metric: r.metric || undefined,
          note: r.note,
        });
      }
    }
    for (const ev of localEvidence) pushEv(ev);

    const finalAnswer = ans.answer.trim() || toolsUsed.map(t => t.summary).join(' ') || 'Sin hallazgos concluyentes.';
    return {
      result: {
        question,
        answer: finalAnswer,
        findings: ans.findings.length ? ans.findings : toolsUsed.map(t => t.summary).slice(0, 5),
        evidence: mergedEvidence.slice(0, 6),
        uncertainty: ans.uncertainty || 'Las conclusiones de Mistral son hipótesis contrastables; verifica las sesiones citadas.',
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
    };
  }

  return {
    result: {
      question,
      answer: toolsUsed.length ? toolsUsed.map(t => t.summary).join(' ') : 'No se pudo completar la síntesis remota.',
      findings: toolsUsed.map(t => t.summary).slice(0, 5),
      evidence: localEvidence.slice(0, 6),
      uncertainty: 'El agente alcanzó el máximo de pasos antes de emitir conclusión final; se muestran los cálculos locales ejecutados.',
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
  };
}
