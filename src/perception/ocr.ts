// Lectura de texto en el dispositivo (Tesseract, español e inglés). Bajo demanda y sobre el foco.
type Tesseract = {createWorker: (langs: string[], oem: number, options: Record<string, unknown>) => Promise<{
  recognize: (image: HTMLCanvasElement) => Promise<{data: {text: string; confidence: number}}>; terminate: () => Promise<unknown>}>};

const vendor = (path: string) => new URL('vendor/ocr/' + path, document.baseURI).href;

export async function readText(canvas: HTMLCanvasElement, onProgress?: (progress: number) => void) {
  const module = await import(/* @vite-ignore */ vendor('tesseract.esm.min.js')) as {default: Tesseract};
  const worker = await module.default.createWorker(['spa', 'eng'], 1, {
    workerPath: vendor('worker.min.js'), corePath: vendor('tesseract-core-lstm.wasm.js'),
    langPath: vendor('').replace(/\/$/, ''), workerBlobURL: false, cacheMethod: 'none', gzip: true,
    logger: onProgress ? (m: {status?: string; progress?: number}) => {
      if (typeof m.progress === 'number') onProgress(m.status === 'recognizing text' ? 0.3 + m.progress * 0.7 : m.progress * 0.3);
    } : undefined,
  });
  try {
    const started = performance.now();
    const {data} = await worker.recognize(canvas);
    return {text: data.text.replace(/\n{3,}/g, '\n\n').trim(), confidence: data.confidence, ms: performance.now() - started};
  } finally {
    await worker.terminate();
  }
}
