/// <reference lib="webworker" />
// Extractor semántico (DINOv2-S cuantizado) con ONNX Runtime Web en un único worker compartido:
// reutiliza una sola instancia de ort-wasm para el extractor personal y el visual ampliado (reduce a la mitad la RAM en iOS Safari).
import * as ort from 'onnxruntime-web/wasm';

type Init = {type: 'init'; id: number; slot: string; base: string; model: ArrayBuffer; threads: number};
type Embed = {type: 'embed'; id: number; slot: string; images: ImageBitmap[]; flip?: boolean};
type Dispose = {type: 'dispose'; id: number; slot?: string};
type Message = Init | Embed | Dispose;

const size = 224;
const mean = [0.485, 0.456, 0.406];
const std = [0.229, 0.224, 0.225];
const sessions = new Map<string, ort.InferenceSession>();
let canvas: OffscreenCanvas | undefined;

/** Redimensiona directamente a 224×224 (como el benchmark) y normaliza con la media/desviación de ImageNet.
 *  Con flip, cada imagen va seguida de su versión especular (el aumento con el que se midió el método). */
function tensor(images: ImageBitmap[], flip: boolean) {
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
      if (prev) { await prev.release().catch(() => {}); sessions.delete(data.slot); }
      const session = await ort.InferenceSession.create(new Uint8Array(data.model), {
        executionProviders: ['wasm'],
        graphOptimizationLevel: 'all',
      });
      sessions.set(data.slot, session);
      self.postMessage({type: 'ready', id: data.id, slot: data.slot, ms: performance.now() - started});
    } else if (data.type === 'embed') {
      const session = sessions.get(data.slot);
      if (!session) throw new Error('El extractor no está preparado.');
      const started = performance.now();
      const input = tensor(data.images, Boolean(data.flip));
      const output = await session.run({pixel_values: input});
      const hidden = output['last_hidden_state']!;
      const [batch, tokens, dims] = hidden.dims as [number, number, number];
      const values = hidden.data as Float32Array;
      const vectors: Float32Array[] = [];
      const means: Float32Array[] = [];
      for (let b = 0; b < batch; b++) {
        const start = b * tokens * dims;
        vectors.push(values.slice(start, start + dims));
        const avg = new Float32Array(dims);
        for (let t = 1; t < tokens; t++) for (let k = 0; k < dims; k++) avg[k]! += values[start + t * dims + k]!;
        for (let k = 0; k < dims; k++) avg[k]! /= tokens - 1;
        means.push(avg);
      }
      input.dispose();
      hidden.dispose?.();
      self.postMessage({type: 'result', id: data.id, vectors, means, ms: performance.now() - started},
        [...vectors, ...means].map(v => v.buffer));
    } else if (data.type === 'dispose') {
      if (data.slot) {
        const s = sessions.get(data.slot);
        sessions.delete(data.slot);
        await s?.release().catch(() => {});
      } else {
        for (const s of sessions.values()) await s.release().catch(() => {});
        sessions.clear();
      }
      self.postMessage({type: 'disposed', id: data.id});
    }
  } catch (error) {
    self.postMessage({type: 'error', id: data.id, message: (error as Error).message || 'Fallo interno del extractor.'});
  }
};
