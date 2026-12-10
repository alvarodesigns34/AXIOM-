// Observador autónomo de escena:
// - Respeta estrictamente el modo «Calle agregada» (0 miniaturas, 0 trayectorias individuales; solo métricas agregadas).
// - Guarda puntos de control cada ~5 s y al ocultarse la pestaña en IndexedDB para recuperar sesiones interrumpidas
//   PRESERVANDO los recuentos agregados, anotando el hueco e impidiendo duplicados al reintentar.
// - Estima el movimiento global de la cámara (egomotion.ts) y refiere las trayectorias a la escena: un objeto quieto
//   no «se mueve» al panear y uno seguido por la cámara no parece detenido. Explica qué referencia (zonas o
//   calibración) deja de ser fiable cuando el encuadre se desplaza.
// - Calcula `captureQuality` para que la investigación pondere la calidad real de la captura.
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';
import {tracks, latestFrame, lowLight, focus, people as livePeople} from '../perception/live.ts';
import {PeopleSeries, type PeopleBucket} from '../perception/people.ts';
import {priorName} from '../perception/experimental.ts';
import {ProvisionalLedger, type ProvisionalObservation} from './progressive.ts';
import {getMeta, setMeta} from '../memory/db.ts';
import type {AggregateMetrics, SessionEvent, SessionRecord, TrajectoryPoint, TrajectoryRecord, ZoneDef} from './types.ts';
import {analyzePendulum, analyzeRamp, analyzeZones, countLineCrossings, frameChangeScore, pointInBox, robustAnomalyZ} from '../lab/physics.ts';
import {CameraTrack, describeCameraMotion, isCameraMotion, lumaGridFrom} from '../perception/egomotion.ts';
import {liveSessions, saveSession} from './store.ts';
import {getSceneSetup, runtimePolicy, saveSceneSetup} from './runtime.ts';
import {num} from './es.ts';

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
    label: 'Línea de cruce central',
    privacyMode: 'personal',
    zones: [
      {id: 'z-linea', name: 'Línea central', kind: 'line', box: {x: 0.48, y: 0.12, w: 0.04, h: 0.76}},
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
    label: 'Calle agregada (privado)',
    privacyMode: 'aggregate',
    zones: [
      {id: 'z-paso-1', name: 'Paso izquierdo', kind: 'line', box: {x: 0.28, y: 0.2, w: 0.04, h: 0.6}},
      {id: 'z-paso-2', name: 'Paso derecho', kind: 'line', box: {x: 0.7, y: 0.2, w: 0.04, h: 0.6}},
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
  referenceReliable: boolean;
  zones: ZoneDef[];
  latestHeadline: string;
  /** Movimiento de la cámara en el último intervalo («paneo a la derecha»…), o null si el encuadre está quieto. */
  cameraMotion?: string | null;
  /** Observaciones provisionales vigentes (locales, sin confirmar) para el visor. */
  provisional?: ProvisionalObservation[];
  /** Personas visibles ahora (estimación local y anónima) y máximo en la grabación. */
  peopleNow?: number;
  peoplePeak?: number;
  /** Últimos eventos registrados (más reciente primero). */
  recent?: {atSec: number; title: string; kind: SessionEvent['kind']}[];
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
  referenceReliable: true,
  zones: defaultZones,
  latestHeadline: '',
});

export interface InterruptedDraft {
  /** Identificador determinista para que recuperar/reintentar sea idempotente y jamás cree duplicados. */
  draftId: string;
  startedAt: number;
  lastSavedAt: number;
  sceneTag: string;
  privacyMode: 'personal' | 'aggregate';
  zones: ZoneDef[];
  events: SessionEvent[];
  /** Siempre [] en modo agregado; trayectorias reales en modo personal. */
  trajectories: TrajectoryRecord[];
  /** Recuento real acumulado hasta el punto de control (imprescindible para modo agregado). */
  objectCount: number;
  /** Totales agregados precalculados hasta el punto de control sin guardar trayectorias individuales. */
  aggregate?: AggregateMetrics;
  maxChangeScore: number;
  cameraMovedCount?: number;
  referenceReliable?: boolean;
  sensor?: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number};
}

export const interruptedDraft = signal<InterruptedDraft | null>(null);

const DRAFT_KEY = 'axiom-observer-draft';

interface ActiveTrackState {
  trackId: number;
  label: string;
  startSec: number;
  lastSec: number;
  lastX: number;
  lastY: number;
  stillSince: number | null;
  stoppedReported: boolean;
  /** Desplazamiento acumulado en la escena: «se detuvo» solo tiene sentido si antes se movió. */
  travelled: number;
  inZones: Set<string>;
  points: TrajectoryPoint[];
}

let unsub: (() => void) | null = null;
let unsubPeople: (() => void) | null = null;
/** Objetos ya presentes al empezar: un único evento de inventario inicial en vez de un «apareció» por objeto. */
let initialSeen: string[] = [];
let initialReported = false;
let peopleSeries = new PeopleSeries(5);
let peoplePeak = 0;
let ticker: ReturnType<typeof setInterval> | null = null;
let visHandler: (() => void) | null = null;
let wakeLock: {release: () => Promise<void>} | null = null;
let currentDraftId = '';
let startedAt = 0;
let sceneTag = 'escena';
let privacyMode: 'personal' | 'aggregate' = 'personal';
let zones: ZoneDef[] = defaultZones;
let trackMap = new Map<number, ActiveTrackState>();
let events: SessionEvent[] = [];
let prevLuma: Float32Array | null = null;
let camTrack = new CameraTrack();
let lastEgoAt = 0;
/** Desplazamiento de cámara acumulado desde el último tic (fracciones de imagen). */
let tickShift = {dx: 0, dy: 0, n: 0};
let maxChangeScore = 0;
let lastChangeEventSec = -10;
let lastShakeEventSec = -10;
let cameraMovedCount = 0;
let lightShiftCount = 0;
let referenceReliable = true;
let lastSensor: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number} | undefined;
let thumbCount = 0;
let tickCount = 0;
let ledger = new ProvisionalLedger();
/** Lecturas de Mistral durante la grabación (provisionales), añadidas desde fuera del observador. */
let external: ProvisionalObservation[] = [];
let lastConceptSec = -10;
/** Cada cuántos segundos se toma una muestra de conceptos del foco para el análisis progresivo. */
const CONCEPT_EVERY_SEC = 4;
let lowLightTicks = 0;
let recoveringLock: Promise<SessionRecord | null> | null = null;

/** Calcula un resumen objetivo de calidad de captura para ponderar conclusiones e incertidumbre. */
export function assessCaptureQuality(input: {
  fps?: number;
  shakeEvents: number;
  lightShifts: number;
  referenceReliable: boolean;
  /** Fracción del tiempo con realce nocturno activo (0–1). */
  lowLightFraction?: number;
}): NonNullable<SessionRecord['captureQuality']> {
  let grade: 'alta' | 'media' | 'baja' = 'alta';
  const notes: string[] = [];
  if (!input.referenceReliable || input.shakeEvents >= 2) {
    grade = 'baja';
    notes.push(`encuadre inestable (${input.shakeEvents} sacudida(s), referencia desplazada)`);
  } else if (input.shakeEvents === 1) {
    grade = 'media';
    notes.push('1 sacudida breve detectada');
  }
  if (input.lightShifts >= 3) {
    grade = grade === 'alta' ? 'media' : 'baja';
    notes.push(`${input.lightShifts} cambios bruscos de iluminación`);
  } else if (input.lightShifts >= 1) {
    notes.push(`${input.lightShifts} variación(es) de luz compensada(s)`);
  }
  if ((input.lowLightFraction ?? 0) >= 0.25) {
    const pct = Math.round((input.lowLightFraction ?? 0) * 100);
    if ((input.lowLightFraction ?? 0) >= 0.6 && grade === 'alta') grade = 'media';
    notes.push(`poca luz: realce nocturno en el ${pct} % de la captura`);
  }
  if (input.fps !== undefined && input.fps < 4) {
    grade = grade === 'alta' ? 'media' : 'baja';
    notes.push(`cadencia baja (${num(input.fps, 1)} fps)`);
  }
  return {
    fps: input.fps,
    shakeEvents: input.shakeEvents,
    lightShifts: input.lightShifts,
    referenceReliable: input.referenceReliable,
    grade,
    note: notes.length ? notes.join(' · ') : 'Encuadre estable y referencia fiable.',
  };
}

/** Construye un punto de control persistible sin filtrar trayectorias individuales en modo agregado. */
export function buildDraftCheckpoint(now = Date.now()): InterruptedDraft {
  const durationSec = Math.max(0.5, Number(((now - startedAt) / 1000).toFixed(2)));
  const currentTrajs = buildTrajectoryRecords();
  const isAgg = privacyMode === 'aggregate';
  const aggregate = isAgg ? buildAggregateMetrics(currentTrajs, zones, durationSec) : undefined;
  return {
    draftId: currentDraftId || `ses:rec-${startedAt.toString(36)}`,
    startedAt,
    lastSavedAt: now,
    sceneTag,
    privacyMode,
    zones,
    events: events.slice(-60).map(e => isAgg ? {...e, thumb: undefined, box: undefined, trackId: undefined} : e),
    trajectories: isAgg ? [] : currentTrajs,
    objectCount: currentTrajs.length,
    aggregate,
    maxChangeScore,
    cameraMovedCount,
    referenceReliable,
    sensor: lastSensor,
  };
}

/** Comprueba al arrancar si quedó una observación interrumpida recuperable en IndexedDB. */
export async function checkInterruptedObservation(): Promise<InterruptedDraft | null> {
  if (typeof indexedDB === 'undefined') return null;
  const draft = await getMeta<InterruptedDraft | null>(DRAFT_KEY).catch(() => null);
  interruptedDraft.value = draft ?? null;
  return draft ?? null;
}

/**
 * Recupera una sesión interrumpida anotando explícitamente el hueco temporal por cierre/pausa:
 * - Preserva el recuento y totales agregados (`objectCount`, `aggregate`) sin guardar trayectorias individuales en modo agregado.
 * - Es 100 % idempotente: usa `draftId` determinista + lock para impedir duplicados ante doble toque o reintento.
 */
export async function recoverInterruptedObservation(): Promise<SessionRecord | null> {
  if (recoveringLock) return recoveringLock;
  const draft = interruptedDraft.value;
  if (!draft) return null;

  recoveringLock = (async () => {
    const id = draft.draftId || `ses:rec-${draft.startedAt.toString(36)}`;
    // Si ya se recuperó en un intento previo que falló al limpiar el borrador, devolvemos la sesión existente sin duplicar.
    const already = liveSessions.value.find(s => s.id === id);
    if (already) {
      interruptedDraft.value = null;
      if (typeof indexedDB !== 'undefined') await setMeta(DRAFT_KEY, null).catch(() => {});
      return already;
    }

    const durationSec = Math.max(1, Number(((draft.lastSavedAt - draft.startedAt) / 1000).toFixed(2)));
    const gapSec = Math.max(0, Math.round((Date.now() - draft.lastSavedAt) / 1000));
    const hasGap = draft.events.some(e => e.kind === 'session_gap');
    const gapEvent: SessionEvent = {
      id: `ev:gap-${id}`,
      atSec: durationSec,
      kind: 'session_gap',
      title: 'Sesión recuperada tras interrupción',
      detail: gapSec >= 3
        ? `La captura se interrumpió (hueco de ~${gapSec} s hasta la recuperación) y se restauró el último punto de control sin pérdida de totales.`
        : 'La captura se interrumpió (cambio de aplicación, pérdida de cámara o recarga) y se restauró el último punto de control guardado.',
      severity: 'notable',
      metricValue: gapSec,
      metricUnit: 's',
    };
    const final = finalizeSessionRecord({
      id,
      startedAt: draft.startedAt,
      endedAt: draft.lastSavedAt,
      sceneTag: draft.sceneTag,
      privacyMode: draft.privacyMode,
      zones: draft.zones,
      trajectories: draft.trajectories,
      objectCount: draft.objectCount,
      aggregate: draft.aggregate,
      events: hasGap ? draft.events : [...draft.events, gapEvent],
      maxChangeScore: draft.maxChangeScore,
      sensor: draft.sensor,
      captureQuality: assessCaptureQuality({
        shakeEvents: draft.cameraMovedCount ?? draft.events.filter(e => e.kind === 'camera_moved').length,
        lightShifts: 0,
        referenceReliable: draft.referenceReliable ?? true,
      }),
    });
    const saved = await saveSession(final);
    interruptedDraft.value = null;
    if (typeof indexedDB !== 'undefined') await setMeta(DRAFT_KEY, null).catch(() => {});
    return saved.session;
  })().finally(() => {
    recoveringLock = null;
  });

  return recoveringLock;
}

export async function discardInterruptedObservation(): Promise<void> {
  interruptedDraft.value = null;
  if (typeof indexedDB !== 'undefined') await setMeta(DRAFT_KEY, null).catch(() => {});
}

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
      out[i] = 0.299 * data[i * 4]! + 0.587 * data[i * 4 + 1]! + 0.114 * data[i * 4 + 2]!;
    }
    return out;
  } catch {
    return null;
  }
}

function meanLuma(grid: Float32Array): number {
  let s = 0;
  for (let i = 0; i < grid.length; i++) s += grid[i]!;
  return s / Math.max(1, grid.length);
}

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
    thumb: withThumb && privacyMode !== 'aggregate' ? captureThumb(latestFrame) : undefined,
    box: privacyMode === 'aggregate' ? undefined : ev.box,
  };
  events.push(full);
  observerState.value = {
    ...observerState.value,
    eventCount: events.length,
    latestHeadline: full.title,
    recent: events.slice(-3).reverse().map(e => ({atSec: e.atSec, title: e.title, kind: e.kind})),
  };
}

/** Añade observaciones provisionales externas (lectura de Mistral durante la grabación) a la sesión en curso. */
export function addExternalProvisional(list: ProvisionalObservation[]): void {
  if (!observerState.value.active || !list.length) return;
  external.push(...list);
  observerState.value = {...observerState.value, provisional: [...external.slice(-1), ...ledger.current(3)]};
}

/** Calcula métricas estrictamente agregadas para sesiones públicas (0 miniaturas, 0 trayectorias individuales). */
export function buildAggregateMetrics(
  trajectories: TrajectoryRecord[],
  sessionZones: ZoneDef[],
  durationSec: number,
): AggregateMetrics {
  const binSize = Math.max(5, Math.min(30, Math.ceil(durationSec / 6)));
  const binCount = Math.max(1, Math.ceil(durationSec / binSize));
  const bins = Array.from({length: binCount}, (_, i) => ({tSec: i * binSize, count: 0}));
  for (const tr of trajectories) {
    const idx = Math.min(binCount - 1, Math.max(0, Math.floor(tr.startSec / binSize)));
    bins[idx]!.count++;
  }
  const zRes = analyzeZones(trajectories, sessionZones);
  const zoneEntries: Record<string, number> = {};
  for (const z of zRes.perZone) zoneEntries[z.zoneName] = z.entries;
  const lineCrossings: Record<string, number> = {};
  for (const z of sessionZones) {
    lineCrossings[z.name] = countLineCrossings(trajectories, z).length;
  }
  const meanDwellSec = trajectories.length
    ? Number((trajectories.reduce((s, t) => s + t.dwellSec, 0) / trajectories.length).toFixed(2))
    : 0;
  return {bins, zoneEntries, lineCrossings, meanDwellSec};
}

/** Construye una SessionRecord coherente con su modo de privacidad (agregado real sin trayectorias ni miniaturas). */
export function finalizeSessionRecord(input: {
  id?: string;
  startedAt: number;
  endedAt: number;
  sceneTag: string;
  privacyMode: 'personal' | 'aggregate';
  zones: ZoneDef[];
  trajectories: TrajectoryRecord[];
  /** Recuento preservado cuando los totales vienen de un borrador agregado sin trayectorias individuales. */
  objectCount?: number;
  /** Métricas agregadas precalculadas cuando se restaura un borrador agregado. */
  aggregate?: AggregateMetrics;
  events: SessionEvent[];
  maxChangeScore: number;
  sensor?: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number};
  mode?: SessionRecord['mode'];
  title?: string;
  videoName?: string;
  videoMeta?: SessionRecord['videoMeta'];
  captureQuality?: SessionRecord['captureQuality'];
  trimRange?: [number, number];
  provisional?: ProvisionalObservation[];
  people?: PeopleBucket[];
}): SessionRecord {
  const durationSec = Math.max(0.5, Number(((input.endedAt - input.startedAt) / 1000).toFixed(2)));
  const isAgg = input.privacyMode === 'aggregate';
  const aggregate = isAgg
    ? (input.aggregate ?? buildAggregateMetrics(input.trajectories, input.zones, durationSec))
    : undefined;
  const resolvedCount = isAgg
    ? Math.max(
      input.trajectories.length,
      input.objectCount ?? 0,
      aggregate ? aggregate.bins.reduce((s, b) => s + b.count, 0) : 0,
    )
    : input.trajectories.length;
  const zSummary = analyzeZones(input.trajectories, input.zones);
  const cleanEvents = input.events
    .map(e => ({
      ...e,
      atSec: Number(Math.min(durationSec, Math.max(0, e.atSec)).toFixed(2)),
      ...(isAgg ? {thumb: undefined, box: undefined, trackId: undefined} : {}),
    }))
    .filter(e => !(isAgg && (e.kind === 'appeared' || e.kind === 'disappeared')))
    .sort((a, b) => a.atSec - b.atSec);

  if (isAgg && aggregate) {
    const totalCross = Object.values(aggregate.lineCrossings).reduce((a, b) => a + b, 0);
    cleanEvents.push({
      id: evId(),
      atSec: durationSec,
      kind: 'measurement',
      title: `Resumen agregado: ${resolvedCount} ${resolvedCount === 1 ? 'paso' : 'pasos'} · ${totalCross} cruces`,
      detail: `Modo privado agregado (sin miniaturas ni trayectorias individuales). Permanencia media: ${num(aggregate.meanDwellSec, 1)} s.`,
      severity: 'info',
      metricValue: resolvedCount,
      metricUnit: 'elementos',
    });
  }

  const stamp = new Date(input.startedAt).toLocaleTimeString('es', {hour: '2-digit', minute: '2-digit'});
  const anomalyCount = cleanEvents.filter(e => e.severity === 'anomaly').length;
  const headlineParts = [
    `${resolvedCount} ${resolvedCount === 1 ? 'elemento' : 'elementos'}`,
    `${num(durationSec, 0)} s`,
  ];
  if (zSummary.transits.length && !isAgg) headlineParts.push(`${zSummary.transits.length} tránsitos`);
  if (isAgg && aggregate) {
    const totalCross = Object.values(aggregate.lineCrossings).reduce((a, b) => a + b, 0);
    if (totalCross) headlineParts.push(`${totalCross} cruces`);
    headlineParts.push('agregado privado');
  }
  if (anomalyCount) headlineParts.push(`${anomalyCount} anomalías`);
  else if (input.maxChangeScore >= runtimePolicy.value.sceneChangeThreshold) headlineParts.push(`cambio ${Math.round(input.maxChangeScore * 100)} %`);

  const quality = input.captureQuality ?? assessCaptureQuality({
    shakeEvents: cleanEvents.filter(e => e.kind === 'camera_moved').length,
    lightShifts: 0,
    referenceReliable: cleanEvents.filter(e => e.kind === 'camera_moved').length < 2,
  });

  return {
    id: input.id ?? `ses:${input.startedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
    title: input.title ?? `${isAgg ? 'Calle agregada' : 'Grabación'} · ${input.sceneTag} (${stamp})`,
    sceneTag: input.sceneTag,
    mode: input.mode ?? 'observe',
    privacyMode: input.privacyMode,
    aggregate,
    videoName: input.videoName,
    videoMeta: input.videoMeta,
    captureQuality: quality,
    trimRange: input.trimRange,
    provisional: input.provisional?.length ? input.provisional : undefined,
    people: input.people?.some(b => b.frames > 0) ? input.people : undefined,
    startedAt: input.startedAt,
    endedAt: input.endedAt,
    durationSec,
    calibrated: false,
    sensor: input.sensor,
    zones: input.zones,
    // En modo agregado NO se conservan trayectorias individuales (ni en local ni al sincronizar).
    trajectories: isAgg ? [] : input.trajectories,
    events: cleanEvents,
    summary: {
      objectCount: resolvedCount,
      eventCount: cleanEvents.length,
      anomalyCount,
      changeScore: Number(input.maxChangeScore.toFixed(3)),
      headline: headlineParts.join(' · '),
    },
    updatedAt: input.endedAt,
  };
}

/** Permite actualizar zonas y modo de privacidad del montaje actual y recordarlos para futuras sesiones. */
export function setObserverZones(
  nextZones: ZoneDef[],
  tag = runtimePolicy.value.activeSceneTag,
  nextPrivacy?: 'personal' | 'aggregate',
): void {
  const valid = nextZones.length ? nextZones : defaultZones;
  zones = valid;
  const resolvedPrivacy = nextPrivacy ?? getSceneSetup(tag)?.privacyMode ?? observerState.value.privacyMode;
  privacyMode = resolvedPrivacy;
  observerState.value = {...observerState.value, sceneTag: tag, zones: valid, privacyMode: resolvedPrivacy};
  void saveSceneSetup({sceneTag: tag, name: tag, zones: valid, privacyMode: resolvedPrivacy});
}

function flushDraftCheckpoint(): void {
  if (!observerState.value.active || typeof indexedDB === 'undefined') return;
  const draft = buildDraftCheckpoint(Date.now());
  void setMeta(DRAFT_KEY, draft).catch(() => {});
}

/** Inicia la observación autónoma leyendo el montaje activo (SceneSetup) si no se pasan parámetros explícitos. */
export function startObserving(
  tag?: string,
  customZones?: ZoneDef[],
  mode?: 'personal' | 'aggregate',
): void {
  if (observerState.value.active) return;
  const activeTag = (tag ?? runtimePolicy.value.activeSceneTag ?? 'escena').trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 48) || 'escena';
  const savedSetup = getSceneSetup(activeTag);
  startedAt = Date.now();
  currentDraftId = `ses:obs-${startedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  sceneTag = activeTag;
  privacyMode = mode ?? savedSetup?.privacyMode ?? 'personal';
  zones = customZones?.length ? customZones : (savedSetup?.zones.length ? savedSetup.zones : defaultZones);
  trackMap = new Map();
  events = [];
  prevLuma = latestFrame ? sampleLumaGrid(latestFrame) : null;
  camTrack = new CameraTrack();
  lastEgoAt = 0;
  tickShift = {dx: 0, dy: 0, n: 0};
  maxChangeScore = 0;
  lastChangeEventSec = -10;
  lastShakeEventSec = -10;
  cameraMovedCount = 0;
  lightShiftCount = 0;
  referenceReliable = true;
  lastSensor = undefined;
  thumbCount = 0;
  tickCount = 0;
  lowLightTicks = 0;
  ledger = new ProvisionalLedger();
  external = [];
  lastConceptSec = -10;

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
    referenceReliable: true,
    zones,
    latestHeadline: privacyMode === 'aggregate' ? 'Observación agregada privada (sin miniaturas ni pistas)…' : 'Observando escena…',
  };

  if (typeof document !== 'undefined') {
    visHandler = () => { if (document.hidden) flushDraftCheckpoint(); };
    document.addEventListener('visibilitychange', visHandler);
  }

  peopleSeries = new PeopleSeries(5);
  peoplePeak = 0;
  initialSeen = [];
  initialReported = false;
  let lastPeopleAt = 0;
  // Presencia humana: solo cifras agregadas por tramos de 5 s; ni cajas, ni posiciones, ni identificadores.
  unsubPeople = livePeople.subscribe(p => {
    if (!observerState.value.active || !p.at || p.at === lastPeopleAt) return;
    lastPeopleAt = p.at;
    peopleSeries.add((p.at - startedAt) / 1000, p);
    peoplePeak = Math.max(peoplePeak, p.count);
    if (observerState.value.peopleNow !== p.count || observerState.value.peoplePeak !== peoplePeak) {
      observerState.value = {...observerState.value, peopleNow: p.count, peoplePeak};
    }
  });

  unsub = tracks.subscribe(list => {
    if (!observerState.value.active) return;
    const nowSec = Number(((Date.now() - startedAt) / 1000).toFixed(2));
    const seen = new Set<number>();
    // Egomovimiento al ritmo del detector (como mucho ~11 veces por segundo): las posiciones se refieren a la escena.
    const nowMs = Date.now();
    if (latestFrame && nowMs - lastEgoAt >= 90) {
      lastEgoAt = nowMs;
      const grid = lumaGridFrom(latestFrame);
      const shift = grid ? camTrack.push(grid) : null;
      if (shift && grid && isCameraMotion(shift, grid.w, grid.h)) {
        tickShift = {dx: tickShift.dx + shift.dx, dy: tickShift.dy + shift.dy, n: tickShift.n + 1};
      }
    }

    for (const tr of list) {
      seen.add(tr.id);
      const cx = Number((tr.box.x + tr.box.w / 2).toFixed(4));
      const cy = Number((tr.box.y + tr.box.h / 2).toFixed(4));
      // Coordenadas de escena (descontado el desplazamiento de la cámara); las zonas siguen en coordenadas de imagen.
      const scene = camTrack.toScene(cx, cy);
      const sx = Number(scene.x.toFixed(4));
      const sy = Number(scene.y.toFixed(4));
      const label = privacyMode === 'aggregate' ? 'elemento' : (tr.name || 'objeto');
      let state = trackMap.get(tr.id);
      if (!state) {
        state = {
          trackId: tr.id,
          label,
          startSec: nowSec,
          lastSec: nowSec,
          lastX: sx,
          lastY: sy,
          stillSince: null,
          stoppedReported: false,
          travelled: 0,
          // Lo que ya está dentro de una zona al aparecer no «entra» en ella: se marca sin evento.
          inZones: new Set(zones.filter(z => pointInBox(cx, cy, z.box)).map(z => z.id)),
          points: [{t: nowSec, x: sx, y: sy}],
        };
        trackMap.set(tr.id, state);
        if (privacyMode !== 'aggregate' && nowSec < 1.5 && !initialReported) {
          initialSeen.push(label);
        } else if (privacyMode !== 'aggregate') {
          pushEvent({
            atSec: nowSec,
            kind: 'appeared',
            title: `Apareció ${label}`,
            detail: `Registrado en (${num((cx * 100), 0)} %, ${num((cy * 100), 0)} %).`,
            severity: 'info',
            trackId: tr.id,
            box: tr.box,
          }, events.length < 4);
        }
      } else {
        const dt = nowSec - state.lastSec;
        const dist = Math.hypot(sx - state.lastX, sy - state.lastY);
        if (dist >= 0.012) state.travelled += dist;
        if (dt >= 0.08 && state.points.length < 300) {
          state.points.push({t: nowSec, x: sx, y: sy});
        }
        if (privacyMode !== 'aggregate' && label !== 'objeto' && state.label === 'objeto') state.label = label;
        if (dist < 0.012) {
          state.stillSince ??= nowSec;
          if (!state.stoppedReported && state.travelled >= 0.05 && nowSec - state.stillSince >= 1.5) {
            state.stoppedReported = true;
            if (privacyMode !== 'aggregate') {
              pushEvent({
                atSec: nowSec,
                kind: 'stopped',
                title: `${state.label} se detuvo`,
                detail: `Sin desplazamiento significativo durante ${num((nowSec - state.stillSince), 1)} s.`,
                severity: 'info',
                trackId: tr.id,
                box: tr.box,
              });
            }
          }
        } else {
          state.stillSince = null;
          state.stoppedReported = false;
        }
        state.lastSec = nowSec;
        state.lastX = sx;
        state.lastY = sy;
      }

      for (const z of zones) {
        const inside = pointInBox(cx, cy, z.box);
        const wasInside = state.inZones.has(z.id);
        if (inside && !wasInside) {
          state.inZones.add(z.id);
          pushEvent({
            atSec: nowSec,
            kind: z.kind === 'line' ? 'line_cross' : 'zone_enter',
            title: privacyMode === 'aggregate' ? `Cruce en ${z.name}` : `${state.label} entró en ${z.name}`,
            detail: `Registrado en ${z.name} a los ${num(nowSec, 1)} s.`,
            severity: 'notable',
            trackId: privacyMode === 'aggregate' ? undefined : tr.id,
            zoneId: z.id,
            box: privacyMode === 'aggregate' ? undefined : tr.box,
          }, true);
        } else if (!inside && wasInside) {
          state.inZones.delete(z.id);
          if (privacyMode !== 'aggregate') {
            pushEvent({
              atSec: nowSec,
              kind: 'zone_exit',
              title: `${state.label} salió de ${z.name}`,
              detail: `Salida de ${z.name} a los ${num(nowSec, 1)} s.`,
              severity: 'info',
              trackId: tr.id,
              zoneId: z.id,
              box: tr.box,
            });
          }
        }
      }
    }

    if (privacyMode !== 'aggregate') {
      for (const st of trackMap.values()) {
        if (!seen.has(st.trackId) && nowSec - st.lastSec > 2.2 && !events.some(e => e.kind === 'disappeared' && e.trackId === st.trackId)) {
          pushEvent({
            atSec: nowSec,
            kind: 'disappeared',
            title: `Desapareció ${st.label}`,
            detail: `Permaneció visible ${num((st.lastSec - st.startSec), 1)} s.`,
            severity: 'info',
            trackId: st.trackId,
          });
        }
      }
    }

    observerState.value = {
      ...observerState.value,
      objectCount: trackMap.size,
    };
  });

  ticker = setInterval(() => {
    if (!observerState.value.active) return;
    tickCount++;
    if (!initialReported && (Date.now() - startedAt) / 1000 >= 1.5) {
      initialReported = true;
      if (initialSeen.length && privacyMode !== 'aggregate') {
        const counts = new Map<string, number>();
        for (const l of initialSeen) counts.set(l, (counts.get(l) ?? 0) + 1);
        const list = [...counts].map(([l, n]) => (n > 1 ? `${n} × ${l}` : l)).join(', ');
        pushEvent({atSec: 0, kind: 'appeared', title: `Al empezar: ${list}`,
          detail: `${initialSeen.length} ${initialSeen.length === 1 ? 'objeto ya estaba' : 'objetos ya estaban'} a la vista al iniciar la grabación.`,
          severity: 'info'}, true);
      }
    }
    if (lowLight.value.active) lowLightTicks++;
    const elapsedSec = Number(((Date.now() - startedAt) / 1000).toFixed(1));
    let score = observerState.value.changeScore;
    if (latestFrame) {
      const grid = sampleLumaGrid(latestFrame);
      if (grid && prevLuma) {
        if (Math.abs(meanLuma(grid) - meanLuma(prevLuma)) >= 18) lightShiftCount++;
        score = frameChangeScore(prevLuma, grid);
        const pol = runtimePolicy.value;
        const moved = Math.hypot(tickShift.dx, tickShift.dy);
        if (tickShift.n > 0 && moved >= 0.02) {
          // La cámara se desplazó en este intervalo: no es un cambio de escena, y las zonas fijas en la imagen dejan de
          // apuntar al mismo sitio en cuanto el desplazamiento acumulado supera el 5 % del encuadre.
          cameraMovedCount++;
          if (Math.hypot(camTrack.offsetX, camTrack.offsetY) >= 0.05) referenceReliable = false;
          if (elapsedSec - lastShakeEventSec >= 5) {
            lastShakeEventSec = elapsedSec;
            const zoneList = zones.map(z => z.name).join(', ') || 'encuadre';
            pushEvent({
              atSec: elapsedSec,
              kind: 'camera_moved',
              title: `Cámara en movimiento: ${describeCameraMotion(tickShift)}`,
              detail: `El encuadre se desplazó un ${Math.round(moved * 100)} % de la imagen. Las trayectorias se refieren a la escena (movimiento de cámara descontado); las zonas (${zoneList}) están fijas en la imagen y pueden haber perdido alineación.`,
              severity: 'notable',
              metricValue: Number(moved.toFixed(3)),
              metricUnit: 'desplazamiento',
            }, false);
          }
        } else if (score >= pol.sceneChangeThreshold) {
          maxChangeScore = Math.max(maxChangeScore, score);
          if (elapsedSec - lastChangeEventSec >= 4) {
            lastChangeEventSec = elapsedSec;
            pushEvent({
              atSec: elapsedSec,
              kind: 'scene_change',
              title: 'Cambio relevante en la escena',
              detail: `Variación visual compensada por luz del ${Math.round(score * 100)} % sin desplazamiento de la cámara.`,
              severity: score >= Math.max(0.38, pol.sceneChangeThreshold * 1.75) ? 'anomaly' : 'notable',
              metricValue: Number(score.toFixed(3)),
              metricUnit: 'cambio',
            }, true);
          }
        }
      }
      if (grid) prevLuma = grid;
    }

    // Análisis progresivo local: cada ~4 s, los conceptos estables del foco (motor de precisión) y el movimiento de la
    // cámara alimentan observaciones provisionales con intervalo y apoyo. Nada sale del dispositivo aquí.
    const camDesc = tickShift.n > 0 && Math.hypot(tickShift.dx, tickShift.dy) >= 0.02 ? describeCameraMotion(tickShift) : null;
    if (camDesc) ledger.addCamera(elapsedSec, camDesc);
    if (elapsedSec - lastConceptSec >= CONCEPT_EVERY_SEC) {
      lastConceptSec = elapsedSec;
      const rec = focus.value?.recognition;
      const fresh = rec && Date.now() - rec.at < 6000 ? rec : null;
      const concepts = [
        ...(fresh?.stable && fresh.name ? [{name: fresh.name, p: 0.9}] : []),
        ...(fresh?.prior?.classId && fresh.prior.confidence >= 0.5 ? [{name: priorName(fresh.prior.classId), p: fresh.prior.confidence}] : []),
        ...(fresh?.tags ?? []).map(t => ({name: t.name, p: t.p})),
      ];
      ledger.addConcepts(elapsedSec, concepts);
    }

    // Punto de control automático cada ~5 s para poder recuperar sesiones largas (incluso agregadas) sin pérdida de totales
    if (tickCount % 8 === 0) flushDraftCheckpoint();

    observerState.value = {
      ...observerState.value,
      elapsedSec,
      changeScore: Number(score.toFixed(3)),
      cameraMovedCount,
      referenceReliable,
      cameraMotion: camDesc,
      provisional: [...external.slice(-1), ...ledger.current(3)],
    };
    tickShift = {dx: 0, dy: 0, n: 0};
  }, 600);
}

function buildTrajectoryRecords(): TrajectoryRecord[] {
  return [...trackMap.values()].map(st => {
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
}

/** Detiene la observación, calcula métricas multimétodo/agregadas y guarda la sesión. */
export async function stopObserving(): Promise<SessionRecord | null> {
  if (!observerState.value.active) return null;
  unsub?.();
  unsub = null;
  unsubPeople?.();
  unsubPeople = null;
  if (ticker) { clearInterval(ticker); ticker = null; }
  if (visHandler && typeof document !== 'undefined') {
    document.removeEventListener('visibilitychange', visHandler);
    visHandler = null;
  }
  void wakeLock?.release?.().catch(() => {});
  wakeLock = null;
  if (typeof indexedDB !== 'undefined') void setMeta(DRAFT_KEY, null).catch(() => {});
  interruptedDraft.value = null;

  const endedAt = Date.now();
  const trajectories = buildTrajectoryRecords();
  const sameScene = liveSessions.value.filter(s => s.sceneTag === sceneTag);
  const durationSec = Math.max(0.5, Number(((endedAt - startedAt) / 1000).toFixed(2)));

  if (sameScene.length >= 2) {
    const prevCounts = sameScene.map(s => s.summary.objectCount);
    const zCount = robustAnomalyZ(trajectories.length, prevCounts);
    if (Math.abs(zCount) >= 2.2) {
      events.push({
        id: evId(),
        atSec: durationSec,
        kind: 'anomaly',
        title: 'Actividad distinta a sesiones previas',
        detail: `${trajectories.length} elementos frente a lo habitual en «${sceneTag}» (z = ${zCount > 0 ? '+' : ''}${num(zCount, 1)}).`,
        severity: 'anomaly',
        metricValue: trajectories.length,
        metricUnit: 'objetos',
        zScore: Number(zCount.toFixed(2)),
      });
    }
  }

  const draft = finalizeSessionRecord({
    id: currentDraftId || undefined,
    startedAt,
    endedAt,
    sceneTag,
    privacyMode,
    zones,
    trajectories,
    events,
    maxChangeScore,
    sensor: lastSensor,
    provisional: [...ledger.observations(), ...external].sort((a, b) => a.startSec - b.startSec),
    people: peopleSeries.toJSON(),
    captureQuality: assessCaptureQuality({
      shakeEvents: cameraMovedCount,
      lightShifts: lightShiftCount,
      referenceReliable,
      lowLightFraction: tickCount ? lowLightTicks / tickCount : 0,
    }),
  });

  observerState.value = {
    ...observerState.value,
    active: false,
    latestHeadline: draft.summary.headline,
  };

  const saved = await saveSession(draft);
  return saved.session;
}

/** Atajo limpio para crear una caja de zona o línea en coordenadas normalizadas. */
export function makeZone(name: string, box: Box, kind: 'zone' | 'line' = 'zone'): ZoneDef {
  return {id: `z:${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`, name: name.trim().slice(0, 32) || (kind === 'line' ? 'Línea' : 'Zona'), kind, box};
}
