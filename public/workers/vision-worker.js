// Worker clásico: MediaPipe (detector EfficientDet-Lite0, segmentación MagicTouch y embebedor MobileNetV3 heredado).
importScripts('../vendor/vision.js');
const {FilesetResolver, ObjectDetector, ImageEmbedder, InteractiveSegmenter} = self.mediaPipe;
const root = new URL('../', self.location.href);
const url = path => new URL(path, root).href;
let files, detector, segmenter, embedder;

async function run(task, frame, options) {
  files ??= await FilesetResolver.forVisionTasks(url('vendor/wasm'));
  const base = path => ({modelAssetPath: url(path), delegate: 'CPU'});
  if (task === 'detect') {
    detector ??= await ObjectDetector.createFromOptions(files, {baseOptions: base('models/detector.tflite'),
      scoreThreshold: 0.3, maxResults: 10, categoryDenylist: ['person']});
    return detector.detect(frame).detections
      .filter(d => d.categories[0]?.categoryName && d.categories[0].categoryName !== 'person')
      .map(d => ({label: d.categories[0].categoryName, score: d.categories[0].score,
        box: {x: d.boundingBox.originX / frame.width, y: d.boundingBox.originY / frame.height,
          w: d.boundingBox.width / frame.width, h: d.boundingBox.height / frame.height}}));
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
