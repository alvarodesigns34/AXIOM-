globalThis.createVision = function createVision(root) {
  const {FilesetResolver, ObjectDetector, ImageEmbedder} = globalThis.mediaPipe;
  let detector;
  let embedder;
  let files;
  const url = path => new URL(path, root).href;

  return async (task, frame) => {
    files ??= await FilesetResolver.forVisionTasks(url('./vendor/wasm'));
    const options = path => ({modelAssetPath:url(path), delegate:'CPU'});
    let run;
    if (task === 'detect') {
      detector ??= await ObjectDetector.createFromOptions(files, {
        baseOptions:options('./models/detector.tflite'), scoreThreshold:0.35,
        maxResults:12, categoryDenylist:['person']
      });
      run = () => detector.detect(frame).detections.filter(detection =>
        detection.categories[0]?.categoryName && detection.categories[0].categoryName !== 'person');
    } else {
      embedder ??= await ImageEmbedder.createFromOptions(files, {
        baseOptions:options('./models/embedder.tflite'), l2Normalize:true
      });
      run = () => Array.from(embedder.embed(frame).embeddings[0].floatEmbedding);
    }
    const start = performance.now();
    const result = run();
    return {result, ms:performance.now() - start};
  };
};
