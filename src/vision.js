let worker;
let fallback;
let workerAvailable = typeof Worker === 'function' && typeof OffscreenCanvas === 'function';

function loadScript(path) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = new URL(path, import.meta.url).href;
    script.onload = resolve;
    script.onerror = () => reject(Error('No se pudo cargar el motor visual.'));
    document.head.append(script);
  });
}

async function runWorker(task, surface) {
  worker ??= new Worker(new URL('./vision-worker.js', import.meta.url));
  const frame = await createImageBitmap(surface);
  return new Promise((resolve, reject) => {
    const timeout = setTimeout(() => reject(Error('El motor visual no respondió.')), 12000);
    worker.onmessage = ({data}) => {
      clearTimeout(timeout);
      if (data.error) reject(Error(data.error));
      else resolve(data);
    };
    worker.onerror = event => {
      clearTimeout(timeout);
      reject(Error(event.message || 'El motor visual se detuvo.'));
    };
    try {
      worker.postMessage({task, frame}, [frame]);
    } catch (error) {
      clearTimeout(timeout);
      frame.close();
      reject(error);
    }
  });
}

export async function infer(task, surface) {
  if (workerAvailable) {
    try {
      return {...await runWorker(task, surface), backend:'Worker'};
    } catch (error) {
      console.warn('AXIOM: inferencia en worker no disponible', error);
      worker?.terminate();
      worker = undefined;
      workerAvailable = false;
    }
  }
  fallback ??= Promise.all([loadScript('./vendor/vision.js'), loadScript('./inference.js')])
    .then(() => globalThis.createVision(import.meta.url))
    .catch(error => {
      fallback = undefined;
      throw error;
    });
  const run = await fallback;
  return {...await run(task, surface), backend:'CPU'};
}
