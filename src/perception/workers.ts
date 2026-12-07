// Clientes de los workers de percepción: peticiones con identificador, tiempo límite y reinicio ante fallos.
import {load} from './models.ts';
import {record} from '../core/diagnostics.ts';
import type {Box} from '../core/types.ts';

type Pending = {resolve: (value: any) => void; reject: (error: Error) => void; timer: ReturnType<typeof setTimeout>};

class WorkerClient {
  private worker: Worker | undefined;
  private pending = new Map<number, Pending>();
  private next = 1;
  private readonly create: () => Worker;
  private readonly name: string;
  constructor(create: () => Worker, name: string) { this.create = create; this.name = name; }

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

// ---------------- extractores semánticos ----------------

type EmbedResult = {vectors: Float32Array[]; means: Float32Array[]; ms: number};

class EmbedderPool {
  private worker: Worker | undefined;
  private ready: Promise<void> | undefined;
  private nextId = 1;
  private waiting = new Map<number, {resolve: (v: EmbedResult) => void; reject: (e: Error) => void}>();
  private readonly modelId: string;
  private readonly eventName: string;
  constructor(modelId: string, eventName: string) { this.modelId = modelId; this.eventName = eventName; }

  prepare(): Promise<void> {
    this.ready ??= (async () => {
      const model = await load(this.modelId);
      const worker = new Worker(new URL('../workers/embedder.worker.ts', import.meta.url), {type: 'module'});
      this.worker = worker;
      worker.onmessage = ({data}) => {
        if (data.type === 'ready') return;
        const entry = this.waiting.get(data.id);
        if (!entry) return;
        this.waiting.delete(data.id);
        if (data.type === 'error') entry.reject(new Error(data.message)); else entry.resolve(data);
      };
      await new Promise<void>((resolve, reject) => {
        const listener = ({data}: MessageEvent) => {
          if (data.type === 'ready') { record(this.eventName, {ms: Math.round(data.ms)}); resolve(); }
          else if (data.type === 'error') reject(new Error(data.message));
          worker.removeEventListener('message', listener);
        };
        worker.addEventListener('message', listener);
        worker.onerror = event => reject(new Error(event.message || 'El extractor no arrancó.'));
        worker.postMessage({type: 'init', base: document.baseURI, model, threads: 1}, [model]);
      });
    })().catch(error => {
      this.ready = undefined;
      this.worker?.terminate();
      this.worker = undefined;
      throw error;
    });
    return this.ready;
  }

  async embed(images: ImageBitmap[], flip = false): Promise<EmbedResult> {
    await this.prepare();
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { this.waiting.delete(id); reject(new Error('El extractor no respondió.')); }, 30000);
      this.waiting.set(id, {resolve: value => { clearTimeout(timer); resolve(value); }, reject: error => { clearTimeout(timer); reject(error); }});
      this.worker!.postMessage({type: 'embed', id, images, flip}, images);
    });
  }

  release() {
    for (const entry of this.waiting.values()) entry.reject(new Error('Liberado.'));
    this.waiting.clear();
    this.worker?.postMessage({type: 'dispose'});
    this.worker?.terminate();
    this.worker = undefined;
    this.ready = undefined;
  }
}

const mainEmbedder = new EmbedderPool('dinov2s', 'extractor-ready');
const priorEmbedder = new EmbedderPool('dinov2sT3', 'prior-extractor-ready');

export const extractorId = 'dinov2s-q8-cls-v1';
export const extractorDimension = 384;

export const prepareExtractor = () => mainEmbedder.prepare();
/** Vectores de una o varias imágenes (ya recortadas). Con flip devuelve [imagen, espejo] por cada una. */
/** `means`: media de los parches por vista (espacio dinov2s-q8-media-v1), solo para el conocimiento previo T1. */
export const embed = (images: ImageBitmap[], flip = false) => mainEmbedder.embed(images, flip);
export const releaseExtractor = () => mainEmbedder.release();

/** Extractor experimental T3 (espacio t3-dinov2s-q8-media-v1), descargado y activo solo bajo «Modelos experimentales». */
export const preparePriorExtractor = () => priorEmbedder.prepare();
export const embedPrior = (images: ImageBitmap[]) => priorEmbedder.embed(images, false);
export const releasePriorExtractor = () => priorEmbedder.release();
