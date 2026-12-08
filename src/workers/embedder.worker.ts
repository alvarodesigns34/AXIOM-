/// <reference lib="webworker" />
// Extractor semántico (DINOv2-S cuantizado) con ONNX Runtime Web en un único worker compartido:
// reutiliza una sola instancia de ort-wasm para el extractor personal y el visual ampliado (reduce a la mitad la RAM en iOS Safari).
import * as ort from 'onnxruntime-web/wasm';

type Preprocess = 'imagenet' | 'siglip2';
type Init = {type: 'init'; id: number; slot: string; base: string; model: ArrayBuffer; threads: number; preprocess?: Preprocess};
type Embed = {type: 'embed'; id: number; slot: string; images: ImageBitmap[]; flip?: boolean};
type Dispose = {type: 'dispose'; id: number; slot?: string};
type Message = Init | Embed | Dispose;

const size = 224;
const PREPROCESS: Record<Preprocess, {mean: [number, number, number]; std: [number, number, number]}> = {
  imagenet: {mean: [0.485, 0.456, 0.406], std: [0.229, 0.224, 0.225]},
  siglip2: {mean: [0.5, 0.5, 0.5], std: [0.5, 0.5, 0.5]},
};
const sessions = new Map<string, {session: ort.InferenceSession; preprocess: Preprocess}>();
let canvas: OffscreenCanvas | undefined;

/** Redimensiona directamente a 224×224 y normaliza según el extractor (ImageNet para DINOv2-S, [-1,1] para SigLIP 2). */
function tensor(images: ImageBitmap[], flip: boolean, mode: Preprocess) {
  const {mean, std} = PREPROCESS[mode];
  canvas ??= new OffscreenCanvas(size, size);
  const ctx = canvas.getContext('2d', {willReadFrequently: true})!;
  ctx.imageSmoothingQuality = 'high';
  const views = flip ? 2 : 1;
  const data = new Float32Array(images.length * views * 3 * size * size);
  images.forEach((image, n) => {
    for (let view = 0; view < views; view++) {
      ctx.setTransform(view ? -1 : 1, 0, 0, 1, view ? size : 0, 0);
      ctx.drawImage(image, 0, 0, size, size);
      const pixels = ctx.getImageData(0, 0, size, size).data;
      const base = (n * views + view) * 3 * size * size;
      for (let i = 0; i < size * size; i++) {
        for (let c = 0; c < 3; c++) data[base + c * size * size + i] = (pixels[i * 4 + c]! / 255 - mean[c]!) / std[c]!;
      }
    }
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    image.close();
  });
  return new ort.Tensor('float32', data, [images.length * views, 3, size, size]);
}

self.onmessage = async ({data}: MessageEvent<Message>) => {
  try {
    if (data.type === 'init') {
      ort.env.wasm.numThreads = data.threads;
      const started = performance.now();
      const prev = sessions.get(data.slot);
      if (prev) { await prev.session.release().catch(() => {}); sessions.delete(data.slot); }
      const session = await ort.InferenceSession.create(new Uint8Array(data.model), {
        executionProviders: ['wasm'],
        graphOptimizationLevel: 'all',
      });
      sessions.set(data.slot, {session, preprocess: data.preprocess ?? 'imagenet'});
      self.postMessage({type: 'ready', id: data.id, slot: data.slot, ms: performance.now() - started});
    } else if (data.type === 'embed') {
      const entry = sessions.get(data.slot);
      if (!entry) throw new Error('El extractor no está preparado.');
      const started = performance.now();
      const input = tensor(data.images, Boolean(data.flip), entry.preprocess);
      const output = await entry.session.run({pixel_values: input});
      const vectors: Float32Array[] = [];
      const means: Float32Array[] = [];
      const pooler = output['pooler_output'];
      const hidden = output['last_hidden_state'];
      if (pooler) {
        const [batch, dims] = pooler.dims as [number, number];
        const values = pooler.data as Float32Array;
        for (let b = 0; b < batch; b++) {
          const vec = values.slice(b * dims, (b + 1) * dims);
          vectors.push(vec);
          means.push(vec.slice());
        }
        pooler.dispose?.();
      } else if (hidden) {
        const [batch, tokens, dims] = hidden.dims as [number, number, number];
        const values = hidden.data as Float32Array;
        for (let b = 0; b < batch; b++) {
          const start = b * tokens * dims;
          vectors.push(values.slice(start, start + dims));
          const avg = new Float32Array(dims);
          for (let t = 1; t < tokens; t++) for (let k = 0; k < dims; k++) avg[k]! += values[start + t * dims + k]!;
          for (let k = 0; k < dims; k++) avg[k]! /= tokens - 1;
          means.push(avg);
        }
        hidden.dispose?.();
      } else {
        throw new Error('Salida de extractor no reconocida.');
      }
      input.dispose();
      self.postMessage({type: 'result', id: data.id, vectors, means, ms: performance.now() - started},
        [...vectors, ...means].map(v => v.buffer));
    } else if (data.type === 'dispose') {
      if (data.slot) {
        const entry = sessions.get(data.slot);
        sessions.delete(data.slot);
        await entry?.session.release().catch(() => {});
      } else {
        for (const entry of sessions.values()) await entry.session.release().catch(() => {});
        sessions.clear();
      }
      self.postMessage({type: 'disposed', id: data.id});
    }
  } catch (error) {
    self.postMessage({type: 'error', id: data.id, message: (error as Error).message || 'Fallo interno del extractor.'});
  }
};
