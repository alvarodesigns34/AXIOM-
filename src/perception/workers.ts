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
/** Persona genérica y anónima: solo una caja efímera, sin etiqueta, identificador ni rasgos. */
export interface PersonBox {score: number; box: Box}

export async function detect(frame: ImageBitmap, timeout = 15000) {
  const {result, ms} = await vision.call<{result: {objects: Detection[]; people: PersonBox[]} | Detection[]; ms: number}>({task: 'detect', frame}, [frame], timeout);
  // Compatibilidad con un worker antiguo en caché (devolvía solo la lista de objetos).
  if (Array.isArray(result)) return {detections: result, people: [] as PersonBox[], ms};
  return {detections: result.objects, people: result.people ?? [], ms};
}

/** Personas para anonimizar (fotograma completo + mosaicos, umbral bajo): solo cajas, sin etiqueta. */
export async function detectPeopleDense(frame: ImageBitmap, timeout = 20000) {
  return (await vision.call<{result: PersonBox[]}>({task: 'people-dense', frame, options: {}}, [frame], timeout)).result;
}

export async function segment(frame: ImageBitmap, point: {x: number; y: number}) {
  return vision.call<{result: {width: number; height: number; pixels: Uint8Array}; ms: number}>(
    {task: 'segment', frame, options: {point}}, [frame], 30000);
}

export async function embedLegacy(frame: ImageBitmap) {
  return (await vision.call<{result: number[]}>({task: 'embed-legacy', frame}, [frame])).result;
}

export function releaseVision() { vision.release(); }

// ---------------- extractores semánticos (worker ONNX compartido) ----------------

type EmbedResult = {vectors: Float32Array[]; means: Float32Array[]; ms: number};

/** Un único worker ONNX Runtime Web aloja las sesiones 'main' y 'prior' para evitar duplicar ~150 MB de WASM en Safari iOS. */
class SharedEmbedderHost {
  private worker: Worker | undefined;
  private nextId = 1;
  private pending = new Map<number, {resolve: (v: any) => void; reject: (e: Error) => void; timer: ReturnType<typeof setTimeout>}>();
  private ready = new Map<string, Promise<void>>();

  private ensure(): Worker {
    if (this.worker) return this.worker;
    const worker = new Worker(new URL('../workers/embedder.worker.ts', import.meta.url), {type: 'module'});
    worker.onmessage = ({data}) => {
      const entry = this.pending.get(data.id);
      if (!entry) return;
      this.pending.delete(data.id);
      clearTimeout(entry.timer);
      if (data.type === 'error') entry.reject(new Error(data.message || 'Fallo del extractor.'));
      else entry.resolve(data);
    };
    worker.onerror = event => this.crash(new Error(event.message || 'El extractor se detuvo (posible falta de memoria en el navegador).'));
    this.worker = worker;
    return worker;
  }

  private crash(error: Error) {
    for (const entry of this.pending.values()) { clearTimeout(entry.timer); entry.reject(error); }
    this.pending.clear();
    this.ready.clear();
    this.worker?.terminate();
    this.worker = undefined;
    record('worker-error', {worker: 'embedder', message: error.message});
  }

  private call<T>(message: Record<string, unknown>, transfer: Transferable[] = [], timeout = 45000): Promise<T> {
    const worker = this.ensure();
    const id = this.nextId++;
    return new Promise<T>((resolve, reject) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        reject(new Error('El extractor tardó demasiado en responder.'));
      }, timeout);
      this.pending.set(id, {resolve, reject, timer});
      worker.postMessage({...message, id}, transfer);
    });
  }

  private slotModels = new Map<string, string>();

  prepare(slot: 'main' | 'prior', modelId: string, eventName: string, preprocess: 'imagenet' | 'siglip2' = 'imagenet'): Promise<void> {
    let task = this.ready.get(slot);
    if (task && this.slotModels.get(slot) === modelId) return task;
    if (task && this.slotModels.get(slot) !== modelId) this.ready.delete(slot);
    this.slotModels.set(slot, modelId);
    task = (async () => {
      const model = await load(modelId);
      const res = await this.call<{ms: number}>({type: 'init', slot, base: document.baseURI, model, threads: 1, preprocess}, [model], 60000);
      record(eventName, {ms: Math.round(res.ms), model: modelId});
    })().catch(error => {
      this.ready.delete(slot);
      this.slotModels.delete(slot);
      throw error;
    });
    this.ready.set(slot, task);
    return task;
  }

  async embed(slot: 'main' | 'prior', modelId: string, eventName: string, images: ImageBitmap[], flip = false, preprocess: 'imagenet' | 'siglip2' = 'imagenet'): Promise<EmbedResult> {
    await this.prepare(slot, modelId, eventName, preprocess);
    return this.call<EmbedResult>({type: 'embed', slot, images, flip}, images, 45000);
  }

  release(slot?: 'main' | 'prior') {
    if (!slot) {
      this.crash(new Error('Liberado.'));
      return;
    }
    this.ready.delete(slot);
    this.slotModels.delete(slot);
    if (this.worker) void this.call({type: 'dispose', slot}, [], 5000).catch(() => {});
  }
}

const host = new SharedEmbedderHost();
let priorEngine: 'fast' | 'precision' = 'fast';

export const extractorId = 'dinov2s-q8-cls-v1';
export const extractorDimension = 384;

export const prepareExtractor = () => host.prepare('main', 'dinov2s', 'extractor-ready', 'imagenet');
/** Vectores de una o varias imágenes (ya recortadas). Con flip devuelve [imagen, espejo] por cada una. */
/** `means`: media de los parches por vista (espacio dinov2s-q8-media-v1). */
export const embed = (images: ImageBitmap[], flip = false) => host.embed('main', 'dinov2s', 'extractor-ready', images, flip, 'imagenet');
export const releaseExtractor = () => host.release('main');

/** Extractor visual ampliado: 'fast' (DINOv2-S T3, 23 MB) o 'precision' (SigLIP 2 B/16 Q4, 63 MB) en el mismo worker compartido. */
export function setPriorEngineMode(mode: 'fast' | 'precision') { priorEngine = mode; }
export const preparePriorExtractor = (mode: 'fast' | 'precision' = priorEngine) => {
  priorEngine = mode;
  return mode === 'precision'
    ? host.prepare('prior', 'siglip2', 'prior-extractor-ready', 'siglip2')
    : host.prepare('prior', 'dinov2sT3', 'prior-extractor-ready', 'imagenet');
};
export const embedPrior = (images: ImageBitmap[]) => (
  priorEngine === 'precision'
    ? host.embed('prior', 'siglip2', 'prior-extractor-ready', images, false, 'siglip2')
    : host.embed('prior', 'dinov2sT3', 'prior-extractor-ready', images, false, 'imagenet')
);
export const releasePriorExtractor = () => host.release('prior');
