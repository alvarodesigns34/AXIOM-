// Profundidad relativa de la escena y relaciones espaciales entre los objetos detectados.
// Es profundidad RELATIVA (disparidad inversa sin escala): ordena qué está delante, no mide metros.
import {load} from './models.ts';
import {record} from '../core/diagnostics.ts';
import {signal} from '@preact/signals';
import type {Box} from '../core/types.ts';

/** Último análisis de escena hecho por el usuario (Escena). El asistente lo adjunta si es reciente. */
export const sceneInfo = signal<{relations: string[]; text: string; at: number; /** Conceptos enseñados localizados en el encuadre. */ known?: string[]} | null>(null);
export const recentScene = (maxAge = 120_000) => {
  const s = sceneInfo.value;
  return s && Date.now() - s.at < maxAge ? s : null;
};

export interface DepthMap {values: Float32Array; width: number; height: number; ms: number}
let worker: Worker | undefined;
let ready: Promise<void> | undefined;
let next = 1;
const waiting = new Map<number, {resolve: (m: DepthMap) => void; reject: (e: Error) => void}>();

function prepare() {
  ready ??= (async () => {
    const model = await load('depth');
    worker = new Worker(new URL('../workers/depth.worker.ts', import.meta.url), {type: 'module'});
    await new Promise<void>((resolve, reject) => {
      worker!.onmessage = ({data}) => {
        if (data.type === 'ready') { record('depth-ready', {ms: Math.round(data.ms)}); resolve(); return; }
        const entry = waiting.get(data.id);
        if (data.type === 'error' && !entry) { reject(new Error(data.message)); return; }
        if (!entry) return;
        waiting.delete(data.id);
        if (data.type === 'error') entry.reject(new Error(data.message)); else entry.resolve(data);
      };
      worker!.onerror = event => reject(new Error(event.message || 'El modelo de profundidad no arrancó.'));
      worker!.postMessage({type: 'init', model}, [model]);
    });
  })().catch(error => { ready = undefined; worker?.terminate(); worker = undefined; throw error; });
  return ready;
}

export async function estimateDepth(image: ImageBitmap): Promise<DepthMap> {
  await prepare();
  const id = next++;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { waiting.delete(id); reject(new Error('El modelo de profundidad no respondió a tiempo.')); }, 60000);
    waiting.set(id, {resolve: m => { clearTimeout(timer); resolve(m); }, reject: e => { clearTimeout(timer); reject(e); }});
    worker!.postMessage({type: 'run', id, image}, [image]);
  });
}

export function releaseDepth() { worker?.terminate(); worker = undefined; ready = undefined; }

/** Normaliza a [0,1] con percentiles 2–98 (robusto a valores extremos). 1 = más cerca. */
export function normalize(map: DepthMap) {
  const sorted = Float32Array.from(map.values).sort();
  const low = sorted[Math.floor(sorted.length * 0.02)]!, high = sorted[Math.floor(sorted.length * 0.98)]!;
  const span = high - low;
  if (!(span > 1e-6)) return null;
  return Float32Array.from(map.values, v => Math.min(1, Math.max(0, (v - low) / span)));
}

export function paint(canvas: HTMLCanvasElement, map: DepthMap, near: Float32Array) {
  canvas.width = map.width; canvas.height = map.height;
  const ctx = canvas.getContext('2d')!;
  const image = ctx.createImageData(map.width, map.height);
  for (let i = 0; i < near.length; i++) {
    // De lejos (tinta oscura) a cerca (ámbar del acento).
    const v = near[i]!;
    image.data[i * 4] = Math.round(20 + 222 * v);
    image.data[i * 4 + 1] = Math.round(22 + 156 * v);
    image.data[i * 4 + 2] = Math.round(21 + 53 * v);
    image.data[i * 4 + 3] = 255;
  }
  ctx.putImageData(image, 0, 0);
}

/** Cercanía mediana dentro de la parte central de una caja (evita el fondo de los bordes). */
export function closeness(near: Float32Array, width: number, height: number, box: Box) {
  const x0 = Math.floor((box.x + box.w * 0.25) * width), x1 = Math.ceil((box.x + box.w * 0.75) * width);
  const y0 = Math.floor((box.y + box.h * 0.25) * height), y1 = Math.ceil((box.y + box.h * 0.75) * height);
  const values: number[] = [];
  for (let y = Math.max(0, y0); y < Math.min(height, y1); y++) for (let x = Math.max(0, x0); x < Math.min(width, x1); x++) values.push(near[y * width + x]!);
  if (!values.length) return null;
  values.sort((a, b) => a - b);
  return values[Math.floor(values.length / 2)]!;
}

export interface SceneObject {name: string; box: Box; closeness: number | null}

/** Frases de relación espacial verificables con la imagen: delante/detrás (por profundidad) e izquierda/derecha. */
export function describe(objects: SceneObject[]): string[] {
  const out: string[] = [];
  const ranked = objects.filter(o => o.closeness !== null).sort((a, b) => b.closeness! - a.closeness!);
  if (ranked.length >= 2) {
    out.push('Más cerca: ' + ranked[0]!.name + '. Más lejos: ' + ranked.at(-1)!.name + '.');
    for (let i = 0; i < ranked.length - 1 && out.length < 5; i++) {
      const a = ranked[i]!, b = ranked[i + 1]!;
      // Solo se afirma si la diferencia supera el 12 % del rango de la escena.
      if (a.closeness! - b.closeness! > 0.12) out.push(cap(a.name) + ' está delante de ' + b.name + '.');
    }
  }
  const byX = [...objects].sort((a, b) => (a.box.x + a.box.w / 2) - (b.box.x + b.box.w / 2));
  if (byX.length >= 2) {
    const l = byX[0]!, r = byX.at(-1)!;
    if ((r.box.x + r.box.w / 2) - (l.box.x + l.box.w / 2) > 0.2) out.push(cap(l.name) + ' está a la izquierda de ' + r.name + '.');
  }
  return out;
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
