// Estado del laboratorio: calibración por rectángulo conocido (rampa/plano) o medición directa de péndulo,
// estimación multimétodo con incertidumbre y guardado automático como sesión investigable.
import {signal} from '@preact/signals';
import {planarCalibration, estimateMotion, contactPoint, reacquireTrack, type Calibration, type MotionResult, type Pt, type Sample} from './motion.ts';
import {tracks, latestFrame, boost} from '../perception/live.ts';
import {journal} from '../memory/db.ts';
import {calibrarConToques, medir, type Medida} from './medida.ts';
import type {Calibracion} from '../../fabrica/motor/geometria.ts';
import {analyzePendulum, analyzeRamp} from './physics.ts';
import type {PendulumAnalysis, RampAnalysis, SessionEvent, SessionRecord, TrajectoryPoint} from '../intelligence/types.ts';
import {saveSession} from '../intelligence/store.ts';
import {readDeviceTilt} from '../intelligence/observer.ts';

export type LabMode = 'setup' | 'marking' | 'armed' | 'recording' | 'done';
export type LabExperiment = 'ramp' | 'pendulum';

export interface LabState {
  experiment: LabExperiment;
  sceneTag: string;
  mode: LabMode;
  marks: Pt[];
  width: number;
  height: number;
  trackId: number | null;
  samples: number;
  elapsedSec: number;
  livePath: number;
  message: string;
  result: MotionResult | null;
  points: Sample[];
  medida: Medida | null;
  ramp: RampAnalysis | null;
  pendulum: PendulumAnalysis | null;
  savedSessionId: string | null;
}

const initial: LabState = {
  experiment: 'ramp',
  sceneTag: 'rampa',
  mode: 'setup',
  marks: [],
  width: 0.297,
  height: 0.21,
  trackId: null,
  samples: 0,
  elapsedSec: 0,
  livePath: 0,
  message: '',
  result: null,
  points: [],
  medida: null,
  ramp: null,
  pendulum: null,
  savedSessionId: null,
};
export const lab = signal<LabState>(initial);

// Cada esquina se marca dos veces (dos pasadas) para medir la precisión real del toque (P-I1).
const corners = ['superior izquierda', 'superior derecha', 'inferior derecha', 'inferior izquierda'];
const prompts = [
  ...corners.map((c, i) => (i ? 'Toca la esquina ' : 'Primera pasada: toca la esquina ') + c + (i ? '.' : ' del rectángulo.')),
  ...corners.map((c, i) => (i ? 'Toca otra vez la esquina ' : 'Segunda pasada: toca otra vez la esquina ') + c + '.'),
  'Toca el centro del rectángulo (marca de control).'];
export const TAPS = prompts.length;

let calibration: Calibration | null = null;
let motor: Calibracion | null = null;
let frameSize = {w: 1, h: 1};
let pixels: {t: number; x: number; y: number}[] = [];
let rawNorm: TrajectoryPoint[] = [];
let anchors: (Float32Array | null)[] = [];
let points: Sample[] = [];
let lastContact: Pt | null = null;
let lastTrackLabel: string | null = null;
let unsubscribe: (() => void) | null = null;
let startedAtWall = 0;
let sensorReading: {tiltDeg?: number; pitchDeg?: number; rollDeg?: number} | undefined;
let lastWall = 0;

const set = (patch: Partial<LabState>) => { lab.value = {...lab.value, ...patch}; };
export const prompt = () => lab.value.mode === 'marking' ? prompts[lab.value.marks.length] ?? '' : lab.value.message;

export function setExperiment(experiment: LabExperiment) {
  stopWatching();
  calibration = null; motor = null; points = []; pixels = []; rawNorm = []; lastContact = null; lastTrackLabel = null;
  lab.value = {
    ...initial,
    experiment,
    sceneTag: experiment === 'pendulum' ? 'pendulo' : 'rampa',
    width: lab.value.width,
    height: lab.value.height,
  };
}

export function setSceneTag(sceneTag: string) {
  set({sceneTag: sceneTag.slice(0, 48)});
}

/** Parche normalizado de luminancia alrededor de una marca: detecta si la cámara o el rectángulo se han movido. */
function patch(frame: HTMLCanvasElement, p: Pt) {
  const x = p.x * frame.width, y = p.y * frame.height;
  if (x < 10 || y < 10 || x > frame.width - 10 || y > frame.height - 10) return null;
  const data = frame.getContext('2d', {willReadFrequently: true})!.getImageData(Math.round(x - 8), Math.round(y - 8), 16, 16).data;
  const luma = new Float32Array(256);
  for (let i = 0; i < 256; i++) luma[i] = (data[i * 4]! + data[i * 4 + 1]! + data[i * 4 + 2]!) / 3;
  const m = luma.reduce((a, b) => a + b, 0) / 256;
  let norm = 0;
  for (let i = 0; i < 256; i++) { luma[i]! -= m; norm += luma[i]! ** 2; }
  norm = Math.sqrt(norm);
  if (norm < 120) return null; // marca sin contraste: no se puede vigilar
  for (let i = 0; i < 256; i++) luma[i]! /= norm;
  return luma;
}

/** Comprueba que las 4 esquinas calibradas siguen quietas en el fotograma actual (similitud normalizada >= 0,8). */
function anchorsStillValid(marks: Pt[]): boolean {
  if (!latestFrame || anchors.length < 4) return false;
  return !marks.slice(0, 4).some((m, i) => {
    const now = patch(latestFrame!, m);
    const ref = anchors[i];
    if (!now || !ref) return true;
    let dot = 0; for (let k = 0; k < 256; k++) dot += now[k]! * ref[k]!;
    return dot < 0.8;
  });
}

export function begin(width: number, height: number) {
  stopWatching();
  if (!Number.isFinite(width) || !Number.isFinite(height) || width < 0.05 || height < 0.05 || width > 30 || height > 30) {
    set({message: 'Introduce medidas válidas entre 5 cm y 30 m.'});
    return;
  }
  calibration = null; motor = null; points = []; pixels = []; rawNorm = []; lastContact = null; lastTrackLabel = null;
  lab.value = {...initial, experiment: 'ramp', sceneTag: lab.value.sceneTag || 'rampa', width, height, mode: 'marking'};
}

/** Arranca el modo péndulo directamente sin requerir calibración de rectángulo (el período se mide en segundos reales). */
export function beginPendulum() {
  stopWatching();
  calibration = null; motor = null; points = []; pixels = []; rawNorm = []; lastContact = null; lastTrackLabel = null;
  lab.value = {
    ...initial,
    experiment: 'pendulum',
    sceneTag: lab.value.sceneTag || 'pendulo',
    width: lab.value.width,
    height: lab.value.height,
    mode: 'armed',
    message: 'Deja el teléfono fijo y toca la masa oscilante del péndulo.',
  };
}

/** Deshace el último toque durante la calibración sin perder las marcas anteriores. */
export function undoMark() {
  const s = lab.value;
  if (s.mode !== 'marking' || s.marks.length === 0) return;
  set({marks: s.marks.slice(0, -1), message: ''});
}

/** Reutiliza la calibración actual para medir otro movimiento solo si la cámara y el rectángulo no se han movido. */
export function rearm() {
  stopWatching();
  const s = lab.value;
  if (s.experiment === 'pendulum') {
    beginPendulum();
    return;
  }
  if (!calibration || !motor || !anchorsStillValid(s.marks)) {
    reset('La cámara o el rectángulo se movieron: calibra de nuevo antes de repetir.');
    return;
  }
  points = []; pixels = []; rawNorm = []; lastContact = null; lastTrackLabel = null;
  set({mode: 'armed', trackId: null, samples: 0, elapsedSec: 0, livePath: 0, result: null, medida: null, ramp: null, pendulum: null, savedSessionId: null, points: [],
    message: 'Misma calibración verificada. Toca el objeto que vas a mover.'});
}

export function reset(message = '') {
  stopWatching();
  calibration = null; motor = null; points = []; pixels = []; rawNorm = []; lastContact = null; lastTrackLabel = null;
  lab.value = {...initial, experiment: lab.value.experiment, sceneTag: lab.value.sceneTag, width: lab.value.width, height: lab.value.height, message};
}

/** Toque en la imagen (coordenadas normalizadas del fotograma). Devuelve true si el laboratorio lo ha usado. */
export function tap(point: Pt, trackId: number | null): boolean {
  const s = lab.value;
  if (s.mode === 'marking') {
    const marks = [...s.marks, point];
    if (marks.length < TAPS) { set({marks, message: ''}); return true; }
    try {
      const frame = latestFrame;
      if (!frame) throw new Error('Abre la cámara antes de calibrar.');
      const mean = [0, 1, 2, 3].map(i => ({x: (marks[i]!.x + marks[i + 4]!.x) / 2, y: (marks[i]!.y + marks[i + 4]!.y) / 2}));
      calibration = planarCalibration(mean, s.width, s.height, point);
      frameSize = {w: frame.width, h: frame.height};
      const taps = [0, 1, 2, 3].map(i => [marks[i]!, marks[i + 4]!].map(m => ({x: m.x * frameSize.w, y: m.y * frameSize.h})));
      const motorCal = calibrarConToques(taps, s.width, s.height);
      if (!motorCal.ok) throw new Error(motorCal.motivo);
      motor = motorCal.cal;
      anchors = mean.map(m => patch(frame, m));
      if (anchors.some(a => !a)) throw new Error('Las esquinas necesitan contraste (usa un folio sobre una mesa oscura) y estar lejos del borde de la imagen.');
      set({marks: [...mean, point], mode: 'armed', message: 'Calibrado (control ' + (calibration.residual * 100).toFixed(1) + ' cm · toque ±' + motorCal.sigmaToque.toFixed(1) + ' px). Toca el objeto que vas a mover.'});
    } catch (e) {
      set({marks: [], mode: 'marking', message: (e as Error).message});
    }
    return true;
  }
  if (s.mode === 'armed') {
    if (trackId === null) { set({message: 'Toca un objeto detectado (con recuadro). Si no aparece, prueba con otro objeto.'}); return true; }
    points = []; pixels = []; rawNorm = [];
    const chosen = tracks.value.find(t => t.id === trackId);
    lastContact = chosen ? contactPoint(chosen.box) : null;
    lastTrackLabel = chosen?.name || chosen?.label || 'objeto';
    lastWall = performance.now() / 1000;
    startedAtWall = Date.now();
    sensorReading = undefined;
    void readDeviceTilt().then(r => { if (r) sensorReading = r; });
    set({
      trackId, mode: 'recording', samples: 0, elapsedSec: 0, livePath: 0, savedSessionId: null,
      message: s.experiment === 'pendulum'
        ? 'Registrando oscilaciones. Deja al menos 3 vaivenes completos y pulsa Terminar.'
        : 'Registrando. Mantén el teléfono quieto y mueve el objeto sobre el plano.',
    });
    boost.value = true;
    watch();
    return true;
  }
  return false;
}

function watch() {
  stopWatching();
  let checks = 0;
  let accumPath = 0;
  unsubscribe = tracks.subscribe(list => {
    const s = lab.value;
    if (s.mode !== 'recording') return;
    if (s.experiment === 'ramp') {
      if (!calibration) return;
      // Cada pocos fotogramas: ¿siguen las marcas donde estaban? (similitud normalizada ≥ 0,8)
      if (++checks % 3 === 0 && latestFrame && !anchorsStillValid(s.marks)) {
        reset('La cámara o el rectángulo se movieron: medición descartada. Calibra de nuevo.');
        return;
      }
      const t = reacquireTrack(list, s.trackId, lastContact, lastTrackLabel, calibration.inside);
      const last = points.at(-1);
      if (!t) { if (last && performance.now() / 1000 - lastWall > 0.6) void finish(); return; }
      const contact = contactPoint(t.box);
      if (!calibration.inside(contact)) { if (last) void finish(); return; }
      if (last && t.time <= last.time) return;
      const rectified = calibration.rectify(contact);
      if (last) accumPath += Math.hypot(rectified.x - last.x, rectified.y - last.y);
      points.push({...rectified, time: t.time});
      const tRel = Number((t.time - (points[0]?.time ?? t.time)).toFixed(3));
      rawNorm.push({t: tRel, x: contact.x, y: contact.y, mx: rectified.x, my: rectified.y});
      pixels.push({t: t.time, x: contact.x * frameSize.w, y: contact.y * frameSize.h});
      lastContact = contact;
      lastTrackLabel = t.name || t.label || lastTrackLabel;
      lastWall = performance.now() / 1000;
      const elapsedSec = points.length > 1 ? points.at(-1)!.time - points[0]!.time : 0;
      set({trackId: t.id, samples: points.length, elapsedSec, livePath: accumPath});
      if (points.length >= 240) void finish();
      return;
    }

    // Modo péndulo: sigue el centro de la masa oscilante sin exigir homografía plana
    const insideAll = () => true;
    const t = reacquireTrack(list, s.trackId, lastContact, lastTrackLabel, insideAll);
    const lastN = rawNorm.at(-1);
    if (!t) { if (lastN && performance.now() / 1000 - lastWall > 1.2) void finish(); return; }
    const center = {x: t.box.x + t.box.w / 2, y: t.box.y + t.box.h / 2};
    const t0 = points[0]?.time ?? t.time;
    const tRel = Number((t.time - t0).toFixed(3));
    if (lastN && tRel <= lastN.t) return;
    if (lastContact) accumPath += Math.hypot(center.x - lastContact.x, center.y - lastContact.y);
    points.push({x: center.x, y: center.y, time: t.time});
    rawNorm.push({t: tRel, x: center.x, y: center.y});
    lastContact = center;
    lastTrackLabel = t.name || t.label || lastTrackLabel;
    lastWall = performance.now() / 1000;
    set({trackId: t.id, samples: rawNorm.length, elapsedSec: tRel, livePath: accumPath});
    if (rawNorm.length >= 300) void finish();
  });
}

function stopWatching() { unsubscribe?.(); unsubscribe = null; boost.value = false; }

export async function finish() {
  const s = lab.value;
  if (s.mode !== 'recording') return;
  stopWatching();

  const endedAt = Date.now();
  const tag = s.sceneTag.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '-') || (s.experiment === 'pendulum' ? 'pendulo' : 'rampa');
  const stamp = new Date(startedAtWall || endedAt).toLocaleTimeString('es', {hour: '2-digit', minute: '2-digit'});

  if (s.experiment === 'pendulum') {
    const pend = analyzePendulum(rawNorm);
    let savedSessionId: string | null = null;
    if (pend.valid) {
      const evs: SessionEvent[] = [{
        id: `ev:${endedAt.toString(36)}-p`,
        atSec: pend.durationSec,
        kind: 'measurement',
        title: `Período ${pend.periodZeroCross.toFixed(2)} s (${pend.cycles} ciclos)`,
        detail: `Cruces ${pend.periodZeroCross.toFixed(3)} s` +
          (pend.periodPeaks ? ` · picos ${pend.periodPeaks.toFixed(3)} s (${pend.methodAgreement})` : '') +
          (pend.equivalentLengthM ? ` · L ≈ ${(pend.equivalentLengthM * 100).toFixed(0)} cm` : ''),
        severity: 'notable',
        metricValue: pend.periodZeroCross,
        metricUnit: 's',
      }];
      const rec: SessionRecord = {
        id: `ses:${endedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
        title: `Péndulo · ${tag} (${stamp})`,
        sceneTag: tag,
        mode: 'pendulum',
        startedAt: startedAtWall || endedAt,
        endedAt,
        durationSec: pend.durationSec,
        calibrated: false,
        sensor: sensorReading,
        zones: [],
        trajectories: [{
          id: 'tr:pendulum',
          trackId: s.trackId ?? 1,
          label: lastTrackLabel || 'péndulo',
          conceptId: null,
          startSec: 0,
          endSec: pend.durationSec,
          dwellSec: pend.durationSec,
          points: [...rawNorm],
          pendulum: pend,
        }],
        events: evs,
        summary: {
          objectCount: 1,
          eventCount: evs.length,
          anomalyCount: 0,
          changeScore: 0.2,
          headline: `T = ${pend.periodZeroCross.toFixed(2)} s · ${pend.cycles} ciclos` + (pend.equivalentLengthM ? ` · L ≈ ${(pend.equivalentLengthM * 100).toFixed(0)} cm` : ''),
        },
        updatedAt: endedAt,
      };
      const saved = await saveSession(rec).catch(() => null);
      savedSessionId = saved?.session.id ?? null;
    }
    set({mode: 'done', pendulum: pend, ramp: null, result: null, medida: null, points: [...points], savedSessionId, message: pend.valid ? '' : (pend.reason ?? 'Sin medida fiable.')});
    await journal({kind: 'evaluation', detail: {lab: true, experiment: 'pendulum', valid: pend.valid, samples: rawNorm.length, period: pend.periodZeroCross}});
    return;
  }

  if (!calibration) return;
  const result = estimateMotion(points, calibration);
  const medida = result.valid ? medir(motor, pixels) : null;
  const ramp = rawNorm.length >= 6 ? analyzeRamp(rawNorm) : null;
  let savedSessionId: string | null = null;

  if (result.valid && rawNorm.length >= 4) {
    const evs: SessionEvent[] = [{
      id: `ev:${endedAt.toString(36)}-r`,
      atSec: Number(result.duration.toFixed(2)),
      kind: 'measurement',
      title: medida?.tipo === 'cifra' ? `Velocidad ${medida.valor.toFixed(2)} m/s` : `Trayectoria de ${result.path.toFixed(2)} m`,
      detail: ramp?.valid
        ? `OLS ${ramp.speedOls.toFixed(2)} m/s · Theil-Sen ${ramp.speedRobust.toFixed(2)} m/s (${ramp.methodAgreement}) · a = ${ramp.accel.toFixed(2)} m/s²`
        : `${result.samples} muestras en ${result.duration.toFixed(1)} s.`,
      severity: ramp?.driftedBeforeEnd ? 'notable' : 'info',
      metricValue: medida?.tipo === 'cifra' ? medida.valor : result.speed,
      metricUnit: 'm/s',
    }];
    if (ramp?.valid && ramp.driftedBeforeEnd) {
      evs.push({
        id: `ev:${endedAt.toString(36)}-d`,
        atSec: Number((result.duration * 0.78).toFixed(2)),
        kind: 'anomaly',
        title: `Desviación lateral hacia la ${ramp.lateralDirection}`,
        detail: `Desvío final de ${(ramp.lateralEndMax * 100).toFixed(1)} cm frente a ${(ramp.lateralEarlyMax * 100).toFixed(1)} cm al inicio.`,
        severity: 'notable',
        metricValue: ramp.lateralEndMax,
        metricUnit: ramp.unit,
      });
    }
    const rec: SessionRecord = {
      id: `ses:${endedAt.toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
      title: `Rampa · ${tag} (${stamp})`,
      sceneTag: tag,
      mode: 'ramp',
      startedAt: startedAtWall || endedAt,
      endedAt,
      durationSec: Number(result.duration.toFixed(2)),
      calibrated: true,
      calibration: {width: s.width, height: s.height, residual: calibration.residual},
      sensor: sensorReading,
      zones: [],
      trajectories: [{
        id: 'tr:ramp',
        trackId: s.trackId ?? 1,
        label: lastTrackLabel || 'objeto',
        conceptId: null,
        startSec: 0,
        endSec: Number(result.duration.toFixed(2)),
        dwellSec: Number(result.duration.toFixed(2)),
        points: [...rawNorm],
        ramp: ramp?.valid ? ramp : undefined,
      }],
      events: evs,
      summary: {
        objectCount: 1,
        eventCount: evs.length,
        anomalyCount: evs.filter(e => e.severity === 'anomaly').length,
        changeScore: 0.25,
        headline: `${(medida?.tipo === 'cifra' ? medida.valor : result.speed).toFixed(2)} m/s · ${result.path.toFixed(2)} m` +
          (ramp?.driftedBeforeEnd ? ` · desvío ${ramp.lateralDirection}` : ''),
      },
      updatedAt: endedAt,
    };
    const saved = await saveSession(rec).catch(() => null);
    savedSessionId = saved?.session.id ?? null;
  }

  set({mode: 'done', result, medida, ramp, pendulum: null, points: [...points], savedSessionId, message: result.valid ? '' : result.reason});
  await journal({kind: 'evaluation', detail: {lab: true, valid: result.valid, samples: points.length, medida: medida?.tipo ?? null,
    ...(medida?.tipo === 'cifra' ? {speed: medida.valor, ic95: medida.ic95} : {})}});
}
