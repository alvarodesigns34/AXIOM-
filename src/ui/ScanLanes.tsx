// Carriles de la grabación: actividad, luz y un carril por objeto o concepto de escena, todos sobre el mismo eje de tiempo.
// Cada carril es un botón: tocar en un punto salta a ese instante; con teclado, Intro salta a la primera aparición.
import type {VideoScan} from '../intelligence/types.ts';

const MAX_LANES = 6;

interface Props {
  scan: VideoScan;
  onJump: (sec: number, note: string) => void;
}

function timeAt(e: MouseEvent, duration: number) {
  const el = e.currentTarget as HTMLElement;
  const r = el.getBoundingClientRect();
  const x = Math.min(1, Math.max(0, (e.clientX - r.left) / Math.max(1, r.width)));
  return Number((x * duration).toFixed(1));
}

const fmt = (s: number) => s < 60 ? `${s.toFixed(1).replace('.', ',')} s` : `${Math.floor(s / 60)}:${(s % 60).toFixed(0).padStart(2, '0')}`;

export function ScanLanes({scan, onJump}: Props) {
  const d = Math.max(0.1, scan.durationSec);
  const w = (sec: number) => `${(sec / d) * 100}%`;
  const cell = Math.max(0.6, (scan.stepSec / d) * 100);
  const lanes = scan.inventory.slice(0, MAX_LANES);
  const presence = (label: string) => scan.samples.filter(s => s.objects.some(([l]) => l === label) || s.scene?.includes(label));
  const kindLabel = {actividad: 'Actividad', calma: 'Calma', oscuro: 'Oscuro', corte: 'Cambio de plano'} as const;

  return (
    <div class="lanes" role="group" aria-label="Carriles de la grabación">
      <div class="lane">
        <span class="lane-name">Tramos</span>
        <button type="button" class="lane-track" aria-label="Tramos de actividad: toca para ir a ese instante"
          onClick={e => { const t = timeAt(e, d); onJump(t, `Tramo en ${fmt(t)}`); }}>
          {scan.segments.map((sg, i) => (
            <span key={i} class={`lane-seg ${sg.kind}`} title={kindLabel[sg.kind]}
              style={{left: w(sg.startSec), width: `max(3px, ${((sg.endSec - sg.startSec + scan.stepSec) / d) * 100}%)`}} />
          ))}
        </button>
      </div>
      <div class="lane">
        <span class="lane-name">Luz</span>
        <button type="button" class="lane-track" aria-label="Luz a lo largo de la grabación: toca para ir a ese instante"
          onClick={e => { const t = timeAt(e, d); onJump(t, `Luz en ${fmt(t)}`); }}>
          {scan.samples.map((s, i) => (
            <span key={i} class="lane-bar" style={{left: w(s.t), width: `${cell}%`, height: `${Math.max(8, Math.round(s.luma * 100))}%`}} />
          ))}
        </button>
      </div>
      {lanes.map(item => {
        const hits = presence(item.label);
        return (
          <div class="lane" key={item.label}>
            <span class="lane-name" title={item.label}>{item.label}</span>
            <button type="button" class="lane-track"
              aria-label={`${item.label}: de ${fmt(item.firstSec)} a ${fmt(item.lastSec)}. Intro salta a la primera aparición`}
              onClick={e => {
                if (e.detail === 0) { onJump(item.firstSec, `Aparece ${item.label}`); return; }
                const t = timeAt(e, d);
                const near = hits.reduce((b, h) => Math.abs(h.t - t) < Math.abs(b - t) ? h.t : b, item.firstSec);
                onJump(near, `${item.label} en ${fmt(near)}`);
              }}>
              {hits.map((h, i) => <span key={i} class="lane-hit" style={{left: w(h.t), width: `${cell}%`}} />)}
            </button>
          </div>
        );
      })}
      <div class="lane lane-axis" aria-hidden="true">
        <span class="lane-name" />
        <span class="lane-ticks"><span>0 s</span><span>{fmt(d / 2)}</span><span>{fmt(d)}</span></span>
      </div>
      <ul class="lane-legend" aria-label="Leyenda de tramos">
        {(['actividad', 'calma', 'oscuro', 'corte'] as const).map(k => <li key={k}><i class={k} aria-hidden="true" />{kindLabel[k]}</li>)}
        {scan.tagger && <li>Incluye conceptos de escena (vocabulario abierto, hipótesis)</li>}
      </ul>
    </div>
  );
}
