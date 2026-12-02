import * as ort from './depth/ort.mjs';

ort.env.wasm.numThreads=1;
ort.env.wasm.wasmPaths=new URL('./depth/',import.meta.url).href;
const mean=[0.485,0.456,0.406];
const deviation=[0.229,0.224,0.225];

self.onmessage=async({data:{pixels,width,height}})=>{
  let session;
  let input;
  let prediction;
  try {
    const start=performance.now();
    session=await ort.InferenceSession.create(new URL('./depth/model.onnx',import.meta.url).href,{
      executionProviders:['wasm']
    });
    const initialization=performance.now()-start;
    const stride=width*height;
    const planar=new Float32Array(stride*3);
    for (let channel=0;channel<3;channel++) {
      for (let i=0;i<stride;i++) planar[channel*stride+i]=(pixels[i*4+channel]/255-mean[channel])/deviation[channel];
    }
    input=new ort.Tensor('float32',planar,[1,3,height,width]);
    const now=performance.now();
    const outputs=await session.run({[session.inputNames[0]]:input});
    prediction=outputs[session.outputNames[0]];
    const [rows,columns]=prediction.dims.slice(-2);
    const values=new Float32Array(prediction.data);
    if (rows*columns!==values.length) throw Error('Dimensiones de salida inesperadas.');
    const elapsed=performance.now()-now;
    self.postMessage({values,width:columns,height:rows,initialization,elapsed},[values.buffer]);
  } catch {
    self.postMessage({error:'No se pudo calcular la profundidad relativa en este dispositivo.'});
  } finally {
    input?.dispose();
    prediction?.dispose();
    await session?.release();
  }
};
