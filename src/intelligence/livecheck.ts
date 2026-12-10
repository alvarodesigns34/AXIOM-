/**
 * Lectura contextual de Mistral DURANTE la grabación (capa opcional del análisis progresivo).
 *
 * - Desactivada por defecto; el usuario la activa en Ajustes.
 * - Como mucho MAX_CALLS consultas por grabación, separadas por MIN_GAP_SEC, y nunca antes de FIRST_AT_SEC.
 * - Antes de cada consulta se comprueba el presupuesto del servidor; si no hay, se omite sin reintentar.
 * - Se envía un resumen estructurado (observaciones provisionales y eventos) y, solo en modo Personal, UN fotograma
 *   reducido sin metadatos. En Calle agregada no se envía ninguna imagen.
 * - Lo que responde Mistral se guarda como observación PROVISIONAL: el informe final la confirma o la descarta.
 */
import {signal} from '@preact/signals';
import type {ProvisionalObservation} from './progressive.ts';
import type {AgentStepAnswer} from '../cloud/client.ts';

export const MAX_CALLS = 2;
export const FIRST_AT_SEC = 20;
export const MIN_GAP_SEC = 60;

export interface LiveCheckState {
  running: boolean;
  calls: number;
  lastAtSec: number;
  /** Motivo de la última omisión (sin presupuesto, sin sesión…), para el visor. */
  skipped?: string;
}

export const liveCheck = signal<LiveCheckState>({running: false, calls: 0, lastAtSec: -Infinity});

export function resetLiveCheck() {
  liveCheck.value = {running: false, calls: 0, lastAtSec: -Infinity};
}

/** Decide si toca consultar ahora (función pura, probada aparte). */
export function shouldRunLiveCheck(input: {enabled: boolean; elapsedSec: number; state: LiveCheckState}): boolean {
  const {enabled, elapsedSec, state} = input;
  if (!enabled || state.running || state.skipped) return false;
  if (state.calls >= MAX_CALLS || elapsedSec < FIRST_AT_SEC) return false;
  return elapsedSec - state.lastAtSec >= MIN_GAP_SEC;
}

export interface LiveContextInput {
  elapsedSec: number;
  privacyMode: 'personal' | 'aggregate';
  provisional: ProvisionalObservation[];
  recent: {atSec: number; title: string}[];
  cameraMotion?: string | null;
  withImage: boolean;
}

/** Contexto compacto para la consulta: solo conceptos agregados, intervalos y eventos (sin trayectorias individuales). */
export function buildLiveContext(i: LiveContextInput) {
  return {
    modo: 'lectura_durante_grabacion',
    segundo_actual: Number(i.elapsedSec.toFixed(1)),
    privacidad: i.privacyMode,
    fotograma_adjunto: i.withImage ? `imagen 1: fotograma del segundo ${Math.round(i.elapsedSec)}` : 'ninguno',
    camara: i.cameraMotion ?? 'quieta o sin medida',
    observaciones_provisionales: i.provisional.slice(0, 12).map(o => ({texto: o.text, desde_s: o.startSec, hasta_s: o.endSec, apoyo: o.support})),
    eventos_recientes: i.recent.slice(0, 6).map(e => ({at_sec: e.atSec, titulo: e.title})),
    reglas: [
      'Responde con action "final" y sin tool_calls.',
      'Todo es provisional: distingue lo que se ve en la imagen de lo que infieres.',
      'No identifiques personas, no leas matrículas ni describas rasgos biométricos.',
      'No estimes velocidades físicas a partir de píxeles.',
    ],
  };
}

export const LIVE_QUESTION = 'Lectura provisional en mitad de la grabación: en una frase, ¿qué está ocurriendo ahora? '
  + 'Después, como hallazgos breves, qué observaciones provisionales parecen correctas, cuáles dudosas y qué conviene vigilar el resto de la grabación.';

/** Convierte la respuesta en observaciones provisionales con el segundo de la consulta. */
export function answerToProvisional(a: Pick<AgentStepAnswer, 'answer' | 'findings' | 'refusal' | 'confidence'>, atSec: number): ProvisionalObservation[] {
  if (a.refusal?.trim()) return [];
  const sec = Number(atSec.toFixed(1));
  const texts = [a.answer, ...(a.findings ?? []).slice(0, 3)].map(t => (t ?? '').trim().replace(/\s+/g, ' ')).filter(Boolean);
  return texts.map((t, i) => ({
    kind: 'mistral' as const,
    key: `x:${sec}:${i}`,
    text: t.length > 220 ? t.slice(0, 217) + '…' : t,
    startSec: sec,
    endSec: sec,
    support: 1,
    samples: 1,
    status: 'provisional' as const,
    confidence: a.confidence,
  }));
}

/** Fotograma reducido (≤ 512 px, JPEG sin metadatos) para la consulta. */
export async function keyframeFrom(frame: HTMLCanvasElement | null): Promise<string | undefined> {
  if (!frame) return undefined;
  try {
    const scale = Math.min(1, 512 / Math.max(frame.width, frame.height));
    const c = document.createElement('canvas');
    c.width = Math.max(32, Math.round(frame.width * scale));
    c.height = Math.max(32, Math.round(frame.height * scale));
    c.getContext('2d')?.drawImage(frame, 0, 0, c.width, c.height);
    // Ninguna imagen sale con personas reconocibles: si no se puede comprobar, no se envía.
    const {anonymizeCanvas} = await import('../perception/people.ts');
    if (!(await anonymizeCanvas(c))) return undefined;
    const {cleanJpegSegments} = await import('./jpeg.ts');
    return cleanJpegSegments(c.toDataURL('image/jpeg', 0.78));
  } catch {
    return undefined;
  }
}

/**
 * Ejecuta una consulta si toca. Devuelve las observaciones obtenidas (vacío si no tocaba, no había presupuesto o falló).
 * Las dependencias se inyectan para poder probarla sin red.
 */
export async function runLiveCheck(deps: {
  enabled: boolean;
  elapsedSec: number;
  context: Omit<LiveContextInput, 'withImage' | 'elapsedSec'>;
  frame: () => Promise<string | undefined>;
  budgetOk: () => Promise<{ok: boolean; reason?: string}>;
  call: (question: string, context: unknown, images?: string[]) => Promise<{answer: AgentStepAnswer; cost: number | null; model?: string; cached?: boolean}>;
  audit?: (res: {cost: number | null; model?: string; cached?: boolean}, bytes: number, withImage: boolean) => void;
}): Promise<ProvisionalObservation[]> {
  const state = liveCheck.value;
  if (!shouldRunLiveCheck({enabled: deps.enabled, elapsedSec: deps.elapsedSec, state})) return [];
  liveCheck.value = {...state, running: true, lastAtSec: deps.elapsedSec};
  try {
    const budget = await deps.budgetOk().catch(() => ({ok: false, reason: 'No se pudo comprobar el presupuesto.'}));
    if (!budget.ok) {
      liveCheck.value = {...liveCheck.value, running: false, skipped: budget.reason ?? 'Sin presupuesto disponible.'};
      return [];
    }
    const image = deps.context.privacyMode === 'personal' ? await deps.frame() : undefined;
    const ctx = buildLiveContext({...deps.context, elapsedSec: deps.elapsedSec, withImage: !!image});
    const res = await deps.call(LIVE_QUESTION, ctx, image ? [image] : undefined);
    deps.audit?.(res, JSON.stringify(ctx).length + (image?.length ?? 0), !!image);
    liveCheck.value = {...liveCheck.value, running: false, calls: liveCheck.value.calls + 1};
    return answerToProvisional(res.answer, deps.elapsedSec);
  } catch {
    // Un fallo cuenta como consulta para no insistir en bucle (degradación elegante: la grabación sigue).
    liveCheck.value = {...liveCheck.value, running: false, calls: liveCheck.value.calls + 1};
    return [];
  }
}
