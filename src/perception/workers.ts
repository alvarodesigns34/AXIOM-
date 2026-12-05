// Clientes de los workers de percepción: peticiones con identificador, tiempo límite y reinicio ante fallos.
import {load} from './models.ts';
import {record} from '../core/diagnostics.ts';
import type {Box} from '../core/types.ts';

type Pending = {resolve: (value: any) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout>};

class WorkerClient {
  private worker: Worker | undefined;
  private pending = new Map<number, Pending>();
  private next = 1;
  constructor(private readonly create: () => Worker, private readonly name: string) {}

  private ensure() {
    if (this.worker) return this.worker;
    const worker = this.create();
    worker.onmessage = ({data}) => {
      const entry = this.pending.get(data.id);
      if (!entry) return;
      this.pending.delete(data.id);
      clearTimeout(entry.timer);
      if (data.error) entry.reject(new Error(data.error)); else entry.resolve(data);
    };
    worker.onerror = event => this.fail(new Error(event.message || this.name + ' se detuvo.'));
    this.worker = worker;
    return worker;
  }

  private fail(error: Error) {
    for (const entry of this.pending.values()) { clearTimeout(entry.timer); entry.reject(error); }
    this.pending.clear();
    this.worker?.terminate();
    this.worker = undefined;
    record('worker-error', {worker: this.name, message: error.message});
  }

  call<T>(message: Record<string, unknown>, transfer: Transferable[] = [], timeout = 15000): Promise<T> {
    const worker = this.ensure();
    const id = this.next++;
    return new Promise<T>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        this.fail(new Error(this.name + ' no respondió a tiempo.'));
        reject(new Error(this.name + ' no respondió a tiempo.'));
      }, timeout);
      this.pending.set(id, {resolve, reject, timer});
      worker.postMessage({...message, id}, transfer);
    });
  }

  release() { this.fail(new Error('Liberado.')); }
}

const vision = new WorkerClient(() => new Worker(new URL('workers/vision-worker.js', document.baseURI)), 'El motor de detección');

export interface Detection {label: string; score: number; box: Box}

export async function detect(frame: ImageBitmap) {
  const {result, ms} = await vision.call<{result: Detection[]; ms: number}>({task: 'detect', frame}, [frame]);
  return {detections: result, ms};
}

export async function segment(frame: ImageBitmap, point: {x: number; y: number}) {
  return vision.call<{result: {width: number; height: number; pixels: Uint8Array}; ms: number}>(
    {task: 'segment', frame, options: {point}}, [frame], 30000);
}

export async function embedLegacy(frame: ImageBitmap) {
  return (await vision.call<{result: number[]}>({task: 'embed-legacy', frame}, [frame])).result;
}

export function releaseVision() { vision.release(); }

// ---------------- extractor semántico ----------------

let embedWorker: Worker | undefined;
let ready: Promise<void> | undefined;
let nextId = 1;
const waiting = new Map<number, {resolve: (v: {vectors: Float32Array[]; means: Float32Array[]; ms: number}) => void; reject: (e: Error) => void}>();
export const extractorId = 'dinov2s-q8-cls-v1';
export const extractorDimension = 384;

export function prepareExtractor(): Promise<void> {
  ready ??= (async () => {
    const model = await load('dinov2s');
    embedWorker = new Worker(new URL('../workers/embedder.worker.ts', import.meta.url), {type: 'module'});
    embedWorker.onmessage = ({data}) => {
      if (data.type === 'ready') return;
      const entry = waiting.get(data.id);
      if (!entry) return;
      waiting.delete(data.id);
      if (data.type === 'error') entry.reject(new Error(data.message)); else entry.resolve(data);
    };
    await new Promise<void>((resolve, reject) => {
      const listener = ({data}: MessageEvent) => {
        if (data.type === 'ready') { record('extractor-ready', {ms: Math.round(data.ms)}); resolve(); }
        else if (data.type === 'error') reject(new Error(data.message));
        embedWorker!.removeEventListener('message', listener);
      };
      embedWorker!.addEventListener('message', listener);
      embedWorker!.onerror = event => reject(new Error(event.message || 'El extractor no arrancó.'));
      embedWorker!.postMessage({type: 'init', base: document.baseURI, model, threads: 1}, [model]);
    });
  })().catch(error => {
    ready = undefined;
    embedWorker?.terminate();
    embedWorker = undefined;
    throw error;
  });
  return ready;
}

/** Vectores de una o varias imágenes (ya recortadas). Con flip devuelve [imagen, espejo] por cada una. */
/** `means`: media de los parches por vista (espacio dinov2s-q8-media-v1), solo para el conocimiento previo T1. */
export async function embed(images: ImageBitmap[], flip = false): Promise<{vectors: Float32Array[]; means: Float32Array[]; ms: number}> {
  await prepareExtractor();
  const id = nextId++;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => { waiting.delete(id); reject(new Error('El extractor no respondió.')); }, 30000);
    waiting.set(id, {resolve: value => { clearTimeout(timer); resolve(value); }, reject: error => { clearTimeout(timer); reject(error); }});
    embedWorker!.postMessage({type: 'embed', id, images, flip}, images);
  });
}

export function releaseExtractor() {
  embedWorker?.postMessage({type: 'dispose'});
  embedWorker?.terminate();
  embedWorker = undefined;
  ready = undefined;
}
