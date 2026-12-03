// Escena: profundidad relativa con relaciones espaciales y lectura de texto. Todo en el dispositivo, bajo demanda.
import {useEffect, useRef, useState} from 'preact/hooks';
import {Sheet, type VideoRef} from './Sheets.tsx';
import {still, toast} from '../app/state.ts';
import {tracks, focus, reticle} from '../perception/live.ts';
import {estimateDepth, normalize, paint, closeness, describe, sceneInfo, type SceneObject} from '../perception/depth.ts';
import {readText} from '../perception/ocr.ts';
import {modelStates, models, probe} from '../perception/models.ts';
import {bitmap, draw} from '../camera/camera.ts';
import {timing} from '../core/diagnostics.ts';

const pad = (b: {x: number; y: number; w: number; h: number}, m: number) => {
  const x = Math.max(0, b.x - b.w * m), y = Math.max(0, b.y - b.h * m);
  return {x, y, w: Math.min(1, b.x + b.w * (1 + m)) - x, h: Math.min(1, b.y + b.h * (1 + m)) - y};
};

export function SceneSheet({videoRef}: {videoRef: VideoRef}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [depth, setDepth] = useState<{lines: string[]; objects: SceneObject[]; ms: number} | null>(null);
  const [text, setText] = useState<{text: string; confidence: number} | null>(null);
  const [busy, setBusy] = useState<'' | 'depth' | 'ocr'>('');
  const source = () => still.value ?? videoRef.current;
  const depthModel = modelStates.value.depth;
  useEffect(() => { void probe('depth'); }, []);

  async function runDepth() {
    const src = source();
    if (!src) return;
    setBusy('depth');
    try {
      const frame = draw(src, null, 640);
      const map = await estimateDepth(await bitmap(frame));
      timing('depth', map.ms);
      const near = normalize(map);
      if (!near) throw new Error('La imagen no tiene variación de profundidad apreciable.');
      if (canvas.current) paint(canvas.current, map, near);
      const objects = tracks.value.map(t => ({name: t.name, box: t.box, closeness: closeness(near, map.width, map.height, t.box)}));
      const lines = describe(objects);
      setDepth({lines, objects, ms: map.ms});
      sceneInfo.value = {relations: lines, text: sceneInfo.value?.text ?? '', at: Date.now()};
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setBusy(''); }
  }

  async function runOcr() {
    const src = source();
    // Con un objeto o una región elegidos se lee ese recorte (con margen); si no, la imagen completa.
    const f = focus.value;
    const box = f && f.box !== reticle ? pad(f.box, 0.08) : null;
    if (!src) return;
    setBusy('ocr');
    try {
      const crop = draw(src, box, 1600);
      const result = await readText(crop);
      timing('ocr', result.ms);
      setText(result);
      sceneInfo.value = {relations: sceneInfo.value?.relations ?? [], text: result.text, at: Date.now()};
    } catch (e) {
      toast('No se pudo leer el texto: ' + (e as Error).message, 'error');
    } finally { setBusy(''); }
  }

  const ranked = depth?.objects.filter(o => o.closeness !== null).sort((a, b) => b.closeness! - a.closeness!) ?? [];
  return (
    <Sheet title="Escena">
      <div class="section">
        <h3>Profundidad relativa</h3>
        <p class="muted">Ordena lo que está delante y detrás. No mide distancias en metros.
          {depthModel?.status !== 'ready' && ` Descarga ${Math.round(models.depth!.bytes / 1e6)} MB la primera vez.`}</p>
        <canvas ref={canvas} class="depth" hidden={!depth} role="img" aria-label="Mapa de profundidad: claro es cerca, oscuro es lejos" />
        {depth && <>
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
        <p class="muted">Lee el texto del objeto enfocado o, si no hay ninguno, de toda la imagen (español e inglés).</p>
        {text && (text.text ? <>
          <pre class="ocr">{text.text}</pre>
          <div class="row">
            <span class="faint num grow">Confianza {Math.round(text.confidence)} %</span>
            <button class="btn small" onClick={() => navigator.clipboard?.writeText(text.text).then(() => toast('Copiado.', 'success'))}>Copiar</button>
          </div>
        </> : <p class="faint">No se encontró texto legible. Acércate y evita reflejos.</p>)}
        <button class="btn" disabled={busy !== ''} onClick={runOcr}>{busy === 'ocr' ? 'Leyendo…' : 'Leer texto'}</button>
      </div>
    </Sheet>
  );
}
