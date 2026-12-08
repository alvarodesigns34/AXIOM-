// Estado global de la interfaz (señales). Sin lógica de dominio: eso vive en memory/, perception/ y cloud/.
import {signal} from '@preact/signals';

export type Sheet = null | 'teach' | 'assistant' | 'memory' | 'settings' | 'lab' | 'concept' | 'scene' | 'focus' | 'evolution' | 'investigate';
export const sheet = signal<Sheet>(null);
export const sheetArg = signal<string | null>(null);
export const cameraState = signal<'off' | 'starting' | 'on' | 'error'>('off');
/** Modo del visor, como en la Cámara de iOS: identificar objetos, grabar y analizar, o medir movimiento. */
export type CaptureMode = 'identify' | 'record' | 'measure';
export const captureMode = signal<CaptureMode>('identify');
export const cameraMessage = signal('');
/** Imagen fija (foto elegida o fotograma congelado) en lugar del vídeo. */
export const still = signal<HTMLCanvasElement | null>(null);
export const online = signal(navigator.onLine);
addEventListener('online', () => { online.value = true; });
addEventListener('offline', () => { online.value = false; });

export interface Toast {id: number; text: string; tone: 'info' | 'error' | 'success'}
export const toasts = signal<Toast[]>([]);
let toastId = 0;
export function toast(text: string, tone: Toast['tone'] = 'info', ms = 3800) {
  const id = ++toastId;
  toasts.value = [...toasts.value.slice(-2), {id, text, tone}];
  setTimeout(() => { toasts.value = toasts.value.filter(t => t.id !== id); }, ms);
}

export function open(name: Sheet, arg: string | null = null) { sheetArg.value = arg; sheet.value = name; }
export function close() { sheet.value = null; sheetArg.value = null; }

/** Grupo de captura: vistas tomadas en la misma sesión de cámara (nunca se validan entre sí). */
export const captureGroup = signal('g-' + crypto.randomUUID());
export function newCaptureGroup() { captureGroup.value = 'g-' + crypto.randomUUID(); }
