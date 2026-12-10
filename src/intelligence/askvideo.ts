/**
 * Preguntas posteriores sobre una grabación ya analizada, sin volver a generar el informe.
 *
 * Usa el modo `investigate` (solo texto, más barato que el informe con imágenes): envía el informe vigente, sus
 * afirmaciones, capítulos e inventario y la cronología local de la grabación. La respuesta se comprueba en local:
 * los segundos citados deben caer dentro de la grabación y las cifras deben constar en los datos enviados.
 */
import type {InvestigateAnswer} from '../cloud/client.ts';
import type {IntelligenceBriefing} from './briefing.ts';
import type {SessionRecord} from './types.ts';
import {auditNumbers, collectKnownNumbers} from './verify.ts';

export interface VideoAnswer {
  question: string;
  answer: string;
  confidence: 'baja' | 'media' | 'alta';
  findings: string[];
  /** Citas con su segundo (solo las que caen dentro de la grabación). */
  citations: {atSec: number; note: string}[];
  /** Cifras de la respuesta que no constan en los datos. */
  unsupported: string[];
  refusal?: string;
  costMicroUsd?: number | null;
  at: number;
}

export type InvestigateCaller = (question: string, context: unknown, history?: {role: 'user' | 'assistant'; text: string}[])
  => Promise<{answer: InvestigateAnswer; cost: number | null}>;

/** Contexto compacto de la grabación para la pregunta (sin imágenes ni trayectorias individuales). */
export async function recordingContext(session: SessionRecord, brief: IntelligenceBriefing | null) {
  const scan = session.videoScan ? (await import('./videoscan.ts')).scanForModel(session.videoScan) : null;
  return {
    modo: 'pregunta_sobre_grabacion',
    sesion: {session_id: session.id, titulo: session.title, duracion_s: session.durationSec, privacidad: session.privacyMode ?? 'personal'},
    informe: brief ? {
      titulo: brief.title,
      resumen: brief.executiveSummary,
      escena: brief.sceneDescription ?? null,
      capitulos: brief.chapters?.map(c => ({desde_s: c.startSec ?? null, hasta_s: c.endSec ?? null, titulo: c.title, resumen: c.summary})) ?? [],
      objetos: brief.objectInventory?.map(o => ({nombre: o.name, desde_s: o.firstSec ?? null, hasta_s: o.lastSec ?? null, presencia: o.presence})) ?? [],
      afirmaciones: brief.claims?.map(c => ({texto: c.statement, tipo: c.kind, desde_s: c.startSec ?? null, hasta_s: c.endSec ?? null, comprobada: c.checked})) ?? [],
    } : null,
    eventos: session.events.slice(0, 40).map(e => ({at_sec: e.atSec, tipo: e.kind, titulo: e.title, detalle: e.detail})),
    observaciones_provisionales: session.provisional?.slice(0, 20).map(o => ({texto: o.text, desde_s: o.startSec, hasta_s: o.endSec})) ?? [],
    cronologia_video: scan,
    reglas: [
      'Responde solo con lo que consta en este contexto; si no consta, dilo y propón qué observar.',
      'Cita en evidence_refs el segundo exacto (at_sec) de cada dato que uses, con este session_id.',
      'No identifiques personas ni leas matrículas; no estimes velocidades físicas a partir de píxeles.',
    ],
  };
}

/** Pregunta sobre la grabación y comprueba la respuesta. */
export async function askRecording(
  session: SessionRecord,
  brief: IntelligenceBriefing | null,
  question: string,
  history: VideoAnswer[],
  caller: InvestigateCaller,
): Promise<VideoAnswer> {
  const context = await recordingContext(session, brief);
  const hist = history.slice(-3).flatMap(h => [
    {role: 'user' as const, text: h.question},
    {role: 'assistant' as const, text: h.answer},
  ]);
  const res = await caller(question.trim().slice(0, 600), context, hist.length ? hist : undefined);
  const a = res.answer;
  const dur = session.durationSec;
  const citations = (a.evidence_refs ?? []).flatMap(r => {
    const n = Number(String(r.at_sec ?? '').replace(',', '.').replace(/[^\d.-]/g, ''));
    return Number.isFinite(n) && n >= 0 && n <= dur + 0.05 ? [{atSec: Number(n.toFixed(2)), note: r.note || r.metric}] : [];
  });
  const known = collectKnownNumbers(context);
  const audit = auditNumbers([a.answer, ...(a.findings ?? [])], known, question);
  return {
    question,
    answer: a.answer,
    confidence: a.confidence,
    findings: (a.findings ?? []).filter(f => f.trim()),
    citations,
    unsupported: audit.unsupported,
    refusal: a.refusal?.trim() || undefined,
    costMicroUsd: res.cost,
    at: Date.now(),
  };
}
