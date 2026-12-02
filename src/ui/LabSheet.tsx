// Laboratorio de movimiento: panel compacto que deja la imagen libre para marcar el rectángulo y elegir el objeto.
import {useState} from 'preact/hooks';
import {Sheet, type VideoRef} from './Sheets.tsx';
import {lab, begin, reset, finish, prompt} from '../lab/lab.ts';
import {cameraState, close} from '../app/state.ts';
import {download} from '../core/diagnostics.ts';

const fmt = (v: number, d = 3) => v.toLocaleString('es', {maximumFractionDigits: d, minimumFractionDigits: d});

export function LabSheet(_: {videoRef: VideoRef}) {
  const s = lab.value;
  const [w, setW] = useState(String(s.width * 100));
  const [h, setH] = useState(String(s.height * 100));
  const live = cameraState.value === 'on';
  const onClose = () => { reset(); close(); };

  return (
    <Sheet title="Medir movimiento" compact onClose={onClose}>
      {s.mode === 'setup' && <>
        <p class="muted">Coloca un rectángulo de medidas conocidas en el suelo o la mesa (un folio A4 mide 29,7 × 21 cm) y fija el teléfono.</p>
        <div class="row">
          <div class="field grow"><label for="lab-w">Ancho (cm)</label><input id="lab-w" class="input num" inputMode="decimal" value={w} onInput={e => setW((e.target as HTMLInputElement).value)} /></div>
          <div class="field grow"><label for="lab-h">Alto (cm)</label><input id="lab-h" class="input num" inputMode="decimal" value={h} onInput={e => setH((e.target as HTMLInputElement).value)} /></div>
        </div>
        {s.message && <p style={{color: 'var(--danger)'}}>{s.message}</p>}
        <button class="btn primary" disabled={!live} onClick={() => begin(Number(w.replace(',', '.')) / 100, Number(h.replace(',', '.')) / 100)}>{live ? 'Calibrar' : 'Abre la cámara para medir'}</button>
      </>}
      {(s.mode === 'marking' || s.mode === 'armed') && <>
        <p class="answer-title">{prompt()}</p>
        {s.mode === 'marking' && <div class="meter accent"><i style={{width: (s.marks.length / 5 * 100) + '%'}} /></div>}
        {s.message && s.mode === 'marking' && <p style={{color: 'var(--danger)'}}>{s.message}</p>}
        <button class="btn ghost" onClick={() => reset()}>Empezar de nuevo</button>
      </>}
      {s.mode === 'recording' && <>
        <p class="answer-title num">{s.samples} observaciones</p>
        <p class="muted">{s.message}</p>
        <button class="btn primary" onClick={() => void finish()}>Terminar</button>
      </>}
      {s.mode === 'done' && s.result && (s.result.valid ? <>
        <div class="stats">
          <div><strong>{fmt(s.result.speed, 2)}</strong><span>m/s media</span></div>
          <div><strong>±{fmt(2 * s.result.sigma, 2)}</strong><span>m/s (2σ)</span></div>
          <div><strong>{fmt(s.result.path, 2)}</strong><span>m recorridos</span></div>
        </div>
        <Trajectory points={s.result.smoothed} raw={s.points} width={s.width} height={s.height} />
        <p class="faint num">{s.result.samples} observaciones en {fmt(s.result.duration, 1)} s · pico suavizado {fmt(s.result.peak, 2)} m/s · {Math.round(s.result.outliers * 100)} % de detecciones atípicas.
          La incertidumbre combina la dispersión del detector y el error de la marca de control; supone movimiento sobre el plano calibrado.</p>
        <div class="row"><button class="btn grow" onClick={() => download('axiom-ensayo.json', {result: s.result, raw: s.points, rectangle: {width: s.width, height: s.height}})}>Exportar ensayo</button>
          <button class="btn primary grow" onClick={() => reset()}>Nueva medida</button></div>
      </> : <>
        <p class="answer-title">Sin medida fiable</p>
        <p class="muted">{s.result.reason}</p>
        <button class="btn primary" onClick={() => reset()}>Intentar de nuevo</button>
      </>)}
    </Sheet>
  );
}

function Trajectory({points, raw, width, height}: {points: {x: number; y: number}[]; raw: {x: number; y: number}[]; width: number; height: number}) {
  const W = 320, H = Math.max(120, Math.min(220, W * height / width));
  const px = (p: {x: number; y: number}) => `${(8 + p.x / width * (W - 16)).toFixed(1)},${(8 + p.y / height * (H - 16)).toFixed(1)}`;
  return <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Trayectoria en el plano calibrado" style={{width: '100%', background: 'var(--surface-raised)', borderRadius: '14px', border: '1px solid var(--hairline)'}}>
    <rect x="8" y="8" width={W - 16} height={H - 16} fill="none" stroke="var(--hairline-strong)" stroke-dasharray="4 4" />
    {raw.map((p, i) => <circle key={i} cx={px(p).split(',')[0]} cy={px(p).split(',')[1]} r="1.6" fill="var(--ink-faint)" />)}
    <polyline points={points.map(px).join(' ')} fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
  </svg>;
}
