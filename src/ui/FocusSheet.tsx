// Interpretación del objeto enfocado: qué cree AXIOM, por qué, y respuesta inmediata del usuario.
// La hoja es compacta para no tapar la cámara. Se congela la interpretación al abrirla: el usuario responde
// exactamente a lo que vio, aunque la imagen siga moviéndose.
import {useEffect, useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {open, close, captureGroup, toast} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {focus, lastObserved, tracks} from '../perception/live.ts';
import {VerifyBox} from './VerifyBox.tsx';
import {bitmap, dataUrl, draw} from '../camera/camera.ts';
import {embed} from '../perception/workers.ts';
import {recentScene} from '../perception/depth.ts';
import {giveFeedback, recognize, liveConcepts, findConcept, conceptName, concepts, type FeedbackResult} from '../memory/knowledge.ts';
import {explain, type Evidence} from '../memory/explain.ts';
import {priorVisual} from '../perception/experimental.ts';
import type {ConceptKind, FeedbackVerdict} from '../core/types.ts';
import {IconCheck} from './icons.tsx';
import {num} from '../intelligence/es.ts';

const weightText: Record<Evidence['weight'], string> = {fuerte: 'a favor', media: 'a favor', débil: 'indicio', contra: 'en contra'};
const sourceText: Record<Evidence['source'], string> = {visual: 'Apariencia', historial: 'Historial', semantica: 'Conocimiento', detector: 'Detector', texto: 'Texto', hipotesis: 'Hipótesis', limite: 'Límites'};

export function FocusSheet() {
  const [frozen] = useState(() => {
    const f = focus.value;
    const rec = f?.recognition ?? null;
    const observed = lastObserved && rec && Math.abs(lastObserved.at - rec.at) < 1500 ? lastObserved : null;
    return {rec, observed, label: f?.label ?? null};
  });
  const {rec, observed} = frozen;
  const [mode, setMode] = useState<'ask' | 'other' | 'done'>('ask');
  const [why, setWhy] = useState(false);
  const [name, setName] = useState('');
  const [kind, setKind] = useState<ConceptKind>('instance');
  const [result, setResult] = useState<(FeedbackResult & {after: {name: string | null; score: number}}) | null>(null);
  const [busy, setBusy] = useState(false);
  const [thumb, setThumb] = useState<string | null>(null);
  useEffect(() => { if (observed) void dataUrl(draw(observed.crop, null, 160), 0.78).then(setThumb); }, []);

  if (!rec || !observed) return <Sheet title="Interpretación" compact>
    <p class="muted">Apunta a un objeto y espera a que AXIOM lo interprete; después toca su etiqueta.</p>
  </Sheet>;

  const claimed = rec.conceptId ? rec.name : null;
  const suggestion = !rec.conceptId && rec.bestName && rec.score > rec.threshold - 0.1 ? rec.bestName : null;
  const visual = !claimed ? priorVisual(rec.prior, null) : null;
  const parentId = rec.conceptId ? concepts.value.find(c => c.id === rec.conceptId)?.parentId ?? null : null;
  const parentName = conceptName(parentId);

  async function answer(verdict: FeedbackVerdict, corrected?: {name: string; kind: ConceptKind}) {
    setBusy(true);
    try {
      const {vectors} = await embed([await bitmap(observed!.crop)], true);
      const t = settings.value.saveThumbs && thumb ? thumb : undefined;
      const decision = {conceptId: rec!.conceptId, best: rec!.best, second: rec!.second, score: rec!.score, margin: rec!.margin, threshold: rec!.threshold,
        reason: rec!.reason as 'accepted'};
      const r = await giveFeedback({vector: observed!.vector, flipped: vectors[1]!, group: captureGroup.value, ...(t ? {thumb: t} : {})}, decision, verdict, corrected);
      // Consecuencia inmediata: la misma vista, decidida con la memoria ya actualizada.
      const after = recognize(observed!.vector);
      setResult({...r, after: {name: after.name, score: after.score}});
      setMode('done');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setBusy(false); }
  }

  const scene = recentScene();
  const evidence = why ? explain(rec, {detector: frozen.label ?? (tracks.value[0]?.name || null), ocr: scene?.text ?? null}) : [];

  const humanSummary = claimed
    ? ((rec.score - rec.threshold > 0.12 && rec.margin > 0.08) ? 'Reconocido con seguridad' : 'Coincidencia probable')
    : visual ? `Sugerencia visual: ${visual.name}` : rec.bestName ? `Lo más parecido en tu memoria: ${rec.bestName}` : 'Aún no está en tu memoria';

  return (
    <Sheet title="Interpretación" compact>
      <div class="interp">
        {thumb ? <img class="thumb" src={thumb} alt="" /> : <span class="thumb" />}
        <div class="grow">
          <div class="answer-title">{claimed ?? (suggestion ? '¿' + suggestion + '?' : visual ? visual.text : 'No lo conozco')}</div>
          <p class="faint">{humanSummary}</p>
        </div>
      </div>
      {!claimed && (rec.tags?.length ?? 0) > 0 && <div class="also-see">
        <span class="also-label">También veo</span>
        <div class="also-tags">{rec.tags!.map(t => <button key={t.id} type="button" class="also-tag" disabled={busy}
          aria-label={`Usar «${t.name}» como nombre`}
          onClick={() => { setName(t.name); setKind(findConcept(t.name)?.kind ?? 'category'); setMode('other'); }}>{t.name}</button>)}</div>
      </div>}

      <VerifyBox onPick={n => { setName(n); setKind(findConcept(n)?.kind ?? 'category'); setMode('other'); }} />

      {mode === 'ask' && <>
        {claimed && <div class="choices">
          <button class="btn primary" disabled={busy} onClick={() => answer('correct')}><IconCheck />Correcto</button>
          <button class="btn" disabled={busy} onClick={() => answer('wrong')}>Incorrecto</button>
          <button class="btn" disabled={busy} onClick={() => setMode('other')}>Es otra cosa…</button>
          {parentName && <button class="btn" disabled={busy} onClick={() => answer('category-only')}>Es un/a {parentName}, pero no este</button>}
          <button class="btn ghost" disabled={busy} onClick={() => answer('unsure')}>No estoy seguro</button>
        </div>}
        {!claimed && <div class="choices">
          {suggestion && <button class="btn primary" disabled={busy} onClick={() => answer('corrected', {name: suggestion, kind: findConcept(suggestion)?.kind ?? 'instance'})}><IconCheck />Sí, es {suggestion}</button>}
          {!suggestion && visual && <button class="btn primary" disabled={busy} onClick={() => answer('corrected', {name: visual.name, kind: findConcept(visual.name)?.kind ?? 'category'})}><IconCheck />Guardar como «{visual.name}»</button>}
          <button class="btn" disabled={busy} onClick={() => setMode('other')}>{suggestion || visual ? 'No, es otra cosa…' : 'Es…'}</button>
          <button class="btn" disabled={busy} onClick={() => answer('unknown-ok')}>No es nada que conozca</button>
          <button class="btn ghost" disabled={busy} onClick={() => answer('unsure')}>No estoy seguro</button>
        </div>}
      </>}

      {mode === 'other' && <div class="card">
        <div class="field"><label for="focus-name">¿Qué es?</label>
          <input id="focus-name" class="input" list="focus-names" value={name} maxLength={60} autoComplete="off" placeholder="Por ejemplo: calculadora científica"
            onInput={e => setName((e.target as HTMLInputElement).value)} />
          <datalist id="focus-names">{liveConcepts.value.map(c => <option key={c.id} value={c.name} />)}</datalist></div>
        {!findConcept(name) && name.trim() && <div class="segmented" role="group" aria-label="Tipo">
          <button type="button" aria-pressed={kind === 'instance'} onClick={() => setKind('instance')}>Este objeto</button>
          <button type="button" aria-pressed={kind === 'category'} onClick={() => setKind('category')}>Su tipo</button></div>}
        <div class="row"><button class="btn primary grow" disabled={!name.trim() || busy} onClick={() => answer('corrected', {name, kind: findConcept(name)?.kind ?? kind})}>Corregir</button>
          <button class="btn ghost" onClick={() => setMode('ask')}>Cancelar</button></div>
      </div>}

      {mode === 'done' && result && <div class="card" role="status">
        <p>{result.plan.explanation}</p>
        {result.created.length > 0 && <p class="faint num">Ahora esta vista se interpreta como: {result.after.name ? `«${result.after.name}»` : 'desconocida'}.</p>}
        {result.plan.contradictions.length > 0 && <button class="btn small" onClick={() => open('evolution')}>Revisar contradicción</button>}
        <div class="row">
          {result.truthName && <button class="btn small" onClick={() => { close(); open('teach', result.truthName); }}>Enseñar más vistas</button>}
          <button class="btn primary small grow" onClick={close}>Listo</button>
        </div>
      </div>}

      <div class="row">
        <button class="btn ghost small" aria-expanded={why} onClick={() => setWhy(!why)}>{why ? 'Ocultar detalles' : '¿Por qué?'}</button>
        <button class="btn ghost small" onClick={() => open('assistant')}>Preguntar a Mistral</button>
        {(rec.conceptId ?? rec.best) && <button class="btn ghost small" onClick={() => open('concept', (rec.conceptId ?? rec.best)!)}>Ver en memoria</button>}
      </div>
      {why && <>
        <p class="faint num">{claimed ? `Similitud ${num(rec.score, 2)} · umbral ${num(rec.threshold, 2)}` : rec.bestName ? `Mejor similitud: ${rec.bestName} (${num(rec.score, 2)})` : 'Sin coincidencias'}
          {rec.observations && rec.observations > 1 ? ` · ${rec.votes} de ${rec.observations} vistas coinciden` : ''}</p>
        <ul class="evidence">{evidence.map((e, i) => <li key={i} class={'w-' + (e.weight === 'contra' ? 'contra' : e.weight === 'débil' ? 'weak' : 'pro')}>
          <span class="src">{sourceText[e.source]} · {weightText[e.weight]}</span>{e.text}</li>)}</ul>
      </>}
    </Sheet>
  );
}
