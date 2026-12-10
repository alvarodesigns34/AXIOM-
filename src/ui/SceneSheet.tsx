// Escena: búsqueda de objetos aprendidos, profundidad relativa y lectura de texto. Todo en el dispositivo, bajo demanda.
import {useEffect, useRef, useState} from 'preact/hooks';
import {Sheet, type VideoRef} from './Sheets.tsx';
import {still, toast, open} from '../app/state.ts';
import {tracks, focus, reticle, enhanceForNight} from '../perception/live.ts';
import {liveConcepts} from '../memory/knowledge.ts';
import {estimateDepth, normalize, paint, closeness, describe, sceneInfo, type SceneObject} from '../perception/depth.ts';
import {readText} from '../perception/ocr.ts';
import {modelStates, models, probe} from '../perception/models.ts';
import {bitmap, draw} from '../camera/camera.ts';
import {timing} from '../core/diagnostics.ts';
import {explore, type Exploration} from '../perception/explore.ts';
import {num} from '../intelligence/es.ts';
import {sceneRelations, describeRelation} from '../perception/relations.ts';
import {VerifyBox} from './VerifyBox.tsx';

/** Posición legible de una caja normalizada en el encuadre. */
const place = (b: {x: number; y: number; w: number; h: number}) => {
  const cx = b.x + b.w / 2, cy = b.y + b.h / 2;
  const h = cx < 0.36 ? 'a la izquierda' : cx > 0.64 ? 'a la derecha' : 'en el centro';
  const v = cy < 0.36 ? 'arriba' : cy > 0.64 ? 'abajo' : '';
  return v ? `${h}, ${v}` : h;
};

const pad = (b: {x: number; y: number; w: number; h: number}, m: number) => {
  const x = Math.max(0, b.x - b.w * m), y = Math.max(0, b.y - b.h * m);
  return {x, y, w: Math.min(1, b.x + b.w * (1 + m)) - x, h: Math.min(1, b.y + b.h * (1 + m)) - y};
};

export function SceneSheet({videoRef}: {videoRef: VideoRef}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const view = useRef<HTMLCanvasElement>(null);
  const exploreAbort = useRef<AbortController | null>(null);
  const [depth, setDepth] = useState<{lines: string[]; objects: SceneObject[]; ms: number} | null>(null);
  const [text, setText] = useState<{text: string; confidence: number} | null>(null);
  const [ocrProgress, setOcrProgress] = useState(0);
  const [ocrScope, setOcrScope] = useState<'focus' | 'full'>('focus');
  const [busy, setBusy] = useState<'' | 'depth' | 'ocr' | 'explore'>('');
  const [found, setFound] = useState<Exploration | null>(null);
  const source = () => still.value ?? videoRef.current;
  const depthModel = modelStates.value.depth;
  const learnedCount = liveConcepts.value.length;
  const hasFocusBox = Boolean(focus.value && focus.value.box !== reticle);
  useEffect(() => {
    void probe('depth');
    return () => { exploreAbort.current?.abort(); };
  }, []);

  async function runDepth() {
    const src = source();
    if (!src) return;
    setBusy('depth');
    try {
      const frame = draw(src, null, 640);
      enhanceForNight(frame);
      const map = await estimateDepth(await bitmap(frame));
      timing('depth', map.ms);
      const near = normalize(map);
      if (!near) throw new Error('La imagen no tiene variación de profundidad apreciable.');
      if (canvas.current) paint(canvas.current, map, near);
      const objects = tracks.value.map(t => ({name: t.name || 'objeto', box: t.box, closeness: closeness(near, map.width, map.height, t.box)}));
      const lines = describe(objects);
      setDepth({lines, objects, ms: map.ms});
      sceneInfo.value = {...sceneInfo.value, relations: lines, text: sceneInfo.value?.text ?? '', at: Date.now()};
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setBusy(''); }
  }

  async function runExplore() {
    const src = source();
    if (!src) return;
    const controller = new AbortController();
    exploreAbort.current = controller;
    setBusy('explore');
    try {
      const result = await explore(src, tracks.value.map(t => t.box), controller.signal);
      timing('explore', result.ms);
      setFound(result);
      if (view.current) {
        const frame = draw(src, null, 640), c = view.current, g = c.getContext('2d')!;
        c.width = frame.width; c.height = frame.height;
        g.drawImage(frame, 0, 0);
        const accent = getComputedStyle(c).getPropertyValue('--accent').trim() || '#0066cc';
        g.lineWidth = Math.max(2, c.width / 200);
        g.font = `600 ${Math.round(c.width / 32)}px system-ui, sans-serif`;
        for (const f of result.found) {
          const x = f.box.x * c.width, y = f.box.y * c.height, w = f.box.w * c.width, h = f.box.h * c.height;
          g.strokeStyle = accent; g.strokeRect(x, y, w, h);
          const label = f.name, tw = g.measureText(label).width + 12, th = Math.round(c.width / 24);
          g.fillStyle = accent; g.fillRect(x, Math.max(0, y - th), tw, th);
          g.fillStyle = '#ffffff'; g.fillText(label, x + 6, Math.max(0, y - th) + th * 0.75);
        }
      }
      const known = result.found.map(f => `${f.name}: ${place(f.box)}`);
      sceneInfo.value = {relations: sceneInfo.value?.relations ?? [], text: sceneInfo.value?.text ?? '', known, at: Date.now()};
    } catch (e) {
      if (!controller.signal.aborted) toast((e as Error).message, 'error');
      else toast('Búsqueda cancelada.');
    } finally {
      if (exploreAbort.current === controller) exploreAbort.current = null;
      setBusy('');
    }
  }

  async function runOcr() {
    const src = source();
    const f = focus.value;
    const box = ocrScope === 'focus' && f && f.box !== reticle ? pad(f.box, 0.08) : null;
    if (!src) return;
    setBusy('ocr');
    setOcrProgress(0);
    try {
      const crop = draw(src, box, 1600);
      enhanceForNight(crop);
      const result = await readText(crop, p => setOcrProgress(p));
      timing('ocr', result.ms);
      setText(result);
      sceneInfo.value = {...sceneInfo.value, relations: sceneInfo.value?.relations ?? [], text: result.text, at: Date.now()};
    } catch (e) {
      toast('No se pudo leer el texto: ' + (e as Error).message, 'error');
    } finally { setBusy(''); setOcrProgress(0); }
  }

  // Lo que se ve ahora y cómo está colocado (cajas del detector local; sin personas).
  const visible = tracks.value.filter(t => t.name).map(t => ({label: t.name, box: t.box}));
  const relations = sceneRelations(visible, 6);
  const ranked = depth?.objects.filter(o => o.closeness !== null).sort((a, b) => b.closeness! - a.closeness!) ?? [];
  return (
    <Sheet title="Escena">
      <div class="section">
        <h3>Qué hay y cómo está colocado</h3>
        {visible.length === 0
          ? <p class="faint">No veo objetos reconocibles ahora mismo.</p>
          : <>
            <p class="muted">{[...new Set(visible.map(v => v.label))].join(', ')}</p>
            {relations.length > 0
              ? <ul class="plain-list">{relations.map(r => <li key={describeRelation(r)}>{describeRelation(r)}</li>)}</ul>
              : <p class="faint">No hay relaciones claras entre ellos.</p>}
            {relations.some(r => r.confidence === 'probable') && <p class="faint">«Probable»: en pruebas acierta unas 6 de cada 10 veces.</p>}
          </>}
        <VerifyBox />
      </div>
      <div class="section">
        <h3>Buscar lo que conoce</h3>
        <p class="muted">Recorre todo el encuadre a varias escalas buscando lo que le has enseñado, aunque el detector no lo vea.</p>
        <canvas ref={view} class="depth frame" hidden={!found} role="img" aria-label="Encuadre con los objetos conocidos encontrados" />
        {found && <>
          {found.found.length ? <ul class="found">{found.found.map(f => <li key={f.conceptId + f.box.x}>
            <button class="btn ghost small" onClick={() => open('concept', f.conceptId)}>{f.name}</button>
            <span class="faint">{place(f.box)}</span><span class="num faint">{num(f.score, 2)}</span></li>)}</ul>
            : <p class="faint">No encuentro nada de lo que me has enseñado en esta imagen.</p>}
          {found.unrecognized.length > 0 && <p class="faint">El detector ve {found.unrecognized.length === 1 ? 'un objeto' : `${found.unrecognized.length} objetos`} que no reconozco: tócalo en el visor para enseñármelo.</p>}
          <p class="faint num">{found.windows} regiones en {Math.round(found.ms)} ms · en el dispositivo</p>
        </>}
        {learnedCount === 0 && !found ? (
          <div class="row">
            <button class="btn small" onClick={() => open('teach')}>Enseñar primero</button>
            <button class="btn ghost small" disabled={busy !== ''} onClick={runExplore}>Buscar lo que conoce</button>
          </div>
        ) : (
          <div class="row">
            <button class="btn" disabled={busy !== ''} onClick={runExplore}>{busy === 'explore' ? 'Buscando…' : found ? 'Buscar otra vez' : 'Buscar lo que conoce'}</button>
            {busy === 'explore' && <button class="btn ghost small" onClick={() => exploreAbort.current?.abort()}>Cancelar</button>}
          </div>
        )}
      </div>
      <div class="section">
        <h3>Profundidad relativa</h3>
        <p class="muted">Ordena lo que está delante y detrás. No mide distancias en metros.
          {depthModel?.status !== 'ready' && ` Descarga ${Math.round(models.depth!.bytes / 1e6)} MB la primera vez.`}</p>
        <canvas ref={canvas} class="depth" hidden={!depth} role="img" aria-label="Mapa de profundidad: claro es cerca, oscuro es lejos" />
        {depth && <>
          <div class="depth-legend" aria-hidden="true"><span>Lejos</span><span class="depth-bar" /><span>Cerca</span></div>
          {ranked.length > 0 && <ol class="ranking">{ranked.map((o, i) => <li key={i}><span>{o.name}</span><span class="num faint">{Math.round(o.closeness! * 100)}</span></li>)}</ol>}
          {depth.lines.length ? <ul class="bullets">{depth.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
            : <p class="faint">No hay objetos detectados para relacionar; el mapa muestra la escena completa.</p>}
          <p class="faint num">Calculado en {Math.round(depth.ms)} ms · Depth Anything V2 Small</p>
        </>}
        <button class="btn" disabled={busy !== ''} onClick={runDepth}>
          {busy === 'depth' ? (depthModel?.status === 'downloading' ? `Descargando ${Math.round(depthModel.progress * 100)} %` : 'Calculando…') : depth ? 'Volver a calcular' : 'Calcular profundidad'}</button>
      </div>
      <div class="section">
        <h3>Texto</h3>
        <p class="muted">Lee texto en el dispositivo sin conexión (español e inglés).</p>
        {hasFocusBox && <div class="segmented" role="group" aria-label="Zona de lectura">
          <button type="button" aria-pressed={ocrScope === 'focus'} onClick={() => setOcrScope('focus')}>Objeto enfocado</button>
          <button type="button" aria-pressed={ocrScope === 'full'} onClick={() => setOcrScope('full')}>Toda la imagen</button>
        </div>}
        {text && (text.text ? <>
          <pre class="ocr">{text.text}</pre>
          <div class="row">
            <span class="faint num grow">Confianza {Math.round(text.confidence)} %</span>
            <button class="btn small" onClick={() => navigator.clipboard?.writeText(text.text).then(() => toast('Copiado.', 'success'))}>Copiar</button>
            <button class="btn ghost small" onClick={() => open('assistant')}>Preguntar a Mistral</button>
          </div>
        </> : <p class="faint">No se encontró texto legible. Acércate y evita reflejos.</p>)}
        <button class="btn" disabled={busy !== ''} onClick={runOcr}>
          {busy === 'ocr' ? (ocrProgress > 0.05 ? `Leyendo ${Math.round(ocrProgress * 100)} %…` : 'Leyendo…') : 'Leer texto'}
        </button>
      </div>
    </Sheet>
  );
}
