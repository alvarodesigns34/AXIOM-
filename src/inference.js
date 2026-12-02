globalThis.createVision = function createVision(root) {
  const {FilesetResolver, ObjectDetector, ImageEmbedder, InteractiveSegmenter} = globalThis.mediaPipe;
  let detector;
  let embedder;
  let files;
  let segmenter;
  const url = path => new URL(path, root).href;

  const infer = async (task, frame, point) => {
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
    } else if (task==='segment') {
      segmenter ??= await InteractiveSegmenter.createFromOptions(files,{
        baseOptions:options('./models/magic-touch.tflite'),outputCategoryMask:true,outputConfidenceMasks:false
      });
      run=()=>{
        let result;
        segmenter.segment(frame,{keypoint:point},({categoryMask:mask})=>{
          if (mask) result={width:mask.width,height:mask.height,pixels:new Uint8Array(mask.getAsUint8Array())};
        });
        if (!result) throw Error('No se obtuvo una máscara.');
        return result;
      };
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
  infer.close=()=>{
    detector?.close();
    embedder?.close();
    segmenter?.close();
  };
  return infer;
};
