// Mapa espacial interactivo con editor táctil de zonas y líneas de cruce (dedo / Apple Pencil / ratón).
// Muestra trayectorias, marcador temporal sincronizado y permite dibujar/borrar zonas directamente sobre la escena.
import {useRef, useState} from 'preact/hooks';
import type {SessionRecord, ZoneDef} from '../intelligence/types.ts';

const W = 440;
const H = 248;
const PAD = 14;

const clamp01 = (v: number) => Math.max(0.01, Math.min(0.99, v));
const sx = (x: number) => PAD + Math.max(0, Math.min(1, x)) * (W - PAD * 2);
const sy = (y: number) => PAD + Math.max(0, Math.min(1, y)) * (H - PAD * 2);

function clientToNorm(svg: SVGSVGElement, clientX: number, clientY: number): {x: number; y: number} {
  const rect = svg.getBoundingClientRect();
  const px = ((clientX - rect.left) / Math.max(1, rect.width)) * W;
  const py = ((clientY - rect.top) / Math.max(1, rect.height)) * H;
  return {
    x: clamp01((px - PAD) / (W - PAD * 2)),
    y: clamp01((py - PAD) / (H - PAD * 2)),
  };
}

export function ZoneCanvas({
  session,
  zones,
  markerSec,
  editable = false,
  drawKind = 'zone',
  onZonesChange,
}: {
  session?: SessionRecord | null;
  zones: ZoneDef[];
  markerSec?: number | null;
  editable?: boolean;
  drawKind?: 'zone' | 'line';
  onZonesChange?: (next: ZoneDef[]) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const [draft, setDraft] = useState<{x0: number; y0: number; x1: number; y1: number} | null>(null);

  let marker: {x: number; y: number; label: string} | null = null;
  if (session && markerSec !== null && markerSec !== undefined) {
    let bestDist = Infinity;
    for (const tr of session.trajectories) {
      for (const p of tr.points) {
        const d = Math.abs(p.t - markerSec);
        if (d < bestDist) {
          bestDist = d;
          marker = {x: sx(p.x), y: sy(p.y), label: `${p.t.toLocaleString('es', {maximumFractionDigits: 2, minimumFractionDigits: 2})} s`};
        }
      }
    }
  }

  function onPointerDown(e: PointerEvent) {
    if (!editable || !svgRef.current) return;
    svgRef.current.setPointerCapture?.(e.pointerId);
    const p = clientToNorm(svgRef.current, e.clientX, e.clientY);
    setDraft({x0: p.x, y0: p.y, x1: p.x, y1: p.y});
  }

  function onPointerMove(e: PointerEvent) {
    if (!editable || !draft || !svgRef.current) return;
    const p = clientToNorm(svgRef.current, e.clientX, e.clientY);
    setDraft({...draft, x1: p.x, y1: p.y});
  }

  function onPointerUp(e: PointerEvent) {
    if (!editable || !draft || !svgRef.current) return;
    const p = clientToNorm(svgRef.current, e.clientX, e.clientY);
    const x = Math.min(draft.x0, p.x);
    const y = Math.min(draft.y0, p.y);
    const w = Math.abs(p.x - draft.x0);
    const h = Math.abs(p.y - draft.y0);
    setDraft(null);
    if (w < 0.03 && h < 0.03) return;
    const idx = zones.length + 1;
    const isLine = drawKind === 'line';
    const box = isLine
      ? (w >= h
        ? {x, y: Math.max(0.02, y - 0.015), w: Math.max(0.08, w), h: 0.03}
        : {x: Math.max(0.02, x - 0.015), y, w: 0.03, h: Math.max(0.08, h)})
      : {x, y, w: Math.max(0.06, w), h: Math.max(0.06, h)};
    const nextZone: ZoneDef = {
      id: `${isLine ? 'l' : 'z'}${Date.now().toString(36).slice(-4)}`,
      name: isLine ? `Línea ${idx}` : `Zona ${String.fromCharCode(64 + ((idx - 1) % 26) + 1)}`,
      kind: isLine ? 'line' : 'zone',
      box,
    };
    onZonesChange?.([...zones, nextZone]);
  }

  const draftRect = draft
    ? {
      x: sx(Math.min(draft.x0, draft.x1)),
      y: sy(Math.min(draft.y0, draft.y1)),
      w: Math.max(4, Math.abs(draft.x1 - draft.x0) * (W - PAD * 2)),
      h: Math.max(4, Math.abs(draft.y1 - draft.y0) * (H - PAD * 2)),
    }
    : null;

  return (
    <svg
      ref={svgRef}
      viewBox={`0 0 ${W} ${H}`}
      class={'spatial-map' + (editable ? ' editable' : '')}
      role="img"
      aria-label={editable ? 'Lienzo interactivo para dibujar zonas y líneas de cruce' : `Mapa espacial de ${session?.title ?? 'escena'}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={() => setDraft(null)}
    >
      <rect x={PAD} y={PAD} width={W - PAD * 2} height={H - PAD * 2} rx="10" fill="none" stroke="var(--hairline-strong)" stroke-dasharray="4 4" />
      <line x1={W / 2} y1={PAD} x2={W / 2} y2={H - PAD} stroke="var(--hairline)" stroke-width="0.8" />
      <line x1={PAD} y1={H / 2} x2={W - PAD} y2={H / 2} stroke="var(--hairline)" stroke-width="0.8" />

      {zones.map(z => {
        const rx = sx(z.box.x);
        const ry = sy(z.box.y);
        const rw = Math.max(6, z.box.w * (W - PAD * 2));
        const rh = Math.max(6, z.box.h * (H - PAD * 2));
        const isLine = z.kind === 'line';
        return (
          <g key={z.id}>
            {isLine ? (
              rw >= rh
                ? <line x1={rx} y1={ry + rh / 2} x2={rx + rw} y2={ry + rh / 2} stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="6 3" />
                : <line x1={rx + rw / 2} y1={ry} x2={rx + rw / 2} y2={ry + rh} stroke="var(--accent)" stroke-width="2.6" stroke-dasharray="6 3" />
            ) : (
              <rect
                x={rx} y={ry} width={rw} height={rh} rx="7"
                fill="rgba(243,181,74,0.09)" stroke="rgba(243,181,74,0.58)" stroke-width="1.35"
              />
            )}
            <text x={Math.min(W - 72, rx + 7)} y={Math.max(PAD + 13, ry + 15)} class="map-label strong">{z.name}</text>
          </g>
        );
      })}

      {session?.privacyMode === 'aggregate' && session.trajectories.length === 0 && (
        <text x={W / 2} y={H / 2 + 4} text-anchor="middle" class="map-label">
          Modo agregado privado: solo recuentos y cruces por zona
        </text>
      )}

      {session?.trajectories.map((tr, idx) => {
        if (!tr.points.length) return null;
        const poly = tr.points.map(p => `${sx(p.x).toFixed(1)},${sy(p.y).toFixed(1)}`).join(' ');
        const first = tr.points[0]!;
        const last = tr.points.at(-1)!;
        const stroke = idx === 0 ? 'var(--accent)' : idx === 1 ? 'var(--ok)' : '#8ec5ff';
        return (
          <g key={tr.id}>
            <polyline points={poly} fill="none" stroke={stroke} stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" />
            <circle cx={sx(first.x)} cy={sy(first.y)} r="4" fill="var(--ok)" />
            <circle cx={sx(last.x)} cy={sy(last.y)} r="4" fill={tr.ramp?.driftedBeforeEnd ? 'var(--danger)' : stroke} />
          </g>
        );
      })}

      {marker && (
        <g>
          <circle cx={marker.x} cy={marker.y} r="10" fill="rgba(243,181,74,0.22)" stroke="var(--accent)" stroke-width="1.8" />
          <circle cx={marker.x} cy={marker.y} r="3.5" fill="var(--ink)" />
          <text x={Math.min(W - 64, marker.x + 12)} y={Math.max(26, marker.y - 6)} class="map-label strong">{marker.label}</text>
        </g>
      )}

      {draftRect && (
        <rect
          x={draftRect.x} y={draftRect.y} width={draftRect.w} height={draftRect.h} rx="6"
          fill="rgba(243,181,74,0.18)" stroke="var(--accent)" stroke-width="1.8" stroke-dasharray="4 3"
        />
      )}
    </svg>
  );
}
