// Observador autónomo de escena: deja la cámara observando, registra trayectorias coherentes,
// cambios compensados por luz, filtro de sacudida de cámara, entradas/salidas en zonas editables,
// modo agregado privado para escenas públicas y comparación automática con sesiones previas.
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {tracks, latestFrame} from '../perception/live.ts';
import type {SessionEvent, SessionRecord, TrajectoryPoint, TrajectoryRecord, ZoneDef} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones, frameChangeScore, frameShakeScore, pointInBox, robustAnomalyZ} from '../lab/physics.ts';
import {liveSessions, saveSession} from './store.ts';
import {getSceneZones, runtimePolicy, saveSceneZones} from './runtime.ts';

export type ZonePresetId = 'ab' | 'center' | 'door' | 'street';

export const ZONE_PRESETS: Record<ZonePresetId, {label: string; privacyMode: 'personal' | 'aggregate'; zones: ZoneDef[]}> = {
  ab: {
    label: 'Inicio → Final',
    privacyMode: 'personal',
    zones: [
      {id: 'z-a', name: 'Zona A', kind: 'zone', box: {x: 0.06, y: 0.2, w: 0.24, h: 0.6}},
      {id: 'z-b', name: 'Final', kind: 'zone', box: {x: 0.7, y: 0.2, w: 0.24, h: 0.6}},
    ],
  },
  center: {
    label: 'Cruce central',
    privacyMode: 'personal',
    zones: [
      {id: 'z-centro', name: 'Zona central', kind: 'zone', box: {x: 0.3, y: 0.22, w: 0.4, h: 0.56}},
    ],
  },
  door: {
    label: 'Puerta / Paso',
    privacyMode: 'personal',
    zones: [
      {id: 'z-izq', name: 'Entrada', kind: 'zone', box: {x: 0.08, y: 0.15, w: 0.32, h: 0.7}},
      {id: 'z-der', name: 'Salida', kind: 'zone', box: {x: 0.6, y: 0.15, w: 0.32, h: 0.7}},
    ],
  },
  street: {
    label: 'Calle agregada (sin miniaturas)',
    privacyMode: 'aggregate',
    zones: [
      {id: 'z-paso-1', name: 'Paso izquierdo', kind: 'zone', box: {x: 0.08, y: 0.3, w: 0.28, h: 0.45}},
      {id: 'z-paso-2', name: 'Paso derecho', kind: 'zone', box: {x: 0.64, y: 0.3, w: 0.28, h: 0.45}},
    ],
  },
};

export const defaultZones: ZoneDef[] = ZONE_PRESETS.ab.zones;

export interface ObserverState {
  active: boolean;
  startedAt: number;
  elapsedSec: number;
  sceneTag: string;
  privacyMode: 'personal' | 'aggregate';
  eventCount: number;
  objectCount: number;
  changeScore: number;
  cameraMovedCount: number;
  zones: ZoneDef[];
  latestHeadline: string;
}

export const observerState = signal<ObserverState>({
  active: false,
  startedAt: 0,
  elapsedSec: 0,
  sceneTag: 'escena',
  privacyMode: 'personal',
  eventCount: 0,
  objectCount: 0,
  changeScore: 0,
  cameraMovedCount: 0,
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
let privacyMode: 'personal' | 'aggregate' = 'personal';
let zones: ZoneDef[] = defaultZones;
let trackMap = new Map<number, ActiveTrackState>();
let events: SessionEvent[] = [];
let prevLuma: Float32Array | null = null;
let maxChangeScore = 0;
let lastChangeEventSec = -10;
let lastShakeEventSec = -10;
let cameraMovedCount = 0;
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

/** Rejilla 16×12 de luminancia en escala 0..255 (coherente con frameChangeScore y frameShakeScore). */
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
      out[i] = 0.299 * data[i * 4]! + 0.587 * data[i * 4 + 1]! + 0.114 * data[i * 4 + 2]!;
    }
    return out;
  } catch {
    return null;
  }
}

/** Captura una miniatura compacta (<= 200 px, sin EXIF). Nunca guarda miniaturas en modo agregado público. */
function captureThumb(frame: HTMLCanvasElement | null): string | undefined {
  if (privacyMode === 'aggregate' || !frame || thumbCount >= 12) return undefined;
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

/** Permite actualizar zonas antes o durante la observación y recordarlas para esa escena. */
export function setObserverZones(nextZones: ZoneDef[], tag = observerState.value.sceneTag): void {
  const valid = nextZones.length ? nextZones : defaultZones;
  zones = valid;
  observerState.value = {...observerState.value, zones: valid};
  void saveSceneZones(tag, valid);
}

/** Inicia la observación autónoma de la escena actual. */
export function startObserving(
  tag = 'escena',
  customZones?: ZoneDef[],
  mode: 'personal' | 'aggregate' = 'personal',
): void {
  if (observerState.value.active) return;
  startedAt = Date.now();
  sceneTag = tag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  privacyMode = mode;
  zones = customZones?.length ? customZones : (getSceneZones(sceneTag) ?? defaultZones);
  trackMap = new Map();
  events = [];
  prevLuma = latestFrame ? sampleLumaGrid(latestFrame) : null;
  maxChangeScore = 0;
  lastChangeEventSec = -10;
  lastShakeEventSec = -10;
  cameraMovedCount = 0;
  lastSensor = undefined;
  thumbCount = 0;

  void readDeviceTilt().then(s => { if (s) lastSensor = s; });
  const nav = navigator as Navigator & {wakeLock?: {request: (t: string) => Promise<{release: () => Promise<void>}>}};
  void nav.wakeLock?.request('screen').then(l => { wakeLock = l; }).catch(() => {});

  observerState.value = {
    active: true,
    startedAt,
    elapsedSec: 0,
    sceneTag,
    privacyMode,
    eventCount: 0,
    objectCount: 0,
    changeScore: 0,
    cameraMovedCount: 0,
    zones,
    latestHeadline: mode === 'aggregate' ? 'Observación agregada (sin miniaturas)…' : 'Observando escena…',
  };

  unsub = tracks.subscribe(list => {
    if (!observerState.value.active) return;
    const nowSec = Number(((Date.now() - startedAt) / 1000).toFixed(2));
    const seen = new Set<number>();

    for (const tr of list) {
      seen.add(tr.id);
      const cx = Number((tr.box.x + tr.box.w / 2).toFixed(4));
      const cy = Number((tr.box.y + tr.box.h / 2).toFixed(4));
      const label = privacyMode === 'aggregate' ? 'elemento' : (tr.name || 'objeto');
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
          detail: `Registrado en (${(cx * 100).toFixed(0)} %, ${(cy * 100).toFixed(0)} %).`,
          severity: 'info',
          trackId: tr.id,
          box: privacyMode === 'aggregate' ? undefined : tr.box,
        }, events.length < 4);
      } else {
        const dt = nowSec - state.lastSec;
        const dist = Math.hypot(cx - state.lastX, cy - state.lastY);
        if (dt >= 0.08 && state.points.length < 300) {
          state.points.push({t: nowSec, x: cx, y: cy});
        }
        if (privacyMode !== 'aggregate' && label !== 'objeto' && state.label === 'objeto') state.label = label;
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
              box: privacyMode === 'aggregate' ? undefined : tr.box,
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
            box: privacyMode === 'aggregate' ? undefined : tr.box,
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
            box: privacyMode === 'aggregate' ? undefined : tr.box,
          });
        }
      }
    }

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
        const shake = frameShakeScore(prevLuma, grid);
        const pol = runtimePolicy.value;
        if (score >= pol.sceneChangeThreshold) {
          if (shake >= pol.cameraShakeThreshold) {
            // Movimiento del propio teléfono: se anota sin contaminar las anomalías de escena.
            cameraMovedCount++;
            if (elapsedSec - lastShakeEventSec >= 5) {
              lastShakeEventSec = elapsedSec;
              pushEvent({
                atSec: elapsedSec,
                kind: 'scene_change',
                title: 'Movimiento de la cámara detectado',
                detail: `Desplazamiento global del encuadre (${Math.round(shake * 100)} % del plano). Cambio descartado como anomalía de escena.`,
                severity: 'info',
                metricValue: Number(shake.toFixed(2)),
                metricUnit: 'sacudida',
              }, false);
            }
          } else {
            maxChangeScore = Math.max(maxChangeScore, score);
            if (elapsedSec - lastChangeEventSec >= 4) {
              lastChangeEventSec = elapsedSec;
              pushEvent({
                atSec: elapsedSec,
                kind: 'scene_change',
                title: 'Cambio relevante en la escena',
                detail: `Variación visual compensada por luz del ${Math.round(score * 100)} % (encuadre estable).`,
                severity: score >= Math.max(0.38, pol.sceneChangeThreshold * 1.75) ? 'anomaly' : 'notable',
                metricValue: Number(score.toFixed(3)),
                metricUnit: 'cambio',
              }, true);
            }
          }
        }
      }
      if (grid) prevLuma = grid;
    }
    observerState.value = {
      ...observerState.value,
      elapsedSec,
      changeScore: Number(score.toFixed(3)),
      cameraMovedCount,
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
        detail: `${trajectories.length} elementos frente a lo habitual en «${sceneTag}» (z = ${zCount > 0 ? '+' : ''}${zCount.toFixed(1)}).`,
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
    `${trajectories.length} ${trajectories.length === 1 ? 'elemento' : 'elementos'}`,
    `${durationSec.toFixed(0)} s`,
  ];
  if (zSummary.transits.length) headlineParts.push(`${zSummary.transits.length} tránsitos`);
  if (anomalyCount) headlineParts.push(`${anomalyCount} anomalías`);
  else if (maxChangeScore >= runtimePolicy.value.sceneChangeThreshold) headlineParts.push(`cambio ${Math.round(maxChangeScore * 100)} %`);
  if (privacyMode === 'aggregate') headlineParts.push('agregado');

  const draft: SessionRecord = {
    id: `ses:${startedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    title: `${privacyMode === 'aggregate' ? 'Agregado' : 'Observación'} · ${sceneTag} (${stamp})`,
    sceneTag,
    mode: 'observe',
    privacyMode,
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
