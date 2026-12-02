const started = performance.now();
const events = [];

export function record(task,values) {
  events.push({task, t:Math.round(performance.now()-started),...values});
  if (events.length > 200) events.shift();
}

export function download(name,data) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url),2000);
}

export function exportDiagnostics() {
  const detections = events.filter(event=>event.task === 'detect' && Number.isFinite(event.duration));
  const ordered = detections.map(event => event.duration).sort((a,b) => a-b);
  const elapsed = detections.at(-1)?.t - detections[0]?.t;
  download('axiom-diagnostico.json',{
    version:2,
    browser:navigator.userAgent,
    standalone:matchMedia('(display-mode: standalone)').matches || navigator.standalone === true,
    connection:navigator.onLine,
    workerControlled:Boolean(navigator.serviceWorker?.controller),
    capabilities:{webgpu:Boolean(navigator.gpu),offscreenCanvas:typeof OffscreenCanvas === 'function',wasm:typeof WebAssembly === 'object'},
    summary:{samples:detections.length,p50:ordered[Math.floor(ordered.length*0.5)] ?? null,
      p95:ordered[Math.floor(ordered.length*0.95)] ?? null,
      detectionHertz:elapsed > 0 ? (detections.length-1)*1000/elapsed : null},
    events
  });
}
