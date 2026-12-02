import { cp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises';
import { createHash } from 'node:crypto';

await rm('dist', {recursive:true, force:true});
await mkdir('dist/vendor', {recursive:true});
await cp('public', 'dist', {recursive:true});
await cp('src', 'dist', {recursive:true});
const media = 'node_modules/@mediapipe/tasks-vision';
const bundle = await readFile(media + '/vision_bundle.cjs', 'utf8');
await writeFile('dist/vendor/vision.js', 'globalThis.mediaPipe = (() => { const exports = {};\n' + bundle + '\nreturn exports; })();');
await cp(media + '/wasm', 'dist/vendor/wasm', {recursive:true});
const assets = (await readdir('dist', {recursive:true, withFileTypes:true}))
  .filter(entry => entry.isFile() && entry.name !== 'sw.js')
  .map(entry => entry.parentPath.slice(5) + '/' + entry.name)
  .map(path => './' + path.replace(/^\//, ''))
  .sort();
const hash = createHash('sha256');
for (const path of assets) hash.update(path).update(await readFile('dist/' + path));
const template = await readFile('scripts/sw.js', 'utf8');
await writeFile('dist/sw.js', template
  .replace('__VERSION__', hash.digest('hex').slice(0, 16))
  .replace('__ASSETS__', JSON.stringify(assets)));
