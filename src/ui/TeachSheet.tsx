// Enseñar: nombrar lo que hay en el foco y capturar varias vistas mientras el usuario gira el objeto.
// El usuario verifica siempre lo que se aprende; nada entra en la memoria sin su confirmación.
import {useEffect, useRef, useState} from 'preact/hooks';
import type {VideoRef} from './Sheets.tsx';
import {Sheet} from './Sheets.tsx';
import {still, captureGroup, toast, sheetArg, close} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {focus, embedRegion} from '../perception/live.ts';
import {draw, dataUrl, sharpness} from '../camera/camera.ts';
import {liveConcepts, liveExamples, teach, findConcept, extractor, type TeachResult} from '../memory/knowledge.ts';
import {CaptureSelector, borderHistogram, captureTuning} from '../learning/capture.ts';
import {embed} from '../perception/workers.ts';
import {bitmap} from '../camera/camera.ts';
import {decode} from '../learning/vec.ts';
import {modelStates} from '../perception/models.ts';
import {prepareExtractor} from '../perception/workers.ts';
import {IconCheck} from './icons.tsx';
import type {ConceptKind} from '../core/types.ts';
import type {Vec} from '../learning/vec.ts';

import {priorName} from '../perception/experimental.ts';

const target = captureTuning.target;

export function TeachSheet({videoRef}: {videoRef: VideoRef}) {
  const f = focus.value;
  const priorSuggestion = f?.recognition?.prior?.classId ? priorName(f.recognition.prior.classId) : '';
  const suggestion = sheetArg.value ?? f?.recognition?.name ?? f?.recognition?.bestName ?? priorSuggestion ?? '';
  const [name, setName] = useState(suggestion);
  const [kind, setKind] = useState<ConceptKind>(findConcept(suggestion)?.kind ?? 'instance');
  const [negative, setNegative] = useState(false);
  const [views, setViews] = useState<{vector: Vec; flipped: Vec; thumb?: string; sharp: number}[]>([]);
  const [progress, setProgress] = useState<ReturnType<CaptureSelector['status']> | null>(null);
  const [pulse, setPulse] = useState(0);
  const [capturing, setCapturing] = useState(false);
  const [result, setResult] = useState<TeachResult | null>(null);
  const [error, setError] = useState('');
  const stopRef = useRef(false);
  const model = modelStates.value['dinov2s'];
  const isStill = Boolean(still.value);

  useEffect(() => () => { stopRef.current = true; }, []);
  useEffect(() => { void prepareExtractor().catch(e => setError((e as Error).message)); }, []);

  /**
   * Captura guiada: analiza fotogramas en el dispositivo mientras el usuario gira el objeto y conserva solo las
   * vistas nítidas y nuevas. No guarda vídeo: lo descartado no sale de la memoria del navegador.
   */
  async function capture() {
    setError('');
    setCapturing(true);
    stopRef.current = false;
    const source = still.value ?? videoRef.current!;
    const collected: typeof views = [...views];
    const known = findConcept(name);
    const existing = known ? liveExamples.value.filter(e => e.conceptId === known.id && !e.negative && e.vectors[extractor]).map(e => decode(e.vectors[extractor]!)) : [];
    const selector = new CaptureSelector([...existing, ...collected.map(v => v.vector)]);
    const started = performance.now();
    try {
      do {
        let box = focus.value?.box ?? f?.box;
        // Justo al cargar una foto o arrancar la cámara el visor tarda un ciclo en fijar el foco: se espera un poco.
        for (let i = 0; !box && i < 30 && !stopRef.current; i++) { await new Promise(res => setTimeout(res, 100)); box = focus.value?.box; }
        if (!box) throw new Error('No hay nada en el foco.');
        const {vector, crop} = await embedRegion(source, box, false);
        const small = draw(crop, null, 48);
        const border = borderHistogram(small.getContext('2d')!.getImageData(0, 0, small.width, small.height).data, small.width);
        const sharp = sharpness(crop);
        const r = isStill ? {verdict: 'accepted' as const, novel: false} : selector.consider({vector, sharpness: sharp, border});
        if (r.verdict === 'accepted') {
          // Solo las vistas elegidas se codifican también en espejo (el aumento con el que se midió el método).
          const {vectors} = await embed([await bitmap(crop)], true);
          const thumb = settings.value.saveThumbs ? await dataUrl(draw(crop, null, 160), 0.78) : undefined;
          collected.push({vector, flipped: vectors[1]!, sharp, ...(thumb ? {thumb} : {})});
          setViews([...collected]);
          if (r.novel) setPulse(p => p + 1);
        }
        setProgress(selector.status());
        if (isStill) break;
        await new Promise(res => setTimeout(res, 120));
      } while (!stopRef.current && !selector.status().enough && performance.now() - started < 30_000);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCapturing(false);
    }
  }

  async function save() {
    setError('');
    try {
      // Las vistas ya vienen filtradas (nitidez, redundancia) por el selector de captura.
      const r = await teach(name, kind, views.map(v => ({vector: v.vector, flipped: v.flipped, ...(v.thumb ? {thumb: v.thumb} : {})})),
        {group: captureGroup.value, negative});
      setResult(r);
      setViews([]);
      setProgress(null);
      if (r.added) toast((negative ? 'Aprendido que esto no es «' : (r.added === 1 ? 'Aprendida 1 vista de «' : 'Aprendidas ' + r.added + ' vistas de «')) + r.concept.name + '»', 'success');
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const existing = findConcept(name);
  const ready = model?.status === 'ready';
  const quickNames = [...new Set([
    priorSuggestion,
    f?.label ?? '',
    ...liveConcepts.value.slice(0, 5).map(c => c.name),
  ].filter(Boolean))].slice(0, 5);

  return (
    <Sheet title={negative ? 'Esto no es…' : 'Enseñar'}>
      {result ? <Result result={result} onMore={() => setResult(null)} /> : <>
        <div class="field">
          <label for="teach-name">{negative ? '¿Con qué concepto se confunde?' : '¿Qué es?'}</label>
          <input id="teach-name" class="input" list="concept-names" value={name} maxLength={60} autoComplete="off"
            placeholder="Por ejemplo: mi taza azul" onInput={e => setName((e.target as HTMLInputElement).value)} />
          <datalist id="concept-names">{liveConcepts.value.map(c => <option key={c.id} value={c.name} />)}</datalist>
          {quickNames.length > 0 && <div class="quick-chips" role="group" aria-label="Sugerencias rápidas">
            {quickNames.map(q => <button key={q} type="button" class="quick-chip" aria-pressed={name.trim().toLowerCase() === q.toLowerCase()}
              onClick={() => setName(q)}>{q}</button>)}
          </div>}
          {existing && <p class="faint">Se añadirá a «{existing.name}».</p>}
        </div>

        {!existing && !negative && <div class="field">
          <span class="label">¿Cómo quieres recordarlo?</span>
          <div class="segmented" role="group" aria-label="Tipo de concepto">
            <button type="button" aria-pressed={kind === 'instance'} onClick={() => setKind('instance')}>Solo este objeto</button>
            <button type="button" aria-pressed={kind === 'category'} onClick={() => setKind('category')}>Cualquiera de su tipo</button>
          </div>
        </div>}

        <div class="card" style={{justifyItems: 'center', textAlign: 'center'}}>
          <Ring value={views.length / (isStill ? 1 : target)} label={views.length + (isStill ? '' : ' / ' + target)} />
          <p class="muted">{!ready && model?.status === 'downloading' ? 'Preparando motor (' + Math.round(model.progress * 100) + ' %)…'
            : capturing ? (progress?.novel ? 'Buen ángulo, sigue girándolo…' : 'Gira el objeto despacio…')
            : isStill ? 'Pulsa para capturar el objeto enfocado.' : 'Gira el objeto desde varios ángulos para reconocerlo bien.'}</p>
          <div class="row">
            {capturing ? <button type="button" class="btn" onClick={() => { stopRef.current = true; }}>Detener</button>
              : <button type="button" class="btn" disabled={!ready && model?.status !== 'absent'} onClick={capture}>{views.length ? 'Capturar más' : 'Capturar vistas'}</button>}
            {views.length > 0 && !capturing && <button type="button" class="btn ghost small" onClick={() => setViews([])}>Descartar</button>}
          </div>
        </div>

        {progress && !isStill && <div class="capture-stats num" aria-live="polite">
          <span key={pulse} class={pulse ? 'novel-pulse' : ''}>{progress.chosen} vistas buenas · {progress.novel} ángulos nuevos</span>
          {progress.advice.map((a, i) => <p key={i} class={i === progress.advice.length - 1 && progress.enough ? 'ok' : 'faint'}>{a}</p>)}
        </div>}

        {views.some(v => v.thumb) && <div class="row" aria-label="Vistas capturadas">{views.map((v, i) => v.thumb && <img key={i} class="thumb" src={v.thumb} alt="" />)}</div>}
        {error && <p role="alert" style={{color: 'var(--danger)'}}>{error}</p>}

        <button class="btn primary" disabled={!name.trim() || !views.length || capturing} onClick={save}><IconCheck />Guardar en la memoria</button>

        <details class="panel">
          <summary>Opciones de aprendizaje</summary>
          <div class="panel-body">
            <label class="check"><input type="checkbox" checked={negative} onChange={e => setNegative((e.target as HTMLInputElement).checked)} />
              <span>Esto <b>no</b> es lo que escribo<br /><span class="faint">Útil cuando AXIOM confunde un objeto parecido con otro tuyo.</span></span></label>
          </div>
        </details>
      </>}
    </Sheet>
  );
}

function Ring({value, label}: {value: number; label: string}) {
  const r = 38, c = 2 * Math.PI * r;
  return <div style={{position: 'relative', width: '88px', height: '88px', display: 'grid', placeItems: 'center'}}>
    <svg class="ring" viewBox="0 0 88 88" style={{position: 'absolute', inset: 0}}><circle class="track" cx="44" cy="44" r={r} />
      <circle class="value" cx="44" cy="44" r={r} stroke-dasharray={c} stroke-dashoffset={c * (1 - Math.min(1, value))} /></svg>
    <strong class="num" style={{fontSize: '18px'}}>{label}</strong>
  </div>;
}

function Result({result, onMore}: {result: TeachResult; onMore: () => void}) {
  return <>
    <div class="stats">
      <div><strong>{result.added}</strong><span>vistas nuevas</span></div>
      <div><strong>{result.redundant}</strong><span>repetidas</span></div>
      <div><strong>{result.conflicts.length}</strong><span>confusiones</span></div>
    </div>
    {result.redundant > 0 && <p class="faint">Las vistas repetidas casi no aportan y no se guardan: cambia de ángulo, distancia o luz.</p>}
    {result.advice.length > 0 && <div class="section"><h3>Para que lo reconozca mejor</h3>
      <ul class="bullets">{result.advice.map((a, i) => <li key={i}>{a}</li>)}</ul></div>}
    <div class="row"><button class="btn grow" onClick={onMore}>Enseñar más</button><button class="btn primary grow" onClick={close}>Listo</button></div>
  </>;
}
