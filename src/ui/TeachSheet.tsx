// Enseñar: nombrar lo que hay en el foco y capturar varias vistas mientras el usuario gira el objeto.
// El usuario verifica siempre lo que se aprende; nada entra en la memoria sin su confirmación.
import {useEffect, useRef, useState} from 'preact/hooks';
import type {VideoRef} from './Sheets.tsx';
import {Sheet} from './Sheets.tsx';
import {still, captureGroup, toast, sheetArg, close} from '../app/state.ts';
import {settings} from '../app/settings.ts';
import {focus, embedRegion} from '../perception/live.ts';
import {draw, dataUrl, sharpness} from '../camera/camera.ts';
import {liveConcepts, teach, findConcept, type TeachResult} from '../memory/knowledge.ts';
import {modelStates} from '../perception/models.ts';
import {prepareExtractor} from '../perception/workers.ts';
import {IconCheck} from './icons.tsx';
import type {ConceptKind} from '../core/types.ts';
import type {Vec} from '../learning/vec.ts';

const target = 8;

export function TeachSheet({videoRef}: {videoRef: VideoRef}) {
  const f = focus.value;
  const suggestion = sheetArg.value ?? f?.recognition?.name ?? f?.recognition?.bestName ?? '';
  const [name, setName] = useState(suggestion);
  const [kind, setKind] = useState<ConceptKind>(findConcept(suggestion)?.kind ?? 'instance');
  const [negative, setNegative] = useState(false);
  const [views, setViews] = useState<{vector: Vec; flipped: Vec; thumb?: string; sharp: number}[]>([]);
  const [capturing, setCapturing] = useState(false);
  const [result, setResult] = useState<TeachResult | null>(null);
  const [error, setError] = useState('');
  const stopRef = useRef(false);
  const model = modelStates.value['dinov2s'];
  const isStill = Boolean(still.value);

  useEffect(() => () => { stopRef.current = true; }, []);
  useEffect(() => { void prepareExtractor().catch(e => setError((e as Error).message)); }, []);

  async function capture() {
    setError('');
    setCapturing(true);
    stopRef.current = false;
    const source = still.value ?? videoRef.current!;
    const collected: typeof views = [...views];
    try {
      const count = isStill ? 1 : target;
      for (let i = 0; i < count && !stopRef.current; i++) {
        const box = focus.value?.box ?? f?.box;
        if (!box) throw new Error('No hay nada en el foco.');
        const {vector, flipped, crop} = await embedRegion(source, box);
        const thumb = settings.value.saveThumbs ? await dataUrl(draw(crop, null, 160), 0.78) : undefined;
        collected.push({vector, flipped, sharp: sharpness(crop), ...(thumb ? {thumb} : {})});
        setViews([...collected]);
        if (!isStill) await new Promise(r => setTimeout(r, 320));
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setCapturing(false);
    }
  }

  async function save() {
    setError('');
    try {
      // Descarta vistas claramente movidas (menos de un tercio de la nitidez de la mejor).
      const best = Math.max(...views.map(v => v.sharp));
      const usable = views.filter(v => v.sharp >= best / 3);
      const r = await teach(name, kind, usable.map(v => ({vector: v.vector, flipped: v.flipped, ...(v.thumb ? {thumb: v.thumb} : {})})),
        {group: captureGroup.value, negative});
      setResult(r);
      setViews([]);
      if (r.added) toast((negative ? 'Aprendido que esto no es «' : (r.added === 1 ? 'Aprendida 1 vista de «' : 'Aprendidas ' + r.added + ' vistas de «')) + r.concept.name + '»', 'success');
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const existing = findConcept(name);
  const ready = model?.status === 'ready';

  return (
    <Sheet title={negative ? 'Esto no es…' : 'Enseñar'}>
      {result ? <Result result={result} onMore={() => setResult(null)} /> : <>
        <div class="field">
          <label for="teach-name">{negative ? '¿Con qué concepto se confunde?' : '¿Qué es?'}</label>
          <input id="teach-name" class="input" list="concept-names" value={name} maxLength={60} autoComplete="off"
            placeholder="Por ejemplo: mi taza azul" onInput={e => setName((e.target as HTMLInputElement).value)} />
          <datalist id="concept-names">{liveConcepts.value.map(c => <option key={c.id} value={c.name} />)}</datalist>
          {existing && <p class="faint">Se añadirá a «{existing.name}», que ya está en tu memoria.</p>}
        </div>
        {!existing && !negative && <div class="field">
          <span class="label">Tipo</span>
          <div class="segmented" role="group" aria-label="Tipo de concepto">
            <button aria-pressed={kind === 'instance'} onClick={() => setKind('instance')}>Este objeto concreto</button>
            <button aria-pressed={kind === 'category'} onClick={() => setKind('category')}>Cualquiera de su tipo</button>
          </div>
          <p class="faint">{kind === 'instance' ? 'Para distinguir tu objeto de otros parecidos, enséñale también los parecidos con «Esto no es».' : 'Para una categoría, enseña varios objetos distintos de ese tipo.'}</p>
        </div>}
        <label class="check"><input type="checkbox" checked={negative} onChange={e => setNegative((e.target as HTMLInputElement).checked)} />
          <span>Esto <b>no</b> es lo que escribo (corrige confusiones)</span></label>

        <div class="card" style={{justifyItems: 'center', textAlign: 'center'}}>
          <Ring value={views.length / (isStill ? 1 : target)} label={views.length + (isStill ? '' : ' / ' + target)} />
          <p class="muted">{!ready && model?.status === 'downloading' ? 'Descargando el motor de reconocimiento (' + Math.round(model.progress * 100) + ' %)…'
            : capturing ? 'Gira despacio el objeto dentro del visor…'
            : isStill ? 'Se usará la zona enfocada de la foto.' : 'Captura vistas desde varios ángulos. Mejor aún: repítelo otro día, con otra luz.'}</p>
          <div class="row">
            {capturing ? <button class="btn" onClick={() => { stopRef.current = true; }}>Detener</button>
              : <button class="btn" disabled={!ready && model?.status !== 'absent'} onClick={capture}>{views.length ? 'Capturar más' : 'Capturar vistas'}</button>}
            {views.length > 0 && !capturing && <button class="btn ghost small" onClick={() => setViews([])}>Descartar</button>}
          </div>
        </div>
        {views.some(v => v.thumb) && <div class="row" aria-label="Vistas capturadas">{views.map((v, i) => v.thumb && <img key={i} class="thumb" src={v.thumb} alt="" />)}</div>}
        {error && <p role="alert" style={{color: 'var(--danger)'}}>{error}</p>}
        <button class="btn primary" disabled={!name.trim() || !views.length || capturing} onClick={save}><IconCheck />Guardar en la memoria</button>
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
