// Revisión completa del vídeo por Mistral: banda de cobertura medible, tramos con su memoria, segunda revisión de lo
// dudoso y lo que el detector local no vio. Cada observación salta a su instante de la grabación.
import {useEffect, useRef, useState} from 'preact/hooks';
import type {SessionRecord} from '../intelligence/types.ts';
import {
  coverageOf, estimateRemaining, missedByLocal, planReview, runReview, type Coverage, type ReviewState,
} from '../intelligence/review.ts';
import {formatMicroUsd} from '../cloud/client.ts';
import {toast} from '../app/state.ts';

/** Duración real del vídeo (la sesión puede cubrir solo un recorte); la revisión debe abarcar el vídeo entero. */
export const reviewDuration = (s: SessionRecord) => Math.max(s.durationSec, s.videoMeta?.totalDurationSec ?? 0, s.videoScan?.durationSec ?? 0);

const fmt = (s: number) => (s >= 60 ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}` : `${s.toFixed(1).replace('.', ',')} s`);

/** Banda temporal: tramos revisados (sólido), segunda revisión (marca) y huecos sin evidencia (rayado). Tocable. */
export function CoverageStrip({state, cov, onJump}: {state: ReviewState; cov: Coverage; onJump: (sec: number) => void}) {
  const d = Math.max(0.1, state.durationSec);
  const pct = (x: number) => `${(x / d) * 100}%`;
  return (
    <div class="cov-strip" role="img" aria-label={`Revisión: ${cov.segmentsDone} de ${cov.segments} tramos, cobertura estimada ${Math.round(cov.fraction * 100)} % de ${fmt(d)}`}>
      <div class="cov-track">
        {cov.gaps.map(([a, b], i) => <span key={'g' + i} class="cov-gap" style={{left: pct(a), width: pct(b - a)}} />)}
        {cov.reviewedIntervals.map(([a, b], i) => <span key={'r' + i} class="cov-done" style={{left: pct(a), width: pct(b - a)}} />)}
        {state.batches.filter(b => b.pass === 2 && b.status === 'hecho').map(b => (
          <span key={'p' + b.index} class="cov-second" style={{left: pct(b.startSec), width: pct(Math.max(0.2, b.endSec - b.startSec))}} />
        ))}
        {state.batches.filter(b => !b.pass).map(b => (
          <button type="button" key={'b' + b.index} class={'cov-seg is-' + b.status} style={{left: pct(b.startSec), width: pct(Math.max(0.2, b.endSec - b.startSec))}}
            aria-label={`Tramo ${b.index + 1}: ${fmt(b.startSec)} a ${fmt(b.endSec)}, ${b.status}`} onClick={() => onJump(b.startSec)} />
        ))}
      </div>
      <div class="cov-axis num" aria-hidden="true"><span>0 s</span><span>{fmt(d / 2)}</span><span>{fmt(d)}</span></div>
    </div>
  );
}

export function ReviewPanel({session, onJump, onSaved, onSynthesize, canUseCloud}: {
  session: SessionRecord;
  onJump: (sec: number, note: string) => void;
  onSaved: (s: SessionRecord) => void;
  onSynthesize: (state: ReviewState) => Promise<void>;
  canUseCloud: boolean;
}) {
  const [state, setState] = useState<ReviewState>(() => session.review ?? planReview(reviewDuration(session), session.videoScan?.samples ?? []));
  const [busy, setBusy] = useState(false);
  const [label, setLabel] = useState('');
  const stop = useRef(false);
  useEffect(() => { setState(session.review ?? planReview(reviewDuration(session), session.videoScan?.samples ?? [])); }, [session.id]);

  const cov = coverageOf(state);
  const firstPass = state.batches.filter(b => !b.pass);
  const pendingCost = estimateRemaining(state);
  const missed = missedByLocal(state);

  async function save(next: ReviewState) {
    const {liveSessions, updateSessionRecord} = await import('../intelligence/store.ts');
    const latest = liveSessions.value.find(x => x.id === session.id) ?? session;
    const rec = {...latest, review: structuredClone(next), updatedAt: Date.now()};
    await updateSessionRecord(rec);
    setState(structuredClone(next));
    onSaved(rec);
  }

  async function start() {
    if (!canUseCloud) { toast('Inicia sesión y conéctate para que Mistral revise el vídeo.', 'info'); return; }
    setBusy(true); stop.current = false;
    try {
      const [{buildContactSheets, ensureVideoScan}, {reviewSegmentRemote}] = await Promise.all([import('../intelligence/videoscan.ts'), import('../cloud/client.ts')]);
      setLabel('Preparando la cronología local…');
      const scanned = await ensureVideoScan(session).catch(() => session);
      const work: ReviewState = structuredClone(state);
      // El plan incorpora la cronología si aún no se había medido (muestreo adaptativo), sin tocar tramos ya hechos.
      const fresh = !work.batches.some(b => b.status === 'hecho') && scanned.videoScan ? planReview(reviewDuration(scanned), scanned.videoScan.samples) : work;
      await runReview(scanned, fresh, {
        sheets: (s, times) => buildContactSheets(s, {times, cols: 4, rows: 3, sheets: 4}),
        call: (q, c, imgs) => reviewSegmentRemote(q, c, imgs),
        save,
        onProgress: (_s, text) => setLabel(text),
        shouldContinue: () => !stop.current,
      });
      const c = coverageOf(fresh);
      toast(fresh.status === 'completa'
        ? `Revisión terminada: ${c.segmentsDone} tramos, ${c.framesSent} fotogramas vistos (${formatMicroUsd(c.costMicroUsd)}).`
        : `Revisión en pausa: ${c.segmentsDone} de ${c.segments} tramos. Puedes continuar cuando quieras.`, fresh.status === 'completa' ? 'success' : 'info', 6000);
    } catch (err) {
      toast((err as Error).message || 'No se pudo revisar el vídeo.', 'error');
    } finally { setBusy(false); setLabel(''); }
  }

  async function synthesize() {
    setBusy(true); setLabel('Mistral redacta el informe final con toda la revisión…');
    try { await onSynthesize(state); } finally { setBusy(false); setLabel(''); }
  }

  const started = state.batches.some(b => b.status !== 'pendiente');
  return (
    <section class="card review-card" aria-labelledby="review-title">
      <div class="row-between">
        <div>
          <h3 id="review-title" class="answer-title">Revisión completa</h3>
        </div>
        <span class={'status num ' + (state.status === 'completa' ? 'good' : '')}>{state.status === 'completa' ? 'Completa' : state.status === 'pausada' ? 'En pausa' : busy ? 'En curso' : 'Sin empezar'}</span>
      </div>
      <p class="muted">
        Mistral revisa el vídeo en {firstPass.length} {firstPass.length === 1 ? 'tramo' : 'tramos'}, con un fotograma cada {state.stepSec.toString().replace('.', ',')} s
        {state.adaptiveFrames ? ` y ${state.adaptiveFrames} más donde hay movimiento` : ''}, y vuelve sobre lo que queda dudoso.
        {state.staticSkipped ? ` Se ahorran ${state.staticSkipped} fotogramas de tramos en los que el dispositivo no midió cambios.` : ''} Las personas se envían tapadas.
      </p>
      <CoverageStrip state={state} cov={cov} onJump={s => onJump(s, 'Tramo de la revisión')} />
      <dl class="cov-stats num">
        <div><dt>Duración</dt><dd>{fmt(cov.durationSec)}</dd></div>
        <div><dt>Tramos revisados</dt><dd>{cov.segmentsDone} de {cov.segments}<small> · {fmt(cov.representedSec)} representados</small></dd></div>
        <div><dt>Fotogramas vistos</dt><dd>{cov.framesSent}<small>{cov.framesDiscarded ? ` · ${cov.framesDiscarded} sin enviar` : ''}</small></dd></div>
        <div><dt>Cobertura estimada</dt><dd>{Math.round(cov.fraction * 100)} %<small> (±{cov.radiusSec.toString().replace('.', ',')} s por fotograma)</small></dd></div>
        <div><dt>Sin analizar</dt><dd>{cov.gaps.length ? cov.gaps.map(([a, b]) => `${fmt(a)}–${fmt(b)}`).join(', ') : 'nada'}</dd></div>
        <div><dt>Coste</dt><dd>{formatMicroUsd(cov.costMicroUsd)}</dd></div>
      </dl>
      {cov.framesSent > 0 && (
        <p class="faint">
          Mistral ha visto fotogramas sueltos, no el vídeo continuo: uno cada {cov.meanSpacingSec.toString().replace('.', ',')} s de media y
          como mucho {cov.maxGapSec.toString().replace('.', ',')} s entre dos. Algo más breve que eso puede no aparecer en ninguno.
        </p>
      )}
      {label && <p class="faint" role="status">{label}</p>}
      <div class="row">
        {busy
          ? <button type="button" class="btn" onClick={() => { stop.current = true; setLabel('Se detendrá al terminar el tramo en curso…'); }}>Pausar</button>
          : state.status !== 'completa' && (
            <button type="button" class="btn primary" onClick={() => void start()}>
              {started ? 'Continuar la revisión' : 'Revisar el vídeo completo'} · ≈ {formatMicroUsd(pendingCost)}
            </button>
          )}
        {!busy && cov.segmentsDone > 0 && (
          <button type="button" class={'btn' + (state.status === 'completa' ? ' primary' : '')} onClick={() => void synthesize()}>
            Redactar el informe final{state.status !== 'completa' ? ` (${cov.segmentsDone} de ${cov.segments} tramos)` : ''}
          </button>
        )}
      </div>

      {cov.segmentsDone > 0 && (
        <ol class="review-list">
          {state.batches.filter(b => b.status === 'hecho').map(b => (
            <li key={b.index}>
              <button type="button" class="review-time num" onClick={() => onJump(b.startSec, b.result!.segment_summary)}>
                {fmt(b.startSec)}–{fmt(b.endSec)}{b.pass ? ' · 2.ª revisión' : ''}
              </button>
              <p>{b.result!.segment_summary}</p>
              {b.result!.observations.length > 0 && (
                <ul class="review-obs">
                  {b.result!.observations.slice(0, 6).map((o, i) => (
                    <li key={i}>
                      <button type="button" class="link-inline num" disabled={o.start_sec === ''} onClick={() => onJump(Number(o.start_sec), o.description)}>
                        {o.start_sec === '' ? '—' : fmt(Number(o.start_sec))}
                      </button>
                      <span class={'obs-kind is-' + o.novelty}>{o.novelty}</span> {o.description}
                    </li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ol>
      )}
      {missed.length > 0 && (
        <div class="review-missed">
          <h4>Lo que vio Mistral y el detector local no</h4>
          <ul class="chips-list">{missed.slice(0, 12).map(m => (
            <li key={m.name}><button type="button" class="quick-chip" onClick={() => m.first !== undefined && onJump(m.first, m.name)}>{m.name}{m.first !== undefined ? ` · ${fmt(m.first)}` : ''}</button></li>
          ))}</ul>
        </div>
      )}
    </section>
  );
}
