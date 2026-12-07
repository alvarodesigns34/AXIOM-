// Estado del laboratorio: calibración por un rectángulo de medidas conocidas, seguimiento de una pista y
// estimación con incertidumbre. Si la cámara o las marcas se mueven, la medición se descarta.
import {signal} from '@preact/signals';
import {planarCalibration, estimateMotion, contactPoint, reacquireTrack, type Calibration, type MotionResult, type Pt, type Sample} from './motion.ts';
import {tracks, latestFrame, boost} from '../perception/live.ts';
import {journal} from '../memory/db.ts';
import {calibrarConToques, medir, type Medida} from './medida.ts';
import type {Calibracion} from '../../fabrica/motor/geometria.ts';

export type LabMode = 'setup' | 'marking' | 'armed' | 'recording' | 'done';
export interface LabState {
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
}

const initial: LabState = {mode: 'setup', marks: [], width: 0.297, height: 0.21, trackId: null, samples: 0, elapsedSec: 0, livePath: 0, message: '', result: null, points: [], medida: null};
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
let anchors: (Float32Array | null)[] = [];
let points: Sample[] = [];
let lastContact: Pt | null = null;
let lastTrackLabel: string | null = null;
let unsubscribe: (() => void) | null = null;

const set = (patch: Partial<LabState>) => { lab.value = {...lab.value, ...patch}; };
export const prompt = () => lab.value.mode === 'marking' ? prompts[lab.value.marks.length] ?? '' : lab.value.message;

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
  calibration = null; motor = null; points = []; pixels = []; lastContact = null; lastTrackLabel = null;
  lab.value = {...initial, width, height, mode: 'marking'};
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
  if (!calibration || !motor || !anchorsStillValid(s.marks)) {
    reset('La cámara o el rectángulo se movieron: calibra de nuevo antes de repetir.');
    return;
  }
  points = []; pixels = []; lastContact = null; lastTrackLabel = null;
  set({mode: 'armed', trackId: null, samples: 0, elapsedSec: 0, livePath: 0, result: null, medida: null, points: [],
    message: 'Misma calibración verificada. Toca el objeto que vas a mover.'});
}

export function reset(message = '') {
  stopWatching();
  calibration = null; motor = null; points = []; pixels = []; lastContact = null; lastTrackLabel = null;
  lab.value = {...initial, width: lab.value.width, height: lab.value.height, message};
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
    points = []; pixels = [];
    const chosen = tracks.value.find(t => t.id === trackId);
    lastContact = chosen ? contactPoint(chosen.box) : null;
    lastTrackLabel = chosen?.label ?? null;
    lastWall = performance.now() / 1000;
    set({trackId, mode: 'recording', samples: 0, elapsedSec: 0, livePath: 0, message: 'Registrando. Mantén el teléfono quieto y mueve el objeto sobre el plano.'});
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
    if (s.mode !== 'recording' || !calibration) return;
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
    pixels.push({t: t.time, x: contact.x * frameSize.w, y: contact.y * frameSize.h});
    lastContact = contact;
    lastTrackLabel = t.label;
    lastWall = performance.now() / 1000;
    const elapsedSec = points.length > 1 ? points.at(-1)!.time - points[0]!.time : 0;
    set({trackId: t.id, samples: points.length, elapsedSec, livePath: accumPath});
    if (points.length >= 240) void finish();
  });
}
let lastWall = 0;

function stopWatching() { unsubscribe?.(); unsubscribe = null; boost.value = false; }

export async function finish() {
  if (lab.value.mode !== 'recording' || !calibration) return;
  stopWatching();
  const result = estimateMotion(points, calibration);
  const medida = result.valid ? medir(motor, pixels) : null;
  set({mode: 'done', result, medida, points: [...points], message: result.valid ? '' : result.reason});
  await journal({kind: 'evaluation', detail: {lab: true, valid: result.valid, samples: points.length, medida: medida?.tipo ?? null,
    ...(medida?.tipo === 'cifra' ? {speed: medida.valor, ic95: medida.ic95} : {})}});
}
