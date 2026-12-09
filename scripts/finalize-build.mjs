// Genera dist/sw.js: la app funciona sin conexión tras la primera visita.
// - Caché de la app (versionada por contenido): HTML, JS, CSS, iconos, manifiesto, fondo de vectores y workers.
// - Caché de motores de terceros (MediaPipe, ONNX Runtime, OCR): se llena al primer uso y se versiona por su contenido.
// - Los modelos .onnx NO pasan por aquí: los gestiona la app con verificación SHA-256 en una caché propia
//   («axiom-models-v1») que sobrevive a las actualizaciones.
import {readdir, readFile, stat, writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {join, relative, sep} from 'node:path';

const dist = 'dist';
async function walk(dir) {
  const out = [];
  for (const entry of await readdir(dir, {withFileTypes: true})) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...await walk(full)); else out.push(full);
  }
  return out;
}
const files = (await walk(dist)).map(f => relative(dist, f).split(sep).join('/'));
// El vocabulario abierto (3 MB) solo lo usa el motor de alta precisión: se guarda al primer uso, no al instalar.
const lazy = f => f.startsWith('vendor/') || f.startsWith('models/cabezas/t6-') || f.endsWith('.tflite') || f.endsWith('.traineddata.gz') || f.endsWith('.wasm');
const skip = f => f.endsWith('.map') || f.endsWith('.onnx') || /\.onnx\.part\d+$/.test(f) || f === 'sw.js' || f.endsWith('.md') || f.endsWith('.txt');
const shell = files.filter(f => !skip(f) && !lazy(f));
const vendor = files.filter(f => !skip(f) && lazy(f));

const hash = async list => {
  const h = createHash('sha256');
  for (const f of list.sort()) { h.update(f); h.update(await readFile(join(dist, f))); }
  return h.digest('hex').slice(0, 16);
};
const appVersion = await hash(shell);
const vendorVersion = await hash(vendor);
const shellBytes = (await Promise.all(shell.map(f => stat(join(dist, f))))).reduce((s, x) => s + x.size, 0);

const sw = `// Generado por scripts/finalize-build.mjs. No editar.
const APP = 'axiom-app-${appVersion}';
const VENDOR = 'axiom-vendor-${vendorVersion}';
const SHELL = ${JSON.stringify(['./', ...shell.filter(f => f !== 'index.html')])};
const LAZY = /(\\/vendor\\/|\\/models\\/cabezas\\/t6-|\\.tflite$|\\.wasm$)/;

self.addEventListener('install', event => {
  event.waitUntil(caches.open(APP).then(cache => cache.addAll(SHELL.map(f => new Request(f, {cache: 'reload'})))).then(() => self.skipWaiting()));
});

self.addEventListener('activate', event => {
  event.waitUntil((async () => {
    for (const key of await caches.keys()) {
      // Nunca se borra la caché de modelos verificados: una actualización de la app no obliga a descargarlos otra vez.
      if ((key.startsWith('axiom-app-') && key !== APP) || (key.startsWith('axiom-vendor-') && key !== VENDOR)) await caches.delete(key);
      // Cachés de la 0.3 («axiom:<ámbito>:<versión>», con sus modelos): ya no se usan. La memoria está en IndexedDB.
      else if (key.startsWith('axiom:' + self.registration.scope + ':')) await caches.delete(key);
    }
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin || url.pathname.endsWith('.onnx') || /\\.onnx\\.part\\d+$/.test(url.pathname)) return;
  if (request.mode === 'navigate') {
    // Red primero (actualizaciones rápidas), con la app guardada como respaldo sin conexión.
    event.respondWith(fetch(request).catch(async () => (await caches.match('./', {ignoreSearch: true, ignoreVary: true})) ?? Response.error()));
    return;
  }
  if (LAZY.test(url.pathname)) {
    event.respondWith(caches.open(VENDOR).then(async cache => {
      const hit = await cache.match(request, {ignoreVary: true});
      if (hit) return hit;
      const response = await fetch(request);
      if (response.ok) cache.put(request, response.clone());
      return response;
    }));
    return;
  }
  event.respondWith(caches.match(request, {ignoreVary: true}).then(hit => hit ?? fetch(request)));
});
`;
await writeFile(join(dist, 'sw.js'), sw);
console.log(`sw.js: app ${appVersion} (${shell.length} archivos, ${(shellBytes / 1e6).toFixed(1)} MB) · motores ${vendorVersion} (${vendor.length} archivos bajo demanda)`);
