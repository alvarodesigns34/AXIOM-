// Retroalimentación sobre reconocimientos: convierte el veredicto del usuario en acciones de aprendizaje.
// Puro y sin dependencias del navegador: lo usan la app (memory/knowledge.ts) y el experimento CORe50 2.0.
//
// Principios:
// - Una confirmación solo se guarda como ejemplo si aporta información (cerca de la frontera de decisión o una
//   perspectiva nueva). Si no, se registra como verificación: cuenta para medir, no infla la memoria.
// - Un error siempre enseña: la vista correcta como positivo y, si AXIOM afirmó otra cosa, como negativo de lo
//   afirmado (ejemplo difícil).
// - Una vista casi idéntica a otra etiquetada al revés es una contradicción: no se aprende hasta que el usuario
//   decida cuál de las dos es correcta.
import {dot, normalize, type Vec} from './vec.ts';

/**
 * correct        AXIOM afirmó X y es X.
 * wrong          AXIOM afirmó X y no es X (sin decir qué es).
 * corrected      Es Y (AXIOM afirmó otra cosa o no supo).
 * category-only  AXIOM afirmó el objeto concreto I: es de su tipo, pero no ese objeto.
 * unknown-ok     AXIOM dijo «no lo conozco» y es cierto: no es nada de lo aprendido.
 * unsure         El usuario no está seguro: no se aprende nada.
 */
export type Verdict = 'correct' | 'wrong' | 'corrected' | 'category-only' | 'unknown-ok' | 'unsure';
export type Outcome = 'hit' | 'false-unknown' | 'confusion' | 'true-reject' | 'false-positive' | 'ambiguous';

export interface DecisionSnapshot {
  conceptId: string | null;
  best: string | null;
  score: number;
  margin: number;
  threshold: number;
  reason: string;
}

export interface FeedbackContext {
  /** Vectores (crudos) ya aprendidos de un concepto: positivos o negativos. */
  views(conceptId: string, negative: boolean): Vec[];
  /** Categoría a la que pertenece un objeto concreto, si se conoce. */
  parentOf(conceptId: string): string | null;
  /** Todos los conceptos con vistas (para detectar contradicciones). */
  concepts(): string[];
}

export interface LearnAction {conceptId: string; negative: boolean; why: 'error' | 'boundary' | 'novel' | 'hard-negative'}
export interface SkippedAction {conceptId: string; negative: boolean; why: 'redundant' | 'confident' | 'contradiction'}
export interface Contradiction {conceptId: string; negative: boolean; similarity: number; kind: 'opposite-label' | 'indistinguishable'}

export interface FeedbackPlan {
  truth: string | null;
  outcome: Outcome;
  learn: LearnAction[];
  skipped: SkippedAction[];
  contradictions: Contradiction[];
  /** Al menos una acción cambia la memoria. */
  informative: boolean;
  /** Frase para el usuario: qué ha hecho AXIOM con su respuesta y por qué. */
  explanation: string;
}

export const feedbackTuning = {
  /** Igual que la redundancia al enseñar: por encima, la vista aporta casi lo mismo que una ya guardada. */
  redundantAbove: 0.93,
  /** Una confirmación con la puntuación tan por encima del umbral y tanto margen no enseña nada nuevo… */
  confidentOver: 0.1,
  confidentMargin: 0.06,
  /** …salvo que sea una perspectiva nueva: lejos de todas las vistas guardadas. */
  novelBelow: 0.8,
  /** Casi la misma imagen con la etiqueta contraria. */
  contradictionAbove: 0.95
};

const maxSim = (v: Vec, list: Vec[]) => list.reduce((m, o) => Math.max(m, dot(v, normalize(o))), -1);

export function outcomeOf(predicted: string | null, truth: string | null, verdict: Verdict): Outcome {
  if (verdict === 'unsure') return 'ambiguous';
  if (truth === null) return predicted === null ? 'true-reject' : 'false-positive';
  if (predicted === truth) return 'hit';
  return predicted === null ? 'false-unknown' : 'confusion';
}

/** Verdad que implica el veredicto (id de concepto o null si no es nada de lo aprendido). */
export function truthOf(decision: DecisionSnapshot, verdict: Verdict, corrected: string | null, ctx: Pick<FeedbackContext, 'parentOf'>): string | null {
  switch (verdict) {
    case 'correct': return decision.conceptId ?? decision.best;
    case 'corrected': return corrected;
    case 'category-only': return decision.conceptId ? ctx.parentOf(decision.conceptId) : null;
    default: return null;
  }
}

export function planFeedback(vector: Vec, decision: DecisionSnapshot, verdict: Verdict, corrected: string | null, ctx: FeedbackContext): FeedbackPlan {
  const v = normalize(vector);
  const truth = truthOf(decision, verdict, corrected, ctx);
  const outcome = outcomeOf(decision.conceptId, truth, verdict);
  const plan: FeedbackPlan = {truth, outcome, learn: [], skipped: [], contradictions: [], informative: false, explanation: ''};
  if (verdict === 'unsure' || verdict === 'unknown-ok') {
    plan.explanation = verdict === 'unsure' ? 'Anotado como caso dudoso. No se aprende nada de él.'
      : 'Confirmado que no lo conoce. Cuenta como un rechazo correcto en sus métricas.';
    return plan;
  }

  // Positivo: la vista correcta.
  if (truth) {
    const own = ctx.views(truth, false);
    const similarity = own.length ? maxSim(v, own) : -1;
    const opposite = ctx.views(truth, true);
    const clash = opposite.length ? maxSim(v, opposite) : -1;
    if (clash >= feedbackTuning.contradictionAbove) {
      plan.contradictions.push({conceptId: truth, negative: true, similarity: clash, kind: 'opposite-label'});
      plan.skipped.push({conceptId: truth, negative: false, why: 'contradiction'});
    } else if (similarity >= feedbackTuning.redundantAbove) {
      plan.skipped.push({conceptId: truth, negative: false, why: 'redundant'});
    } else if (outcome === 'hit') {
      const confident = decision.score - decision.threshold >= feedbackTuning.confidentOver && decision.margin >= feedbackTuning.confidentMargin;
      if (!confident) plan.learn.push({conceptId: truth, negative: false, why: 'boundary'});
      else if (similarity < feedbackTuning.novelBelow) plan.learn.push({conceptId: truth, negative: false, why: 'novel'});
      else plan.skipped.push({conceptId: truth, negative: false, why: 'confident'});
    } else {
      plan.learn.push({conceptId: truth, negative: false, why: 'error'});
    }
    // Vistas casi idénticas de OTRO concepto (sin relación de tipo): dos objetos indistinguibles o una etiqueta equivocada.
    for (const other of ctx.concepts()) {
      if (other === truth || ctx.parentOf(truth) === other || ctx.parentOf(other) === truth) continue;
      const s = maxSim(v, ctx.views(other, false));
      if (s >= feedbackTuning.contradictionAbove) plan.contradictions.push({conceptId: other, negative: false, similarity: s, kind: 'indistinguishable'});
    }
  }

  // Negativo: lo que AXIOM afirmó y no era (ejemplo difícil).
  const claimed = decision.conceptId;
  if (claimed && claimed !== truth && verdict !== 'correct') {
    const positives = ctx.views(claimed, false);
    const clash = positives.length ? maxSim(v, positives) : -1;
    const own = ctx.views(claimed, true);
    if (clash >= feedbackTuning.contradictionAbove) {
      plan.contradictions.push({conceptId: claimed, negative: false, similarity: clash, kind: 'opposite-label'});
      plan.skipped.push({conceptId: claimed, negative: true, why: 'contradiction'});
    } else if (own.length && maxSim(v, own) >= feedbackTuning.redundantAbove) {
      plan.skipped.push({conceptId: claimed, negative: true, why: 'redundant'});
    } else {
      plan.learn.push({conceptId: claimed, negative: true, why: 'hard-negative'});
    }
  }

  plan.informative = plan.learn.length > 0;
  plan.explanation = explain(plan);
  return plan;
}

function explain(plan: FeedbackPlan) {
  const parts: string[] = [];
  const pos = plan.learn.find(a => !a.negative);
  const neg = plan.learn.find(a => a.negative);
  if (pos?.why === 'error') parts.push('Aprendo esta vista porque me equivoqué con ella');
  else if (pos?.why === 'boundary') parts.push('Aprendo esta vista: estaba cerca de no reconocerlo');
  else if (pos?.why === 'novel') parts.push('Aprendo esta vista: es una perspectiva que no tenía');
  if (neg) parts.push((pos ? 'y la guardo' : 'La guardo') + ' como ejemplo de lo que no es lo que dije');
  const skippedPos = plan.skipped.find(a => !a.negative);
  if (!pos && skippedPos?.why === 'confident') parts.push('Ya lo reconocía con seguridad y esta vista se parece a las que tengo: cuenta como verificación, no la guardo');
  if (!pos && skippedPos?.why === 'redundant') parts.push('Tengo una vista casi igual: la cuento como verificación sin guardarla');
  if (plan.contradictions.some(c => c.kind === 'opposite-label')) parts.push('Hay una vista casi idéntica con la etiqueta contraria: revisa cuál es correcta antes de que la aprenda');
  else if (plan.contradictions.length) parts.push('Ojo: se parece muchísimo a otro concepto, puede que no consiga distinguirlos');
  return parts.length ? parts.join('. ') + '.' : 'Anotado.';
}
