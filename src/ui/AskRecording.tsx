// Preguntas sobre una grabación ya analizada: respuestas con el segundo citado (salta al vídeo) y cifras comprobadas.
import {useEffect, useState} from 'preact/hooks';
import type {IntelligenceBriefing} from '../intelligence/briefing.ts';
import type {SessionRecord} from '../intelligence/types.ts';
import type {VideoAnswer} from '../intelligence/askvideo.ts';
import {currentUser, formatMicroUsd} from '../cloud/client.ts';
import {online} from '../app/state.ts';

interface Props {
  session: SessionRecord;
  brief: IntelligenceBriefing | null;
  onJump: (atSec: number | undefined, note: string) => void;
}

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;

export function AskRecording({session, brief, onJump}: Props) {
  const [question, setQuestion] = useState('');
  const [answers, setAnswers] = useState<VideoAnswer[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => { setAnswers([]); setError(''); }, [session.id]);

  const user = currentUser();
  const canAsk = Boolean(user) && online.value;

  const ask = async (e: Event) => {
    e.preventDefault();
    const q = question.trim();
    if (!q || busy || !canAsk) return;
    setBusy(true); setError('');
    try {
      const [{askRecording}, client] = await Promise.all([import('../intelligence/askvideo.ts'), import('../cloud/client.ts')]);
      const availability = client.mistralAvailability(await client.assistantStatus());
      if (!availability.ok) { setError(availability.reason ?? 'Mistral no está disponible.'); return; }
      const out = await askRecording(session, brief, q, answers, (qq, ctx, hist) => client.investigateRemote(qq, ctx, hist));
      setAnswers(prev => [...prev, out]);
      setQuestion('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'No se pudo preguntar.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div class="card ask-recording">
      <h3>Preguntar sobre esta grabación</h3>
      <p class="faint" style={{marginTop: 0}}>
        Responde con el informe y la cronología local, sin enviar imágenes. Cada segundo citado lleva al vídeo.
      </p>
      {answers.map((a, i) => (
        <div key={a.at} class="ask-turn" aria-label={`Respuesta ${i + 1}`}>
          <p class="ask-q"><strong>{a.question}</strong></p>
          {a.refusal ? <p class="muted">{a.refusal}</p> : <p class="ask-a">{a.answer}</p>}
          {a.findings.length > 0 && <ul class="ask-findings">{a.findings.map((f, j) => <li key={j}>{f}</li>)}</ul>}
          {a.citations.length > 0 && (
            <div class="row" style={{flexWrap: 'wrap', gap: '6px'}}>
              {a.citations.map((c, j) => (
                <button key={j} type="button" class="chip num" onClick={() => onJump(c.atSec, c.note)} title={c.note}>{fmt(c.atSec)}</button>
              ))}
            </div>
          )}
          <p class="faint num" style={{fontSize: '12px', margin: '6px 0 0'}}>
            Confianza {a.confidence}
            {a.unsupported.length ? ` · cifras sin respaldo en tus datos: ${a.unsupported.slice(0, 4).join(', ')}` : ' · cifras comprobadas'}
            {a.costMicroUsd != null ? ` · ${formatMicroUsd(a.costMicroUsd)}` : ''}
          </p>
        </div>
      ))}
      <form class="row" style={{gap: '8px'}} onSubmit={ask}>
        <label class="sr-only" htmlFor="ask-recording">Pregunta sobre la grabación</label>
        <input id="ask-recording" class="input grow" value={question} maxLength={600} disabled={!canAsk || busy}
          placeholder={canAsk ? 'Ej.: ¿cuándo aparece la taza y cuánto tiempo está?' : !user ? 'Inicia sesión para preguntar' : 'Sin conexión'}
          onInput={e => setQuestion((e.target as HTMLInputElement).value)} />
        <button class="btn" type="submit" disabled={!canAsk || busy || !question.trim()}>{busy ? 'Preguntando…' : 'Preguntar'}</button>
      </form>
      {error && <p role="alert" style={{color: 'var(--danger)', margin: '8px 0 0'}}>{error}</p>}
    </div>
  );
}
