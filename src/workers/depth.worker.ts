/// <reference lib="webworker" />
// Profundidad relativa (Depth Anything V2 Small) con ONNX Runtime Web en un worker. Bajo demanda: no corre en vivo.
import * as ort from 'onnxruntime-web/wasm';

type Message = {type: 'init'; model: ArrayBuffer} | {type: 'run'; id: number; image: ImageBitmap} | {type: 'dispose'};
const maxSide = 252, patch = 14;
const mean = [0.485, 0.456, 0.406], std = [0.229, 0.224, 0.225];
let session: ort.InferenceSession | undefined;

self.onmessage = async ({data}: MessageEvent<Message>) => {
  try {
    if (data.type === 'init') {
      ort.env.wasm.numThreads = 1;
      const started = performance.now();
      session = await ort.InferenceSession.create(new Uint8Array(data.model), {executionProviders: ['wasm']});
      self.postMessage({type: 'ready', ms: performance.now() - started});
    } else if (data.type === 'run') {
      if (!session) throw new Error('El modelo de profundidad no está preparado.');
      const {image} = data;
      // Lado mayor 252 px y ambos lados múltiplos del parche de 14 px del ViT.
      const scale = maxSide / Math.max(image.width, image.height);
      const align = (v: number) => Math.max(28, Math.round(v * scale / patch) * patch);
      const width = align(image.width), height = align(image.height);
      const canvas = new OffscreenCanvas(width, height);
      const ctx = canvas.getContext('2d', {willReadFrequently: true})!;
      ctx.drawImage(image, 0, 0, width, height);
      image.close();
      const pixels = ctx.getImageData(0, 0, width, height).data;
      const stride = width * height;
      const planar = new Float32Array(stride * 3);
      for (let c = 0; c < 3; c++) for (let i = 0; i < stride; i++) planar[c * stride + i] = (pixels[i * 4 + c]! / 255 - mean[c]!) / std[c]!;
      const input = new ort.Tensor('float32', planar, [1, 3, height, width]);
      const started = performance.now();
      const outputs = await session.run({[session.inputNames[0]!]: input});
      const prediction = outputs[session.outputNames[0]!]!;
      const [rows, columns] = prediction.dims.slice(-2) as [number, number];
      const values = new Float32Array(prediction.data as Float32Array);
      input.dispose(); prediction.dispose();
      if (rows * columns !== values.length) throw new Error('Dimensiones de salida inesperadas.');
      self.postMessage({type: 'result', id: data.id, values, width: columns, height: rows, ms: performance.now() - started}, [values.buffer]);
    } else if (data.type === 'dispose') {
      await session?.release();
      session = undefined;
    }
  } catch (error) {
    self.postMessage({type: 'error', id: (data as {id?: number}).id, message: (error as Error).message});
  }
};
