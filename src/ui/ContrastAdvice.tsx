// Mistral como supervisor de una confusión: propone qué rasgos visibles separan dos conceptos y qué vistas
// enseñar. Solo texto (los dos nombres), con vista previa exacta y envío manual. La propuesta no cambia la
// memoria: el usuario la comprueba enseñando esas vistas y la evaluación local decide si ha servido.
import {useState} from 'preact/hooks';
import {analyze, cloudConfigured, currentUser, CloudError, formatMicroUsd} from '../cloud/client.ts';
import {journal} from '../memory/db.ts';
import {conceptName} from '../memory/knowledge.ts';
import {open, close} from '../app/state.ts';
import type {AssistantAnswer} from '../core/types.ts';

export function contrastQuestion(a: string, b: string) {
  return `Un reconocedor visual local confunde «${a}» con «${b}». ¿Qué rasgos visibles suelen distinguirlos y desde qué vistas, distancias o fondos conviene enseñarle ejemplos de cada uno para separarlos? Responde con rasgos observables y breves; si no se pueden distinguir a simple vista, dilo.`;
}

export function ContrastAdvice({conceptId, otherId}: {conceptId: string; otherId: string}) {
  const [stage, setStage] = useState<'idle' | 'preview' | 'sending' | 'done'>('idle');
  const [answer, setAnswer] = useState<{a: AssistantAnswer; model: string; cost: number | null} | null>(null);
  const [error, setError] = useState('');
  if (!cloudConfigured || !currentUser()) return null;
  const a = conceptName(conceptId) ?? '?', b = conceptName(otherId) ?? '?';
  const question = contrastQuestion(a, b);

  async function sendIt() {
    setStage('sending'); setError('');
    try {
      const r = await analyze({mode: 'chat', question, history: []});
      setAnswer({a: r.answer, model: r.model, cost: r.cost});
      await journal({kind: 'assistant', detail: {mode: 'contrast', model: r.model, cost: r.cost, cached: r.cached}});
      setStage('done');
    } catch (e) {
      setError(e instanceof CloudError ? e.message : 'No se pudo consultar: ' + (e as Error).message);
      setStage('preview');
    }
  }

  if (stage === 'idle') return <button class="btn ghost small" onClick={() => setStage('preview')}>¿Cómo distinguirlos?</button>;
  return <div class="card contrast">
    {stage !== 'done' && <>
      <p class="faint">Se enviará a Mistral solo este texto, con los nombres de los dos conceptos y sin imagen. Consume una pequeña parte del presupuesto.</p>
      <pre class="ocr">{question}</pre>
      {error && <p role="alert" style={{color: 'var(--danger)'}}>{error}</p>}
      <div class="row">
        <button class="btn primary small" disabled={stage === 'sending'} onClick={sendIt}>{stage === 'sending' ? 'Consultando…' : 'Enviar'}</button>
        <button class="btn ghost small" disabled={stage === 'sending'} onClick={() => setStage('idle')}>Cancelar</button>
      </div>
    </>}
    {stage === 'done' && answer && <div role="status">
      <p>{answer.a.refusal || answer.a.answer}</p>
      {(answer.a.grounding?.length ?? 0) > 0 && <ul class="bullets">{answer.a.grounding!.map((g, i) => <li key={i}>{g}</li>)}</ul>}
      <p class="faint">Es una propuesta (confianza {answer.a.confidence ?? '—'}), no un hecho: no se guarda. Compruébala enseñando esas vistas y mide con «Evaluar».</p>
      <p class="faint num">{answer.model}{answer.cost !== null ? ` · ${formatMicroUsd(answer.cost)}` : ''}</p>
      <div class="row">
        <button class="btn small" onClick={() => { close(); open('teach', a); }}>Enseñar «{a}»</button>
        <button class="btn small" onClick={() => { close(); open('teach', b); }}>Enseñar «{b}»</button>
      </div>
    </div>}
  </div>;
}
