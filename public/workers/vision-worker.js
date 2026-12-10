// Worker clásico: MediaPipe (detector EfficientDet-Lite0, segmentación MagicTouch y embebedor MobileNetV3 heredado).
importScripts('../vendor/vision.js');
const {FilesetResolver, ObjectDetector, ImageEmbedder, InteractiveSegmenter} = self.mediaPipe;
const root = new URL('../', self.location.href);
const url = path => new URL(path, root).href;
let files, detector, densePeople, segmenter, embedder;

async function run(task, frame, options) {
  files ??= await FilesetResolver.forVisionTasks(url('vendor/wasm'));
  const base = path => ({modelAssetPath: url(path), delegate: 'CPU'});
  if (task === 'detect') {
    // «person» se detecta solo como categoría genérica y anónima (mandato §5.2): sus cajas salen en un campo aparte,
    // sin etiqueta ni identificador, para contar, medir densidad y difuminar. Nunca entran en el seguimiento de objetos.
    detector ??= await ObjectDetector.createFromOptions(files, {baseOptions: base('models/detector.tflite'),
      scoreThreshold: 0.3, maxResults: 25});
    const all = detector.detect(frame).detections.filter(d => d.categories[0]?.categoryName);
    const box = d => ({x: d.boundingBox.originX / frame.width, y: d.boundingBox.originY / frame.height,
      w: d.boundingBox.width / frame.width, h: d.boundingBox.height / frame.height});
    const people = all.filter(d => d.categories[0].categoryName === 'person')
      .map(d => ({score: d.categories[0].score, box: box(d)}));
    const objects = all.filter(d => d.categories[0].categoryName !== 'person').slice(0, 10)
      .map(d => ({label: d.categories[0].categoryName, score: d.categories[0].score, box: box(d)}));
    return {objects, people};
  }
  if (task === 'people-dense') {
    // Solo para anonimizar imágenes que salen del dispositivo: fotograma completo más 2×2 mosaicos solapados (las
    // personas pequeñas se escapan al reducir) y umbral bajo, porque ante la duda se tapa. Devuelve cajas sin etiqueta.
    densePeople ??= await ObjectDetector.createFromOptions(files, {baseOptions: base('models/detector.tflite'),
      scoreThreshold: options.minScore ?? 0.15, maxResults: 40, categoryAllowlist: ['person']});
    const W = frame.width, H = frame.height, out = [];
    const views = [{x: 0, y: 0, w: W, h: H}];
    if (options.tiles !== false && Math.max(W, H) >= 600) {
      const tw = Math.round(W * 0.6), th = Math.round(H * 0.6);
      for (const [x, y] of [[0, 0], [W - tw, 0], [0, H - th], [W - tw, H - th]]) views.push({x, y, w: tw, h: th});
    }
    for (const v of views) {
      const c = new OffscreenCanvas(v.w, v.h);
      c.getContext('2d').drawImage(frame, v.x, v.y, v.w, v.h, 0, 0, v.w, v.h);
      for (const d of densePeople.detect(c).detections) {
        out.push({score: d.categories[0].score, box: {x: (v.x + d.boundingBox.originX) / W, y: (v.y + d.boundingBox.originY) / H,
          w: d.boundingBox.width / W, h: d.boundingBox.height / H}});
      }
    }
    return out;
  }
  if (task === 'segment') {
    segmenter ??= await InteractiveSegmenter.createFromOptions(files, {baseOptions: base('models/magic-touch.tflite'),
      outputCategoryMask: true, outputConfidenceMasks: false});
    let result = null;
    segmenter.segment(frame, {keypoint: options.point}, ({categoryMask: mask}) => {
      if (mask) result = {width: mask.width, height: mask.height, pixels: new Uint8Array(mask.getAsUint8Array())};
    });
    if (!result) throw new Error('No se obtuvo una máscara.');
    return result;
  }
  if (task === 'embed-legacy') {
    embedder ??= await ImageEmbedder.createFromOptions(files, {baseOptions: base('models/embedder.tflite'), l2Normalize: true});
    return Array.from(embedder.embed(frame).embeddings[0].floatEmbedding);
  }
  throw new Error('Tarea desconocida.');
}

self.onmessage = async ({data: {id, task, frame, options}}) => {
  const started = performance.now();
  try {
    const result = await run(task, frame, options ?? {});
    self.postMessage({id, result, ms: performance.now() - started});
  } catch (error) {
    self.postMessage({id, error: String(error?.message ?? error)});
  } finally {
    frame?.close?.();
  }
};
