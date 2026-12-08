// Grabación de vídeo local durante «Grabar» (modo personal).
// - Graba el mismo flujo de la cámara con MediaRecorder (MP4/H.264 en Safari iOS, WebM en Chromium).
// - El vídeo nunca sale del dispositivo: se guarda en IndexedDB `media` y se enlaza a la sesión para saltar a cada evento.
// - En «Calle agregada» no se graba nunca (ni miniaturas, ni trayectorias individuales, ni vídeo).
// - Se detiene solo al llegar a un tope seguro de tamaño para no agotar la cuota del navegador; la observación sigue.
import {signal} from '@preact/signals';
import {MAX_PERSIST_VIDEO_BYTES} from './video.ts';

/** Tope de bytes por grabación (margen bajo el límite de persistencia de 120 MB). */
export const MAX_RECORDING_BYTES = MAX_PERSIST_VIDEO_BYTES - 6 * 1024 * 1024;
/** Tasa objetivo: ~1,6 Mbit/s ≈ 10 min de vídeo dentro del tope, nítido para revisar eventos. */
export const RECORDING_BITRATE = 1_600_000;

const CANDIDATE_TYPES = [
  'video/mp4;codecs=avc1.42E01E',
  'video/mp4;codecs=avc1',
  'video/mp4',
  'video/webm;codecs=vp9',
  'video/webm;codecs=vp8',
  'video/webm',
];

export interface RecordingState {
  active: boolean;
  bytes: number;
  /** Si la grabación de vídeo se detuvo por tamaño (la observación continúa). */
  capped: boolean;
  mimeType: string;
}

export const recordingState = signal<RecordingState>({active: false, bytes: 0, capped: false, mimeType: ''});

/** Elige el primer formato admitido por el navegador; null si no hay grabación posible. */
export function pickRecordingType(isSupported: (type: string) => boolean = t => {
  const MR = (globalThis as {MediaRecorder?: {isTypeSupported?: (t: string) => boolean}}).MediaRecorder;
  return Boolean(MR?.isTypeSupported?.(t));
}): string | null {
  for (const type of CANDIDATE_TYPES) if (isSupported(type)) return type;
  return null;
}

/** Extensión de archivo coherente con el tipo MIME grabado. */
export function extensionFor(mimeType: string): string {
  return mimeType.startsWith('video/mp4') ? 'mp4' : 'webm';
}

/** ¿Puede grabar vídeo este navegador? */
export function canRecordVideo(): boolean {
  return typeof MediaRecorder !== 'undefined' && pickRecordingType() !== null;
}

let recorder: MediaRecorder | null = null;
let chunks: Blob[] = [];
let startedAtMs = 0;
let stopResolve: ((blob: Blob | null) => void) | null = null;
let discarded = false;

/** Empieza a grabar el flujo dado. Devuelve false si el navegador no permite grabar. */
export function startRecording(stream: MediaStream): boolean {
  if (recorder || typeof MediaRecorder === 'undefined') return false;
  const mimeType = pickRecordingType();
  if (!mimeType) return false;
  try {
    recorder = new MediaRecorder(stream, {mimeType, videoBitsPerSecond: RECORDING_BITRATE});
  } catch {
    try { recorder = new MediaRecorder(stream); } catch { recorder = null; return false; }
  }
  chunks = [];
  discarded = false;
  startedAtMs = Date.now();
  const type = recorder.mimeType || mimeType;
  recordingState.value = {active: true, bytes: 0, capped: false, mimeType: type};
  recorder.ondataavailable = event => {
    if (!event.data?.size) return;
    chunks.push(event.data);
    const bytes = recordingState.value.bytes + event.data.size;
    recordingState.value = {...recordingState.value, bytes};
    if (bytes >= MAX_RECORDING_BYTES && recorder?.state === 'recording') {
      recordingState.value = {...recordingState.value, capped: true};
      recorder.stop();
    }
  };
  recorder.onstop = () => {
    if (discarded) { discarded = false; chunks = []; recorder = null; return; }
    const blob = chunks.length ? new Blob(chunks, {type: recordingState.value.mimeType || type}) : null;
    chunks = [];
    recorder = null;
    recordingState.value = {...recordingState.value, active: false};
    stopResolve?.(blob);
    stopResolve = null;
    pendingBlob = blob;
  };
  recorder.start(1000);
  return true;
}

let pendingBlob: Blob | null = null;

/** Detiene la grabación y devuelve el vídeo (o el ya cerrado por tope de tamaño). */
export function stopRecording(): Promise<{blob: Blob; mimeType: string; startedAtMs: number} | null> {
  const wrap = (blob: Blob | null) => blob ? {blob, mimeType: blob.type || recordingState.value.mimeType, startedAtMs} : null;
  if (!recorder) {
    const blob = pendingBlob;
    pendingBlob = null;
    return Promise.resolve(wrap(blob));
  }
  return new Promise(resolve => {
    stopResolve = blob => { pendingBlob = null; resolve(wrap(blob)); };
    try { recorder!.stop(); } catch { resolve(null); }
  });
}

/** Cancela sin conservar nada (p. ej. si la cámara se cierra por error). */
export function discardRecording(): void {
  if (recorder) {
    stopResolve = null;
    discarded = true;
    try { recorder.stop(); } catch { /* ya detenido */ }
  }
  chunks = [];
  pendingBlob = null;
  recordingState.value = {active: false, bytes: 0, capped: false, mimeType: ''};
}
