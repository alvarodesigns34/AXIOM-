/// <reference lib="webworker" />
// Extractor semántico (DINOv2-S cuantizado) con ONNX Runtime Web en un worker: la cámara nunca se bloquea.
import * as ort from 'onnxruntime-web/wasm';

type Init = {type: 'init'; base: string; model: ArrayBuffer; threads: number};
type Embed = {type: 'embed'; id: number; images: ImageBitmap[]; flip?: boolean};
type Message = Init | Embed | {type: 'dispose'};

const size = 224;
const mean = [0.485, 0.456, 0.406];
const std = [0.229, 0.224, 0.225];
let session: ort.InferenceSession | undefined;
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
      // El WASM de ONNX Runtime lo empaqueta Vite junto al worker (nombre con hash de contenido).
      ort.env.wasm.numThreads = data.threads;
      const started = performance.now();
      session = await ort.InferenceSession.create(new Uint8Array(data.model), {executionProviders: ['wasm'], graphOptimizationLevel: 'all'});
      self.postMessage({type: 'ready', ms: performance.now() - started});
    } else if (data.type === 'embed') {
      if (!session) throw new Error('El extractor no está preparado.');
      const started = performance.now();
      const input = tensor(data.images, Boolean(data.flip));
      const output = await session.run({pixel_values: input});
      const hidden = output['last_hidden_state']!;
      const [batch, tokens, dims] = hidden.dims as [number, number, number];
      const values = hidden.data as Float32Array;
      const vectors: Float32Array[] = [];
      const means: Float32Array[] = [];
      // Vector = token CLS (384): la memoria del usuario (espacio dinov2s-q8-cls-v1). En CORe50 rinde igual o mejor
      // que CLS+media y ocupa la mitad. La media de los parches (espacio dinov2s-q8-media-v1) sale de la misma pasada
      // y solo la usa el conocimiento previo T1 (fabrica/evaluacion/t1-f2/README.md).
      for (let b = 0; b < batch; b++) {
        const start = b * tokens * dims;
        vectors.push(values.slice(start, start + dims));
        const mean = new Float32Array(dims);
        for (let t = 1; t < tokens; t++) for (let k = 0; k < dims; k++) mean[k]! += values[start + t * dims + k]!;
        for (let k = 0; k < dims; k++) mean[k]! /= tokens - 1;
        means.push(mean);
      }
      input.dispose();
      hidden.dispose?.();
      self.postMessage({type: 'result', id: data.id, vectors, means, ms: performance.now() - started},
        [...vectors, ...means].map(v => v.buffer));
    } else if (data.type === 'dispose') {
      await session?.release();
      session = undefined;
    }
  } catch (error) {
    self.postMessage({type: 'error', id: (data as Embed).id, message: (error as Error).message});
  }
};
