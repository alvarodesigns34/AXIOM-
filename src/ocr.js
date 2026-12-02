const url=path=>new URL(path,import.meta.url).href;

export async function readText(canvas) {
  const {default:{createWorker}}=await import('./ocr/tesseract.js');
  const worker=await createWorker(['spa','eng'],1,{
    workerPath:url('./ocr/worker.min.js'), corePath:url('./ocr/tesseract-core-lstm.wasm.js'),
    langPath:url('./ocr'),workerBlobURL:false,cacheMethod:'none'
  });
  try {
    const {data}=await worker.recognize(canvas);
    return data.text.trim();
  } finally {
    await worker.terminate();
  }
}
