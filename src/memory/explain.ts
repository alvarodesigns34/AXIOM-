// «¿Por qué cree eso?»: las evidencias de una interpretación, separadas por fuente y con su fiabilidad.
// No todas valen lo mismo: el reconocimiento visual medido pesa más que una coincidencia semántica, y lo que
// propuso Mistral sin confirmar es solo una hipótesis.
import {liveConcepts, liveExamples, experiences, factsAbout, conceptName, coverage} from './knowledge.ts';
import {num} from '../intelligence/es.ts';

export type EvidenceSource = 'visual' | 'historial' | 'semantica' | 'detector' | 'texto' | 'hipotesis' | 'limite';
export interface Evidence {source: EvidenceSource; text: string; weight: 'fuerte' | 'media' | 'débil' | 'contra'}

export interface Interpretation {
  conceptId: string | null; best: string | null; second: string | null; score: number; margin: number; threshold: number; reason: string;
}

/** Historial de uso (no es una evaluación independiente): cuántas veces acertó cuando afirmó este concepto. */
export function trackRecord(conceptId: string) {
  const claimed = experiences.value.filter(e => !e.deleted && e.predicted.conceptId === conceptId && e.verdict !== 'unsure');
  const right = claimed.filter(e => e.outcome === 'hit').length;
  const missed = experiences.value.filter(e => !e.deleted && e.truth === conceptId && e.outcome === 'false-unknown').length;
  const confusedWith = new Map<string, number>();
  for (const e of experiences.value) {
    if (e.deleted) continue;
    if (e.truth === conceptId && e.outcome === 'confusion' && e.predicted.conceptId) confusedWith.set(e.predicted.conceptId, (confusedWith.get(e.predicted.conceptId) ?? 0) + 1);
    if (e.predicted.conceptId === conceptId && e.outcome === 'confusion' && e.truth) confusedWith.set(e.truth, (confusedWith.get(e.truth) ?? 0) + 1);
  }
  return {claimed: claimed.length, right, missed, confusedWith: [...confusedWith].sort((a, b) => b[1] - a[1])};
}

export function explain(rec: Interpretation, context: {detector?: string | null; ocr?: string | null} = {}): Evidence[] {
  const out: Evidence[] = [];
  const id = rec.conceptId ?? rec.best;
  const name = conceptName(id);
  if (!id || !name) {
    out.push({source: 'limite', text: liveConcepts.value.length ? 'No se parece lo suficiente a nada de lo que ha aprendido.' : 'Aún no ha aprendido nada.', weight: 'contra'});
    if (context.detector) out.push({source: 'detector', text: `El detector genérico ve «${context.detector}» (categorías fijas, no tu memoria).`, weight: 'débil'});
    return out;
  }
  const over = rec.score - rec.threshold;
  out.push({source: 'visual', weight: rec.conceptId ? (over > 0.12 ? 'fuerte' : 'media') : 'contra',
    text: rec.conceptId ? `Su apariencia se parece a lo que aprendió de «${name}»: similitud ${num(rec.score, 2)}, por encima de su umbral ${num(rec.threshold, 2)}.`
      : `Lo más parecido es «${name}», pero la similitud ${num(rec.score, 2)} no llega a su umbral ${num(rec.threshold, 2)}.`});
  if (rec.reason === 'negative-match') out.push({source: 'visual', weight: 'contra', text: `Se parece más a un ejemplo que marcaste como «no es ${name}».`});
  const second = conceptName(rec.second);
  if (second) out.push({source: 'visual', weight: rec.margin < 0.05 ? 'contra' : 'media',
    text: rec.margin < 0.05 ? `Duda con «${second}»: la diferencia es mínima (${num(rec.margin, 2)}).` : `La segunda opción, «${second}», queda a ${num(rec.margin, 2)}.`});
  const cov = coverage(id);
  out.push({source: 'limite', weight: cov.status === 'good' ? 'media' : 'débil',
    text: `Sabe de «${name}» por ${cov.views} ${cov.views === 1 ? 'vista' : 'vistas'} en ${cov.sessions} ${cov.sessions === 1 ? 'sesión' : 'sesiones'}` +
      (cov.heldOut ? `; en la última evaluación independiente reconoció ${cov.heldOut.correct} de ${cov.heldOut.total} vistas nuevas.` : '; aún sin evaluación independiente.')});
  const record = trackRecord(id);
  if (record.claimed) out.push({source: 'historial', weight: record.right / record.claimed >= 0.8 && record.claimed >= 5 ? 'media' : 'débil',
    text: `Cuando ha dicho «${name}» y le has respondido, acertó ${record.right} de ${record.claimed} (uso, no prueba independiente).`});
  const top = record.confusedWith[0];
  if (top) out.push({source: 'historial', weight: 'contra', text: `Lo ha confundido ${top[1]} ${top[1] === 1 ? 'vez' : 'veces'} con «${conceptName(top[0]) ?? '?'}».`});
  const {confirmed, hypotheses} = factsAbout(id);
  if (confirmed.length) out.push({source: 'semantica', weight: 'débil', text: 'Sabe (confirmado): ' + confirmed.slice(0, 3).map(f => f.relation.replace(/_/g, ' ') + ' ' + f.object).join('; ') + '.'});
  if (hypotheses.length) out.push({source: 'hipotesis', weight: 'débil', text: 'Sin verificar: ' + hypotheses.slice(0, 2).map(f => f.relation.replace(/_/g, ' ') + ' ' + f.object).join('; ') + '.'});
  if (context.detector) {
    const agrees = [...confirmed, ...hypotheses].some(f => f.object.toLocaleLowerCase('es').includes(context.detector!.toLocaleLowerCase('es'))) ||
      name.toLocaleLowerCase('es').includes(context.detector.toLocaleLowerCase('es'));
    out.push({source: 'detector', weight: agrees ? 'media' : 'débil', text: agrees ? `El detector genérico también ve «${context.detector}», coherente con lo que sabe.`
      : `El detector genérico ve «${context.detector}» (no decide: solo conoce 80 categorías fijas).`});
  }
  if (context.ocr) out.push({source: 'texto', weight: 'débil', text: `Texto leído cerca: «${context.ocr.slice(0, 60)}».`});
  const negatives = liveExamples.value.filter(e => e.conceptId === id && e.negative).length;
  if (negatives) out.push({source: 'limite', weight: 'media', text: `Tiene ${negatives} ${negatives === 1 ? 'ejemplo' : 'ejemplos'} de lo que no es «${name}».`});
  return out;
}
