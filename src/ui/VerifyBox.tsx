// Segunda opinión de Mistral sobre lo que el reconocimiento local afirma o casi afirma (modo «verify», axiom-edge-9).
// Medido en Open Images validación: confirma candidatos dudosos y sube el recall de 0,13 a 0,27 con precisión 0,95 (banda 3, 15 candidatos).
// La imagen sale con las personas tapadas; si no se puede comprobar, no sale.
import {useState} from 'preact/hooks';
import {still, online, toast} from '../app/state.ts';
import {draw} from '../camera/camera.ts';
import {tracks, lastMedia, latestFrame} from '../perception/live.ts';
import {vocabCandidates} from '../perception/experimental.ts';
import {currentUser, formatMicroUsd, type VerifyAnswer} from '../cloud/client.ts';

/** Candidatos: lo que el vocabulario abierto afirma o casi afirma y lo que ve el detector (nunca personas). */
export function currentCandidates() {
  const fromVocab = lastMedia && Date.now() - lastMedia.at < 8000 ? vocabCandidates(lastMedia.vec, 3, 15) : [];
  const fromDetector = tracks.value.map(t => t.name).filter(Boolean).map(name => ({name, sure: true}));
  const seen = new Set<string>();
  return [...fromVocab, ...fromDetector].filter(c => !seen.has(c.name) && seen.add(c.name)).slice(0, 15);
}

export function VerifyBox({onPick}: {onPick?: (name: string) => void}) {
  const [candidates] = useState(currentCandidates);
  const [check, setCheck] = useState<{answer: VerifyAnswer; cost: number | null} | null>(null);
  const [busy, setBusy] = useState(false);
  if (!candidates.length) return null;
  const doubtful = candidates.filter(c => !c.sure).length;

  async function run() {
    setBusy(true);
    try {
      const src = still.value ?? latestFrame;
      if (!src) throw new Error('No hay imagen que comprobar.');
      const canvas = draw(src, null, 768);
      const {anonymizeCanvas} = await import('../perception/people.ts');
      if (!(await anonymizeCanvas(canvas))) throw new Error('No se pudo comprobar que no haya personas reconocibles; la imagen no se envía.');
      const {cleanJpegSegments} = await import('../intelligence/jpeg.ts');
      const {verifyRemote} = await import('../cloud/client.ts');
      const res = await verifyRemote(cleanJpegSegments(canvas.toDataURL('image/jpeg', 0.82)), candidates.map(c => c.name));
      setCheck({answer: res.answer, cost: res.cost});
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setBusy(false); }
  }

  if (!check) {
    const canUse = Boolean(currentUser() && online.value);
    return <div class="verify-box">
      <p class="faint">{doubtful ? `Hay ${doubtful} ${doubtful === 1 ? 'cosa que AXIOM no se atreve' : 'cosas que AXIOM no se atreve'} a confirmar.` : 'Puedes pedir una segunda opinión sobre lo que ve.'}</p>
      <button class="btn small" disabled={busy || !canUse} onClick={() => void run()}>{busy ? 'Comprobando…' : 'Comprobar con Mistral'}</button>
      {!canUse && <p class="faint">Necesita conexión y haber iniciado sesión en Ajustes.</p>}
    </div>;
  }
  const a = check.answer;
  return <div class="verify-box verify-result" role="status">
    {a.presentes.length > 0
      ? <p><strong>Se ve:</strong> {a.presentes.map(n => onPick
        ? <button key={n} type="button" class="also-tag" onClick={() => onPick(n)}>{n}</button>
        : <span key={n} class="also-tag">{n}</span>)}</p>
      : <p>Mistral no confirma ninguno de los candidatos.</p>}
    {a.dudosos.length > 0 && <p class="faint">Quizá: {a.dudosos.join(', ')}</p>}
    {a.principal && <p class="faint">Lo principal: {a.principal}{a.escena ? ` · ${a.escena}` : ''}</p>}
    {a.nota && <p class="faint">{a.nota}</p>}
    <p class="faint num">Comprobado por Mistral{check.cost != null ? ` · ${formatMicroUsd(check.cost)}` : ''}</p>
  </div>;
}
