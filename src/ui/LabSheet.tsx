// Laboratorio de movimiento: panel compacto que deja la imagen libre para marcar el rectángulo y elegir el objeto.
import {useState} from 'preact/hooks';
import {Sheet, type VideoRef} from './Sheets.tsx';
import {lab, begin, undoMark, rearm, reset, finish, prompt, TAPS} from '../lab/lab.ts';
import {toKmh} from '../lab/motion.ts';
import type {Medida} from '../lab/medida.ts';
import {cameraState, close} from '../app/state.ts';
import {download} from '../core/diagnostics.ts';

const fmt = (v: number, d = 3) => v.toLocaleString('es', {maximumFractionDigits: d, minimumFractionDigits: d});
const PRESETS = [
  {label: 'Folio A4', w: '29.7', h: '21'},
  {label: 'Folio A5', w: '21', h: '14.8'},
  {label: 'Tarjeta', w: '8.56', h: '5.4'},
  {label: 'Baldosa 30', w: '30', h: '30'},
  {label: 'Mesa 100×60', w: '100', h: '60'},
];

export function LabSheet(_: {videoRef: VideoRef}) {
  const s = lab.value;
  const [w, setW] = useState(String(s.width * 100));
  const [h, setH] = useState(String(s.height * 100));
  const live = cameraState.value === 'on';
  const onClose = () => { reset(); close(); };

  return (
    <Sheet title="Medir movimiento" compact onClose={onClose}>
      {s.mode === 'setup' && <>
        <p class="muted">Coloca un rectángulo de medidas conocidas en la mesa o el suelo y fija el teléfono.</p>
        <div class="quick-chips" role="group" aria-label="Referencias rápidas">
          {PRESETS.map(p => (
            <button key={p.label} type="button" class="quick-chip" aria-pressed={w === p.w && h === p.h}
              onClick={() => { setW(p.w); setH(p.h); }}>{p.label}</button>
          ))}
        </div>
        <div class="row">
          <div class="field grow"><label for="lab-w">Ancho (cm)</label><input id="lab-w" class="input num" inputMode="decimal" value={w} onInput={e => setW((e.target as HTMLInputElement).value)} /></div>
          <div class="field grow"><label for="lab-h">Alto (cm)</label><input id="lab-h" class="input num" inputMode="decimal" value={h} onInput={e => setH((e.target as HTMLInputElement).value)} /></div>
        </div>
        {s.message && <p style={{color: 'var(--danger)'}}>{s.message}</p>}
        <button class="btn primary" disabled={!live} onClick={() => begin(Number(w.replace(',', '.')) / 100, Number(h.replace(',', '.')) / 100)}>{live ? 'Calibrar' : 'Abre la cámara para medir'}</button>
      </>}
      {(s.mode === 'marking' || s.mode === 'armed') && <>
        <p class="answer-title">{prompt()}</p>
        {s.mode === 'marking' && <>
          <p class="faint num">Paso {s.marks.length + 1} de {TAPS}</p>
          <div class="meter accent"><i style={{width: (s.marks.length / TAPS * 100) + '%'}} /></div>
        </>}
        {s.message && s.mode === 'marking' && <p style={{color: 'var(--danger)'}}>{s.message}</p>}
        <div class="row">
          {s.mode === 'marking' && s.marks.length > 0 && <button class="btn small" onClick={undoMark}>Deshacer toque</button>}
          <button class="btn ghost small" onClick={() => reset()}>Empezar de nuevo</button>
        </div>
      </>}
      {s.mode === 'recording' && <>
        <p class="answer-title num">{s.samples} observaciones{s.elapsedSec > 0 ? ` · ${fmt(s.elapsedSec, 1)} s` : ''}{s.livePath > 0 ? ` · ${fmt(s.livePath, 2)} m` : ''}</p>
        <p class="muted">{s.message}</p>
        <button class="btn primary" onClick={() => void finish()}>Terminar</button>
      </>}
      {s.mode === 'done' && s.result && (s.result.valid ? <>
        <Resultado medida={s.medida} path={s.result.path} />
        <Trajectory points={s.result.smoothed} raw={s.points} width={s.width} height={s.height} />
        <p class="faint num">{s.result.samples} observaciones en {fmt(s.result.duration, 1)} s · pico suavizado {fmt(s.result.peak, 2)} m/s ({fmt(toKmh(s.result.peak), 1)} km/h) · {Math.round(s.result.outliers * 100)} % atípicas.
          Supone movimiento sobre el plano calibrado.</p>
        <p class="faint">Experimental: probado con simulaciones, aún no validado con medidas reales en este dispositivo.</p>
        <div class="row">
          <button class="btn primary grow" onClick={rearm}>Repetir sin recalibrar</button>
          <button class="btn small" onClick={() => reset()}>Recalibrar</button>
          <button class="btn ghost small" onClick={() => download('axiom-ensayo.json', {result: s.result, medida: s.medida, raw: s.points, rectangle: {width: s.width, height: s.height}})}>Exportar</button>
        </div>
      </> : <>
        <p class="answer-title">Sin medida fiable</p>
        <p class="muted">{s.result.reason}</p>
        <div class="row">
          <button class="btn primary grow" onClick={rearm}>Intentar otra vez</button>
          <button class="btn ghost small" onClick={() => reset()}>Recalibrar</button>
        </div>
      </>)}
    </Sheet>
  );
}

/** Velocidad media con su intervalo al 95 % solo si es precisa (regla P-M1b); si no, se dice por qué. */
function Resultado({medida, path}: {medida: Medida | null; path: number}) {
  const recorrido = <div><strong>{fmt(path, 2)}</strong><span>m recorridos</span></div>;
  if (medida?.tipo === 'cifra') return <>
    <div class="stats">
      <div><strong>{fmt(medida.valor, 2)}</strong><span>m/s ({fmt(toKmh(medida.valor), 1)} km/h)</span></div>
      <div><strong class="num">{fmt(medida.ic95[0], 2)}–{fmt(medida.ic95[1], 2)}</strong><span>m/s (IC 95 %)</span></div>
      {recorrido}
    </div>
    <p class="muted">IC 95 % equivalente: {fmt(toKmh(medida.ic95[0]), 1)}–{fmt(toKmh(medida.ic95[1]), 1)} km/h. Movimiento compatible con {medida.hipotesis === 'ambiguo' ? 'varias hipótesis (ambiguo)' : medida.hipotesis} (hipótesis).</p>
  </>;
  const texto = medida?.tipo === 'falta_escala' ? 'Falta escala' : medida?.tipo === 'invalida' ? 'Sin medida fiable' : 'Medida poco precisa';
  return <>
    <div class="stats"><div><strong>{texto}</strong><span>velocidad media</span></div>{recorrido}</div>
    <p class="muted">{medida?.tipo === 'poco_precisa'
      ? 'El intervalo de confianza supera el ±25 %: acerca la cámara, usa un rectángulo mayor o marca las esquinas con más cuidado.'
        + (medida.hipotesis !== 'ambiguo' ? ' Movimiento compatible con ' + medida.hipotesis + ' (hipótesis).' : '')
      : medida?.tipo === 'invalida' ? 'El motor no pudo ajustar la trayectoria (' + medida.motivo + ').' : ''}</p>
  </>;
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
