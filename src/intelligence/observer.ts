// Observador autónomo de escena: deja la cámara observando, registra trayectorias,
// cambios compensados por luz, entradas/salidas en zonas, paradas y miniaturas de evidencia,
// y genera una sesión completa comparable con sesiones anteriores.
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {tracks, latestFrame} from '../perception/live.ts';
import type {SessionEvent, SessionRecord, TrajectoryPoint, TrajectoryRecord, ZoneDef} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones, frameChangeScore, pointInBox, robustAnomalyZ} from '../lab/physics.ts';
import {liveSessions, saveSession} from './store.ts';

export interface ObserverState {
  active: boolean;
  startedAt: number;
  elapsedSec: number;
  sceneTag: string;
  eventCount: number;
  objectCount: number;
  changeScore: number;
  zones: ZoneDef[];
  latestHeadline: string;
}

export const defaultZones: ZoneDef[] = [
  {id: 'z-a', name: 'Zona A', kind: 'zone', box: {x: 0.06, y: 0.2, w: 0.24, h: 0.6}},
  {id: 'z-b', name: 'Final', kind: 'zone', box: {x: 0.7, y: 0.2, w: 0.24, h: 0.6}},
];

export const observerState = signal<ObserverState>({
  active: false,
  startedAt: 0,
  elapsedSec: 0,
  sceneTag: 'escena',
  eventCount: 0,
  objectCount: 0,
  changeScore: 0,
  zones: defaultZones,
  latestHeadline: '',
});

interface ActiveTrackState {
  trackId: number;
  label: string;
  startSec: number;
  lastSec: number;
  lastX: number;
  lastY: number;
  stillSince: number | null;
  stoppedReported: boolean;
  inZones: Set<string>;
  points: TrajectoryPoint[];
}

let unsub: (() => void) | null = null;
let ticker: ReturnType<typeof setInterval> | null = null;
let wakeLock: {release: () => Promise<void>} | null = null;
let startedAt = 0;
let sceneTag = 'escena';
let zones: ZoneDef[] = defaultZones;
let trackMap = new Map<number, ActiveTrackState>();
let events: SessionEvent[] = [];
let prevLuma: Float32Array | null = null;
let maxChangeScore = 0;
let lastChangeEventSec = -10;
let lastSensor: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number} | undefined;
let thumbCount = 0;

/** Lee la inclinación actual del dispositivo si está disponible (iOS/Android con sensores). */
export async function readDeviceTilt(): Promise<{tiltDeg?: number; pitchDeg?: number; rollDeg?: number} | undefined> {
  if (typeof window === 'undefined' || !('DeviceOrientationEvent' in window)) return undefined;
  return new Promise(resolve => {
    let settled = false;
    const done = (val: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number} | undefined) => {
      if (settled) return;
      settled = true;
      window.removeEventListener('deviceorientation', handler);
      resolve(val);
    };
    const handler = (ev: DeviceOrientationEvent) => {
      if (typeof ev.beta === 'number' && typeof ev.gamma === 'number') {
        const pitchDeg = Number(ev.beta.toFixed(1));
        const rollDeg = Number(ev.gamma.toFixed(1));
        const tiltDeg = Number(Math.hypot(ev.beta, ev.gamma).toFixed(1));
        done({tiltDeg, pitchDeg, rollDeg});
      }
    };
    window.addEventListener('deviceorientation', handler, {once: true});
    setTimeout(() => done(undefined), 400);
  });
}

function sampleLumaGrid(frame: HTMLCanvasElement): Float32Array | null {
  try {
    const c = document.createElement('canvas');
    c.width = 16;
    c.height = 12;
    const ctx = c.getContext('2d', {willReadFrequently: true});
    if (!ctx) return null;
    ctx.drawImage(frame, 0, 0, 16, 12);
    const data = ctx.getImageData(0, 0, 16, 12).data;
    const out = new Float32Array(16 * 12);
    for (let i = 0; i < out.length; i++) {
      out[i] = (0.299 * data[i * 4]! + 0.587 * data[i * 4 + 1]! + 0.114 * data[i * 4 + 2]!) / 255;
    }
    return out;
  } catch {
    return null;
  }
}

/** Captura una miniatura compacta (<= 200 px, sin EXIF) como evidencia visual de un evento. */
function captureThumb(frame: HTMLCanvasElement | null): string | undefined {
  if (!frame || thumbCount >= 12) return undefined;
  try {
    const scale = Math.min(1, 200 / Math.max(frame.width, frame.height));
    const c = document.createElement('canvas');
    c.width = Math.max(32, Math.round(frame.width * scale));
    c.height = Math.max(32, Math.round(frame.height * scale));
    c.getContext('2d')?.drawImage(frame, 0, 0, c.width, c.height);
    const url = c.toDataURL('image/jpeg', 0.72);
    if (url.length > 26_000) return undefined;
    thumbCount++;
    return url;
  } catch {
    return undefined;
  }
}

const evId = () => `ev:${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;

function pushEvent(ev: Omit<SessionEvent, 'id'>, withThumb = false) {
  const full: SessionEvent = {
    ...ev,
    id: evId(),
    thumb: withThumb ? captureThumb(latestFrame) : undefined,
  };
  events.push(full);
  observerState.value = {
    ...observerState.value,
    eventCount: events.length,
    latestHeadline: full.title,
  };
}

/** Inicia la observación autónoma de la escena actual. */
export function startObserving(tag = 'escena', customZones: ZoneDef[] = defaultZones): void {
  if (observerState.value.active) return;
  startedAt = Date.now();
  sceneTag = tag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  zones = customZones.length ? customZones : defaultZones;
  trackMap = new Map();
  events = [];
  prevLuma = latestFrame ? sampleLumaGrid(latestFrame) : null;
  maxChangeScore = 0;
  lastChangeEventSec = -10;
  lastSensor = undefined;
  thumbCount = 0;

  void readDeviceTilt().then(s => { if (s) lastSensor = s; });
  // Mantiene la pantalla encendida en dispositivos que soportan Wake Lock.
  const nav = navigator as Navigator & {wakeLock?: {request: (t: string) => Promise<{release: () => Promise<void>}>}};
  void nav.wakeLock?.request('screen').then(l => { wakeLock = l; }).catch(() => {});

  observerState.value = {
    active: true,
    startedAt,
    elapsedSec: 0,
    sceneTag,
    eventCount: 0,
    objectCount: 0,
    changeScore: 0,
    zones,
    latestHeadline: 'Observando escena…',
  };

  unsub = tracks.subscribe(list => {
    if (!observerState.value.active) return;
    const nowSec = Number(((Date.now() - startedAt) / 1000).toFixed(2));
    const seen = new Set<number>();

    for (const tr of list) {
      seen.add(tr.id);
      const cx = Number((tr.box.x + tr.box.w / 2).toFixed(4));
      const cy = Number((tr.box.y + tr.box.h / 2).toFixed(4));
      const label = tr.name || 'objeto';
      let state = trackMap.get(tr.id);
      if (!state) {
        state = {
          trackId: tr.id,
          label,
          startSec: nowSec,
          lastSec: nowSec,
          lastX: cx,
          lastY: cy,
          stillSince: null,
          stoppedReported: false,
          inZones: new Set(),
          points: [{t: nowSec, x: cx, y: cy}],
        };
        trackMap.set(tr.id, state);
        pushEvent({
          atSec: nowSec,
          kind: 'appeared',
          title: `Apareció ${label}`,
          detail: `Objeto detectado en (${(cx * 100).toFixed(0)} %, ${(cy * 100).toFixed(0)} %).`,
          severity: 'info',
          trackId: tr.id,
          box: tr.box,
        }, events.length < 4);
      } else {
        const dt = nowSec - state.lastSec;
        const dist = Math.hypot(cx - state.lastX, cy - state.lastY);
        if (dt >= 0.08 && state.points.length < 300) {
          state.points.push({t: nowSec, x: cx, y: cy});
        }
        if (label !== 'objeto' && state.label === 'objeto') state.label = label;
        // Detección de parada sostenida (>= 1,5 s quieto)
        if (dist < 0.012) {
          state.stillSince ??= nowSec;
          if (!state.stoppedReported && nowSec - state.stillSince >= 1.5) {
            state.stoppedReported = true;
            pushEvent({
              atSec: nowSec,
              kind: 'stopped',
              title: `${state.label} se detuvo`,
              detail: `Sin desplazamiento significativo durante ${(nowSec - state.stillSince).toFixed(1)} s.`,
              severity: 'info',
              trackId: tr.id,
              box: tr.box,
            });
          }
        } else {
          state.stillSince = null;
          state.stoppedReported = false;
        }
        state.lastSec = nowSec;
        state.lastX = cx;
        state.lastY = cy;
      }

      // Comprobación de zonas
      for (const z of zones) {
        const inside = pointInBox(cx, cy, z.box);
        const wasInside = state.inZones.has(z.id);
        if (inside && !wasInside) {
          state.inZones.add(z.id);
          pushEvent({
            atSec: nowSec,
            kind: 'zone_enter',
            title: `${state.label} entró en ${z.name}`,
            detail: `Entrada registrada en ${z.name} a los ${nowSec.toFixed(1)} s.`,
            severity: 'notable',
            trackId: tr.id,
            zoneId: z.id,
            box: tr.box,
          }, true);
        } else if (!inside && wasInside) {
          state.inZones.delete(z.id);
          pushEvent({
            atSec: nowSec,
            kind: 'zone_exit',
            title: `${state.label} salió de ${z.name}`,
            detail: `Salida de ${z.name} a los ${nowSec.toFixed(1)} s.`,
            severity: 'info',
            trackId: tr.id,
            zoneId: z.id,
            box: tr.box,
          });
        }
      }
    }

    // Objetos que desaparecieron durante más de 2,2 s
    for (const st of trackMap.values()) {
      if (!seen.has(st.trackId) && nowSec - st.lastSec > 2.2 && !events.some(e => e.kind === 'disappeared' && e.trackId === st.trackId)) {
        pushEvent({
          atSec: nowSec,
          kind: 'disappeared',
          title: `Desapareció ${st.label}`,
          detail: `Permaneció visible ${(st.lastSec - st.startSec).toFixed(1)} s.`,
          severity: 'info',
          trackId: st.trackId,
        });
      }
    }

    observerState.value = {
      ...observerState.value,
      objectCount: trackMap.size,
    };
  });

  ticker = setInterval(() => {
    if (!observerState.value.active) return;
    const elapsedSec = Number(((Date.now() - startedAt) / 1000).toFixed(1));
    let score = observerState.value.changeScore;
    if (latestFrame) {
      const grid = sampleLumaGrid(latestFrame);
      if (grid && prevLuma) {
        score = frameChangeScore(prevLuma, grid);
        maxChangeScore = Math.max(maxChangeScore, score);
        if (score >= 0.22 && elapsedSec - lastChangeEventSec >= 4) {
          lastChangeEventSec = elapsedSec;
          pushEvent({
            atSec: elapsedSec,
            kind: 'scene_change',
            title: 'Cambio relevante en la escena',
            detail: `Variación visual compensada por luz del ${Math.round(score * 100)} %.`,
            severity: score >= 0.42 ? 'anomaly' : 'notable',
            metricValue: Number(score.toFixed(3)),
            metricUnit: 'cambio',
          }, true);
        }
      }
      if (grid) prevLuma = grid;
    }
    observerState.value = {
      ...observerState.value,
      elapsedSec,
      changeScore: Number(score.toFixed(3)),
    };
  }, 600);
}

/** Detiene la observación, calcula métricas multimétodo y anomalías entre sesiones, y guarda la sesión. */
export async function stopObserving(): Promise<SessionRecord | null> {
  if (!observerState.value.active) return null;
  unsub?.();
  unsub = null;
  if (ticker) { clearInterval(ticker); ticker = null; }
  void wakeLock?.release?.().catch(() => {});
  wakeLock = null;

  const endedAt = Date.now();
  const durationSec = Math.max(0.5, Number(((endedAt - startedAt) / 1000).toFixed(2)));
  const trajectories: TrajectoryRecord[] = [...trackMap.values()].map(st => {
    const ramp = st.points.length >= 6 ? analyzeRamp(st.points) : undefined;
    const pendulum = st.points.length >= 12 ? analyzePendulum(st.points) : undefined;
    return {
      id: `tr:${st.trackId}`,
      trackId: st.trackId,
      label: st.label,
      conceptId: null,
      startSec: st.startSec,
      endSec: st.lastSec,
      dwellSec: Number(Math.max(0, st.lastSec - st.startSec).toFixed(2)),
      points: st.points,
      ramp: ramp?.valid ? ramp : undefined,
      pendulum: pendulum?.valid ? pendulum : undefined,
    };
  });

  // Comparación agregada contra sesiones previas con la misma etiqueta de escena
  const sameScene = liveSessions.value.filter(s => s.sceneTag === sceneTag);
  if (sameScene.length >= 2) {
    const prevCounts = sameScene.map(s => s.summary.objectCount);
    const zCount = robustAnomalyZ(trajectories.length, prevCounts);
    if (Math.abs(zCount) >= 2.2) {
      events.push({
        id: evId(),
        atSec: durationSec,
        kind: 'anomaly',
        title: 'Actividad distinta a sesiones previas',
        detail: `${trajectories.length} objetos frente a lo habitual en «${sceneTag}» (z = ${zCount > 0 ? '+' : ''}${zCount.toFixed(1)}).`,
        severity: 'anomaly',
        metricValue: trajectories.length,
        metricUnit: 'objetos',
        zScore: Number(zCount.toFixed(2)),
      });
    }
  }

  const zSummary = analyzeZones(trajectories, zones);
  const stamp = new Date(startedAt).toLocaleTimeString('es', {hour: '2-digit', minute: '2-digit'});
  const anomalyCount = events.filter(e => e.severity === 'anomaly').length;
  const headlineParts = [
    `${trajectories.length} ${trajectories.length === 1 ? 'objeto' : 'objetos'}`,
    `${durationSec.toFixed(0)} s`,
  ];
  if (zSummary.transits.length) headlineParts.push(`${zSummary.transits.length} tránsitos`);
  if (anomalyCount) headlineParts.push(`${anomalyCount} anomalías`);
  else if (maxChangeScore >= 0.22) headlineParts.push(`cambio ${Math.round(maxChangeScore * 100)} %`);

  const draft: SessionRecord = {
    id: `ses:${startedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    title: `Observación · ${sceneTag} (${stamp})`,
    sceneTag,
    mode: 'observe',
    startedAt,
    endedAt,
    durationSec,
    calibrated: false,
    sensor: lastSensor,
    zones,
    trajectories,
    events: [...events].sort((a, b) => a.atSec - b.atSec),
    summary: {
      objectCount: trajectories.length,
      eventCount: events.length,
      anomalyCount,
      changeScore: Number(maxChangeScore.toFixed(3)),
      headline: headlineParts.join(' · '),
    },
    updatedAt: endedAt,
  };

  observerState.value = {
    ...observerState.value,
    active: false,
    latestHeadline: draft.summary.headline,
  };

  const saved = await saveSession(draft);
  return saved.session;
}

/** Atajo limpio para crear una caja de zona en coordenadas normalizadas. */
export function makeZone(name: string, box: Box): ZoneDef {
  return {id: `z:${Date.now().toString(36)}`, name: name.trim().slice(0, 32) || 'Zona', kind: 'zone', box};
}
