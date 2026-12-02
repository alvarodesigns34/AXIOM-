// Copia los motores de terceros (WASM y paquetes) desde node_modules a public/vendor para servirlos desde el propio origen.
import {cp, mkdir, readFile, writeFile, rm} from 'node:fs/promises';

const out = 'public/vendor';
await rm(out, {recursive: true, force: true});
await mkdir(out + '/ort', {recursive: true});
await mkdir(out + '/ocr', {recursive: true});
const media = 'node_modules/@mediapipe/tasks-vision';
const bundle = await readFile(media + '/vision_bundle.cjs', 'utf8');
await writeFile(out + '/vision.js', 'globalThis.mediaPipe = (() => { const exports = {};\n' + bundle + '\nreturn exports; })();');
await cp(media + '/wasm', out + '/wasm', {recursive: true});
await cp('node_modules/@mediapipe/tasks-vision/LICENSE', out + '/LICENSE-MediaPipe.txt').catch(() => {});
for (const name of ['ort-wasm-simd-threaded.mjs', 'ort-wasm-simd-threaded.wasm']) {
  await cp('node_modules/onnxruntime-web/dist/' + name, out + '/ort/' + name);
}
const ocr = {
  'tesseract.esm.min.js': 'tesseract.js/dist/tesseract.esm.min.js',
  'worker.min.js': 'tesseract.js/dist/worker.min.js',
  'tesseract-core-lstm.wasm.js': 'tesseract.js-core/tesseract-core-lstm.wasm.js',
  'eng.traineddata.gz': '@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz',
  'spa.traineddata.gz': '@tesseract.js-data/spa/4.0.0_best_int/spa.traineddata.gz',
  'LICENSE': 'tesseract.js-core/LICENSE'
};
for (const [file, source] of Object.entries(ocr)) await cp('node_modules/' + source, out + '/ocr/' + file);
console.log('vendor listo');
