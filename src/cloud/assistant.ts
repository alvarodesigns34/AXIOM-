// Asistente externo (Mistral a través de la función del servidor). Solo bajo petición explícita, con vista previa
// exacta de lo que se envía: un recorte JPEG sin metadatos y un contexto textual mínimo. Nunca vídeo continuo.
import {signal} from '@preact/signals';
import type {AssistantAnswer} from '../core/types.ts';
import {analyze, type AnalyzeRequest, type AnalyzeResponse} from './client.ts';
import {factsAbout, conceptName} from '../memory/knowledge.ts';
import {journal} from '../memory/db.ts';
import {record} from '../core/diagnostics.ts';

/** Elimina APP1-APP15 (EXIF, XMP, ICC...) y comentarios de un JPEG. El servidor rechaza cualquier JPEG que los lleve. */
export function stripJpeg(dataUrl: string): string {
  const prefix = 'data:image/jpeg;base64,';
  if (!dataUrl.startsWith(prefix)) throw new Error('Imagen no válida.');
  const bin = atob(dataUrl.slice(prefix.length));
  const b = (i: number) => bin.charCodeAt(i);
  if (b(0) !== 0xff || b(1) !== 0xd8) throw new Error('Imagen no válida.');
  let out = bin.slice(0, 2);
  let i = 2;
  while (i + 4 <= bin.length) {
    if (b(i) !== 0xff) throw new Error('JPEG dañado.');
    const type = b(i + 1);
    if (type === 0xda) { out += bin.slice(i); break; } // inicio de datos de imagen: el resto se copia tal cual
    const length = b(i + 2) * 256 + b(i + 3);
    const keep = !((type >= 0xe1 && type <= 0xef) || type === 0xfe);
    if (keep) out += bin.slice(i, i + 2 + length);
    i += 2 + length;
  }
  return prefix + btoa(out);
}

export interface Context {
  local?: {name: string | null; score: number; accepted: boolean} | null;
  detector?: string[];
  knownFacts?: string[];
  ocr?: string;
  spatial?: string[];
}

/** Contexto mínimo y legible: lo mismo que ve el usuario en la vista previa. */
export function buildContext(input: {conceptId?: string | null; bestName?: string | null; score?: number; accepted?: boolean; detector?: string[]; ocr?: string; spatial?: string[]; includeMemory: boolean}): Context {
  const ctx: Context = {};
  if (input.bestName) ctx.local = {name: input.bestName, score: Math.round((input.score ?? 0) * 100) / 100, accepted: Boolean(input.accepted)};
  if (input.detector?.length) ctx.detector = input.detector.slice(0, 5);
  if (input.includeMemory && input.conceptId) {
    const {confirmed} = factsAbout(input.conceptId);
    if (confirmed.length) ctx.knownFacts = confirmed.slice(0, 8).map(f => (conceptName(f.subject) ?? '') + ' ' + f.relation.replace('_', ' ') + ' ' + f.object);
  }
  if (input.ocr) ctx.ocr = input.ocr.slice(0, 300);
  if (input.spatial?.length) ctx.spatial = input.spatial.slice(0, 5).map(s => s.slice(0, 120));
  return ctx;
}

export interface Turn {role: 'user' | 'assistant'; text: string; answer?: AssistantAnswer; meta?: {model: string; cost: number | null; cached: boolean}}
export const conversation = signal<Turn[]>([]);
export const pending = signal<AnalyzeRequest | null>(null);
export const busy = signal(false);

export function resetConversation() { conversation.value = []; pending.value = null; }

const answerText = (a: AssistantAnswer) => a.answer || a.summary || a.label || a.refusal || '';

export async function send(request: AnalyzeRequest): Promise<AnalyzeResponse> {
  busy.value = true;
  const history = conversation.value.slice(-6).map(t => ({role: t.role, text: t.text}));
  try {
    const response = await analyze({...request, history});
    conversation.value = [...conversation.value, {role: 'user', text: request.question},
      {role: 'assistant', text: answerText(response.answer), answer: response.answer, meta: {model: response.model, cost: response.cost, cached: response.cached}}];
    await journal({kind: 'assistant', detail: {mode: request.mode, model: response.model, cost: response.cost, cached: response.cached, label: response.answer.label ?? null}});
    record('assistant', {mode: request.mode, cost: response.cost, cached: response.cached});
    return response;
  } finally {
    busy.value = false;
    pending.value = null;
  }
}
