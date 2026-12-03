// Autoconocimiento: qué sabe AXIOM, con qué fiabilidad y qué necesita aprender. Cada sugerencia sale de una
// señal medida (cobertura, evaluación por sesiones, historial de respuestas, contradicciones, diversidad).
import {computed} from '@preact/signals';
import {liveConcepts, liveExamples, experiences, evaluations, coverage, conceptName, pendingContradictions, extractor} from './knowledge.ts';
import {trackRecord} from './explain.ts';
import {decode, dot, normalize} from '../learning/vec.ts';

export interface Need {conceptId: string | null; priority: number; text: string; action: 'teach' | 'teach-other' | 'review' | 'evaluate' | 'negatives'; other?: string}

/** Diversidad de las vistas de un concepto: similitud media entre pares (1 = todas iguales). */
export function diversity(conceptId: string) {
  const vs = liveExamples.value.filter(e => e.conceptId === conceptId && !e.negative && e.vectors[extractor]).map(e => normalize(decode(e.vectors[extractor]!)));
  if (vs.length < 2) return null;
  let sum = 0, n = 0;
  for (let i = 0; i < vs.length; i++) for (let j = i + 1; j < vs.length; j++) { sum += dot(vs[i]!, vs[j]!); n++; }
  return sum / n;
}

export const needs = computed<Need[]>(() => {
  void experiences.value; void evaluations.value;
  const out: Need[] = [];
  for (const c of pendingContradictions.value) out.push({conceptId: c.truth, priority: 100, action: 'review',
    text: `Hay una vista que marcaste de dos formas opuestas${c.truth ? ` («${conceptName(c.truth)}»)` : ''}. Dime cuál es correcta.`});
  const lastEval = evaluations.value.at(-1);
  for (const concept of liveConcepts.value) {
    const cov = coverage(concept.id);
    const record = trackRecord(concept.id);
    const div = diversity(concept.id);
    if (cov.views === 0) continue;
    if (cov.views < 5) out.push({conceptId: concept.id, priority: 60, action: 'teach', text: `Aún no tengo suficiente evidencia para reconocer «${concept.name}» de forma fiable (${cov.views} ${cov.views === 1 ? 'vista' : 'vistas'}).`});
    else if (div !== null && div > 0.8) out.push({conceptId: concept.id, priority: 45, action: 'teach', text: `Las vistas de «${concept.name}» son muy parecidas entre sí: necesito verlo desde otra perspectiva, distancia o luz.`});
    if (cov.sessions < 2) out.push({conceptId: concept.id, priority: 40, action: 'teach', text: `Solo he visto «${concept.name}» en una sesión: enséñamelo otro día o en otro sitio para comprobar que lo reconozco de verdad.`});
    if (record.missed >= 2 && record.missed >= record.right) out.push({conceptId: concept.id, priority: 70, action: 'teach', text: `No reconocí «${concept.name}» ${record.missed} veces cuando sí era: me faltan vistas como esas.`});
    const top = record.confusedWith[0];
    if (top && top[1] >= 2) out.push({conceptId: concept.id, priority: 80, action: 'negatives', other: top[0],
      text: `Confundo «${concept.name}» con «${conceptName(top[0]) ?? '?'}» (${top[1]} veces). Enséñame la diferencia: vistas de los dos y ejemplos de «no es».`});
    const held = lastEval?.perConcept.find(p => p.conceptId === concept.id);
    if (held && held.total >= 3 && held.correct / held.total < 0.6) out.push({conceptId: concept.id, priority: 65, action: 'teach',
      text: `En la evaluación independiente solo reconocí ${held.correct} de ${held.total} vistas nuevas de «${concept.name}».`});
  }
  const conf = lastEval?.confusions[0];
  if (conf && conf.count >= 2) out.push({conceptId: conf.expected, priority: 75, action: 'negatives', other: conf.predicted,
    text: `En la evaluación tomé «${conceptName(conf.expected)}» por «${conceptName(conf.predicted)}» ${conf.count} veces: esta corrección puede ayudarme a distinguirlos.`});
  const evaluable = liveConcepts.value.filter(c => coverage(c.id).sessions >= 2).length;
  if (evaluable && (!lastEval || Date.now() - lastEval.at > 7 * 864e5)) out.push({conceptId: null, priority: 30, action: 'evaluate',
    text: lastEval ? 'Hace más de una semana que no me evalúo: hazlo para saber si sigo reconociendo bien.' : 'Puedo medir de verdad lo que reconozco: evalúame en Memoria.'});
  // Rechazo de desconocidos: si muchas afirmaciones resultaron ser objetos ajenos, lo dice.
  const fp = experiences.value.filter(e => !e.deleted && e.outcome === 'false-positive').length;
  const claims = experiences.value.filter(e => !e.deleted && e.predicted.conceptId).length;
  if (claims >= 8 && fp / claims > 0.2) out.push({conceptId: null, priority: 55, action: 'negatives',
    text: `Acepto demasiados objetos que no conozco (${fp} de ${claims} afirmaciones). Cuando me equivoque, dímelo con «Incorrecto».`});
  // Sin duplicados por concepto y acción; lo más importante primero.
  const seen = new Set<string>();
  return out.sort((a, b) => b.priority - a.priority).filter(n => { const k = n.conceptId + n.action; if (seen.has(k)) return false; seen.add(k); return true; });
});

/** Resumen de capacidades: qué puede hacer ahora mismo y con qué fiabilidad. */
export function capabilityOf(conceptId: string): {level: 'sin-datos' | 'aprendiendo' | 'sin-evaluar' | 'fiable' | 'dudoso'; text: string} {
  const cov = coverage(conceptId);
  if (!cov.views) return {level: 'sin-datos', text: 'No tiene vistas.'};
  if (cov.views < 5 || cov.sessions < 2) return {level: 'aprendiendo', text: 'Necesita más vistas o una segunda sesión.'};
  if (!cov.heldOut || cov.heldOut.total < 3) return {level: 'sin-evaluar', text: 'Tiene datos, pero aún no se ha medido.'};
  const rate = cov.heldOut.correct / cov.heldOut.total;
  return rate >= 0.8 ? {level: 'fiable', text: `Reconoce ${Math.round(rate * 100)} % de vistas nuevas.`} : {level: 'dudoso', text: `Solo reconoce ${Math.round(rate * 100)} % de vistas nuevas.`};
}
