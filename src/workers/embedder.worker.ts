/// <reference lib="webworker" />
// Extractor semántico (DINOv2-S cuantizado) con ONNX Runtime Web en un worker: la cámara nunca se bloquea.
import * as ort from 'onnxruntime-web/wasm';

type Init = {type: 'init'; base: string; model: ArrayBuffer; threads: number};
type Embed = {type: 'embed'; id: number; images: ImageBitmap[]};
type Message = Init | Embed | {type: 'dispose'};

const size = 224;
const mean = [0.485, 0.456, 0.406];
const std = [0.229, 0.224, 0.225];
let session: ort.InferenceSession | undefined;
let canvas: OffscreenCanvas | undefined;

function tensor(images: ImageBitmap[]) {
  canvas ??= new OffscreenCanvas(size, size);
  const ctx = canvas.getContext('2d', {willReadFrequently: true})!;
  const data = new Float32Array(images.length * 3 * size * size);
  images.forEach((image, n) => {
    ctx.drawImage(image, 0, 0, size, size);
    image.close();
    const pixels = ctx.getImageData(0, 0, size, size).data;
    const base = n * 3 * size * size;
    for (let i = 0; i < size * size; i++) {
      for (let c = 0; c < 3; c++) data[base + c * size * size + i] = (pixels[i * 4 + c]! / 255 - mean[c]!) / std[c]!;
    }
  });
  return new ort.Tensor('float32', data, [images.length, 3, size, size]);
}

self.onmessage = async ({data}: MessageEvent<Message>) => {
  try {
    if (data.type === 'init') {
      ort.env.wasm.wasmPaths = new URL('vendor/ort/', data.base).href;
      ort.env.wasm.numThreads = data.threads;
      const started = performance.now();
      session = await ort.InferenceSession.create(new Uint8Array(data.model), {executionProviders: ['wasm'], graphOptimizationLevel: 'all'});
      self.postMessage({type: 'ready', ms: performance.now() - started});
    } else if (data.type === 'embed') {
      if (!session) throw new Error('El extractor no está preparado.');
      const started = performance.now();
      const input = tensor(data.images);
      const output = await session.run({pixel_values: input});
      const hidden = output['last_hidden_state']!;
      const [batch, tokens, dims] = hidden.dims as [number, number, number];
      const values = hidden.data as Float32Array;
      const vectors: Float32Array[] = [];
      for (let b = 0; b < batch; b++) {
        // Vector = [CLS | media de parches], igual que en el benchmark.
        const out = new Float32Array(dims * 2);
        const offset = b * tokens * dims;
        out.set(values.subarray(offset, offset + dims), 0);
        for (let t = 1; t < tokens; t++) {
          for (let d = 0; d < dims; d++) out[dims + d]! += values[offset + t * dims + d]! / (tokens - 1);
        }
        vectors.push(out);
      }
      input.dispose();
      hidden.dispose?.();
      self.postMessage({type: 'result', id: data.id, vectors, ms: performance.now() - started}, vectors.map(v => v.buffer));
    } else if (data.type === 'dispose') {
      await session?.release();
      session = undefined;
    }
  } catch (error) {
    self.postMessage({type: 'error', id: (data as Embed).id, message: (error as Error).message});
  }
};
