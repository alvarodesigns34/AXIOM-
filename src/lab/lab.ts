// Estado del laboratorio: calibración por un rectángulo de medidas conocidas, seguimiento de una pista y
// estimación con incertidumbre. Si la cámara o las marcas se mueven, la medición se descarta.
import {signal} from '@preact/signals';
import {planarCalibration, estimateMotion, type Calibration, type MotionResult, type Pt, type Sample} from './motion.ts';
import {tracks, latestFrame, boost} from '../perception/live.ts';
import {journal} from '../memory/db.ts';

export type LabMode = 'setup' | 'marking' | 'armed' | 'recording' | 'done';
export interface LabState {mode: LabMode; marks: Pt[]; width: number; height: number; trackId: number | null; samples: number; message: string; result: MotionResult | null; points: Sample[]}

const initial: LabState = {mode: 'setup', marks: [], width: 0.297, height: 0.21, trackId: null, samples: 0, message: '', result: null, points: []};
export const lab = signal<LabState>(initial);
const prompts = ['Toca la esquina superior izquierda del rectángulo.', 'Toca la esquina superior derecha.', 'Toca la esquina inferior derecha.',
  'Toca la esquina inferior izquierda.', 'Toca el centro del rectángulo (marca de control).'];

let calibration: Calibration | null = null;
let anchors: (Float32Array | null)[] = [];
let points: Sample[] = [];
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

export function begin(width: number, height: number) {
  stopWatching();
  calibration = null; points = [];
  lab.value = {...initial, width, height, mode: 'marking'};
}

export function reset(message = '') {
  stopWatching();
  calibration = null; points = [];
  lab.value = {...initial, width: lab.value.width, height: lab.value.height, message};
}

/** Toque en la imagen (coordenadas normalizadas del fotograma). Devuelve true si el laboratorio lo ha usado. */
export function tap(point: Pt, trackId: number | null): boolean {
  const s = lab.value;
  if (s.mode === 'marking') {
    const marks = [...s.marks, point];
    if (marks.length < 5) { set({marks}); return true; }
    try {
      calibration = planarCalibration(marks.slice(0, 4), s.width, s.height, point);
      const frame = latestFrame;
      if (!frame) throw new Error('Abre la cámara antes de calibrar.');
      anchors = marks.slice(0, 4).map(m => patch(frame, m));
      if (anchors.some(a => !a)) throw new Error('Las esquinas necesitan contraste (usa un folio sobre una mesa oscura) y estar lejos del borde de la imagen.');
      set({marks, mode: 'armed', message: 'Calibrado (error de control ' + (calibration.residual * 100).toFixed(1) + ' cm). Toca el objeto que vas a mover.'});
    } catch (e) {
      set({marks: [], mode: 'marking', message: (e as Error).message});
    }
    return true;
  }
  if (s.mode === 'armed') {
    if (trackId === null) { set({message: 'Toca un objeto detectado (con recuadro). Si no aparece, prueba con otro objeto.'}); return true; }
    points = [];
    set({trackId, mode: 'recording', samples: 0, message: 'Registrando. Mantén el teléfono quieto y mueve el objeto sobre el plano.'});
    boost.value = true;
    watch();
    return true;
  }
  return false;
}

function watch() {
  stopWatching();
  let checks = 0;
  unsubscribe = tracks.subscribe(list => {
    const s = lab.value;
    if (s.mode !== 'recording' || !calibration) return;
    // Cada pocos fotogramas: ¿siguen las marcas donde estaban? (similitud normalizada ≥ 0,8)
    if (++checks % 3 === 0 && latestFrame) {
      const moved = s.marks.slice(0, 4).some((m, i) => {
        const now = patch(latestFrame!, m);
        const ref = anchors[i];
        if (!now || !ref) return true;
        let dot = 0; for (let k = 0; k < 256; k++) dot += now[k]! * ref[k]!;
        return dot < 0.8;
      });
      if (moved) { reset('La cámara o el rectángulo se movieron: medición descartada. Calibra de nuevo.'); return; }
    }
    const t = list.find(x => x.id === s.trackId);
    const last = points.at(-1);
    if (!t) { if (last && performance.now() / 1000 - lastWall > 0.6) void finish(); return; }
    const contact = {x: t.box.x + t.box.w / 2, y: t.box.y + t.box.h}; // punto de apoyo estimado sobre el plano
    if (!calibration.inside(contact)) { if (last) void finish(); return; }
    if (last && t.time <= last.time) return;
    points.push({...calibration.rectify(contact), time: t.time});
    lastWall = performance.now() / 1000;
    set({samples: points.length});
    if (points.length >= 240) void finish();
  });
}
let lastWall = 0;

function stopWatching() { unsubscribe?.(); unsubscribe = null; boost.value = false; }

export async function finish() {
  if (lab.value.mode !== 'recording' || !calibration) return;
  stopWatching();
  const result = estimateMotion(points, calibration);
  set({mode: 'done', result, points: [...points], message: result.valid ? '' : result.reason});
  await journal({kind: 'evaluation', detail: {lab: true, valid: result.valid, samples: points.length, ...(result.valid ? {speed: result.speed, sigma: result.sigma} : {})}});
}
