import { cp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';
import {join,relative,sep} from 'node:path';

await rm('dist', {recursive:true, force:true});
await mkdir('dist/vendor', {recursive:true});
await cp('public', 'dist', {recursive:true});
await cp('src', 'dist', {recursive:true});
const media = 'node_modules/@mediapipe/tasks-vision';
const bundle = await readFile(media + '/vision_bundle.cjs', 'utf8');
await writeFile('dist/vendor/vision.js', 'globalThis.mediaPipe = (() => { const exports = {};\n' + bundle + '\nreturn exports; })();');
await cp(media + '/wasm', 'dist/vendor/wasm', {recursive:true});
const ocr = {
  'tesseract.js':'tesseract.js/dist/tesseract.esm.min.js',
  'worker.min.js':'tesseract.js/dist/worker.min.js',
  'tesseract-core-lstm.wasm.js':'tesseract.js-core/tesseract-core-lstm.wasm.js',
  'eng.traineddata.gz':'@tesseract.js-data/eng/4.0.0_best_int/eng.traineddata.gz',
  'spa.traineddata.gz':'@tesseract.js-data/spa/4.0.0_best_int/spa.traineddata.gz',
  'LICENSE':'tesseract.js-core/LICENSE',
  'tesseract.LICENSE.txt':'tesseract.js/dist/tesseract.min.js.LICENSE.txt',
  'worker.min.js.LICENSE.txt':'tesseract.js/dist/worker.min.js.LICENSE.txt'
};
await mkdir('dist/ocr',{recursive:true});
for (const [file,source] of Object.entries(ocr)) await cp('node_modules/'+source,'dist/ocr/'+file);
const ort = 'node_modules/onnxruntime-web';
await cp(ort+'/dist/ort.wasm.min.mjs','dist/depth/ort.mjs');
for (const name of ['ort-wasm-simd-threaded.mjs','ort-wasm-simd-threaded.wasm']) {
  await cp(ort+'/dist/'+name,'dist/depth/'+name);
}
await writeFile('dist/.nojekyll','');
const assets = (await readdir('dist', {recursive:true, withFileTypes:true}))
  .filter(entry=>entry.isFile() && entry.name!=='sw.js')
  .map(entry=>relative('dist',join(entry.parentPath,entry.name)).split(sep))
  .filter(segments=>segments.every(segment=>!segment.startsWith('.')))
  .map(segments=>'./'+segments.join('/'))
  .sort();
const hash = createHash('sha256');
for (const path of assets) hash.update(path).update(await readFile('dist/' + path));
const optional=path=>path.startsWith('./ocr/') || path.startsWith('./depth/') || path==='./models/magic-touch.tflite';
const template = await readFile('scripts/sw.js', 'utf8');
await writeFile('dist/sw.js', template
  .replace('__VERSION__', hash.digest('hex').slice(0, 16))
  .replace('__ASSETS__', JSON.stringify(assets.filter(path=>!optional(path))))
  .replace('__OPTIONAL__', JSON.stringify(assets.filter(optional))));
