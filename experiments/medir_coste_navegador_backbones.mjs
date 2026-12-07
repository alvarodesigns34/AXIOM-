// Mide el coste REAL en ONNX Runtime Web 1.31.1 (WASM 1 hilo, el mismo motor de la PWA)
// de ejecutar el extractor actual (`dinov2s-t3-q8.onnx`, 23 MB) frente a la base visual más capaz
// (`siglip2-b16-vision-q4.onnx`, 63 MB) en Chromium (perfil iPad 11" horizontal) y WebKit (perfil iPhone 13).
// Nota honesta: se mide en navegadores emulados en Linux (2 vCPU); los tiempos y consumo de RAM
// en hardware físico Apple A16 (iPad 11") y A15 (iPhone 13) deben comprobarse en los dispositivos reales.
import http from 'node:http';
import {createReadStream, existsSync, statSync, writeFileSync, mkdirSync} from 'node:fs';
import {resolve, extname} from 'node:path';
import {chromium, webkit} from 'playwright';

const RAIZ = resolve(new URL('..', import.meta.url).pathname);
const MODELS = [
  {id: 'dinov2s-t3-q8', path: resolve(RAIZ, 'public/models/dinov2s-t3-q8.onnx'), inputName: 'pixel_values', url: '/m/dinov2s-t3-q8.onnx'},
  {id: 'siglip2-b16-q4', path: resolve(RAIZ, 'local/siglip2/siglip2-b16-vision-q4.onnx'), inputName: 'pixel_values', url: '/m/siglip2-b16-q4.onnx'},
];

const MIME = {'.html': 'text/html', '.js': 'application/javascript', '.mjs': 'application/javascript', '.wasm': 'application/wasm', '.onnx': 'application/octet-stream'};

const htmlPage = `<!doctype html><html><head><meta charset="utf-8"></head><body>
<script type="module">
import * as ort from '/ort/ort.wasm.min.mjs';
ort.env.wasm.wasmPaths = '/ort/';
ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;

window.benchModel = async (url, inputName) => {
  const memBefore = performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : null;
  const tFetch0 = performance.now();
  const resp = await fetch(url);
  if (!resp.ok) throw new Error('HTTP ' + resp.status);
  const buf = new Uint8Array(await resp.arrayBuffer());
  const fetchMs = Math.round(performance.now() - tFetch0);

  const tLoad0 = performance.now();
  const sess = await ort.InferenceSession.create(buf, {executionProviders: ['wasm']});
  const initMs = Math.round(performance.now() - tLoad0);

  const data = new Float32Array(1 * 3 * 224 * 224);
  for (let i = 0; i < data.length; i++) data[i] = ((i % 255) / 255 - 0.5) * 2;
  const tensor = new ort.Tensor('float32', data, [1, 3, 224, 224]);

  // Warmup + 4 inferencias reales
  const tWarm0 = performance.now();
  const firstOut = await sess.run({[inputName]: tensor});
  const warmupMs = Math.round(performance.now() - tWarm0);
  const outName = Object.keys(firstOut)[0];
  const outDims = firstOut[outName].dims;

  const times = [];
  for (let k = 0; k < 4; k++) {
    const t0 = performance.now();
    await sess.run({[inputName]: tensor});
    times.push(Math.round(performance.now() - t0));
  }
  times.sort((a, b) => a - b);
  const p50 = times[Math.floor(times.length / 2)];
  const p90 = times[times.length - 1];
  const memAfter = performance.memory ? Math.round(performance.memory.usedJSHeapSize / 1e6) : null;
  await sess.release();
  return {ok: true, bytes: buf.byteLength, mb: Number((buf.byteLength / 1e6).toFixed(2)), fetchMs, initMs, warmupMs, p50Ms: p50, p90Ms: p90, outDims, jsHeapMbBefore: memBefore, jsHeapMbAfter: memAfter};
};
window.__ready = true;
</script></body></html>`;

const server = http.createServer((req, res) => {
  const url = (req.url || '/').split('?')[0];
  if (url === '/') {
    res.writeHead(200, {'Content-Type': 'text/html'});
    res.end(htmlPage);
    return;
  }
  if (url.startsWith('/ort/')) {
    const p = resolve(RAIZ, 'node_modules/onnxruntime-web/dist', url.slice(5));
    if (existsSync(p)) {
      res.writeHead(200, {'Content-Type': MIME[extname(p)] || 'application/octet-stream'});
      createReadStream(p).pipe(res);
      return;
    }
  }
  const m = MODELS.find(x => x.url === url);
  if (m && existsSync(m.path)) {
    res.writeHead(200, {'Content-Type': 'application/octet-stream', 'Content-Length': statSync(m.path).size});
    createReadStream(m.path).pipe(res);
    return;
  }
  res.writeHead(404); res.end('not found');
});

await new Promise(r => server.listen(0, '127.0.0.1', r));
const port = server.address().port;

const resultados = {};
for (const target of [
  {name: 'chromium_ipad_11_horizontal_emulado', launcher: chromium, opts: {executablePath: process.env.AXIOM_CHROMIUM || '/usr/bin/google-chrome'}, vp: {width: 1180, height: 820}},
  {name: 'webkit_iphone_13_emulado', launcher: webkit, opts: {}, vp: {width: 390, height: 844}},
]) {
  resultados[target.name] = {};
  let browser;
  try {
    browser = await target.launcher.launch(target.opts);
    for (const m of MODELS) {
      const ctx = await browser.newContext({viewport: target.vp});
      const page = await ctx.newPage();
      await page.goto(`http://127.0.0.1:${port}/`);
      await page.waitForFunction(() => window.__ready === true, null, {timeout: 15_000});
      try {
        resultados[target.name][m.id] = await page.evaluate(({u, inp}) => window.benchModel(u, inp), {u: m.url, inp: m.inputName});
      } catch (err) {
        resultados[target.name][m.id] = {ok: false, error: String(err?.message || err)};
      }
      await ctx.close();
    }
  } finally {
    if (browser) await browser.close();
  }
}

server.close();
mkdirSync(resolve(RAIZ, 'fabrica/entrenamiento/t5/resultados'), {recursive: true});
const out = {
  fecha: '2026-12-07',
  motor: 'onnxruntime-web 1.31.1 WASM 1 hilo (mismo entorno que la PWA)',
  nota_honesta: 'Medición en navegadores emulados en VM Linux (2 vCPU). Los tiempos y memoria reales en iPad A16 11" y iPhone 13 físicos deben validarse en hardware físico.',
  resultados,
};
writeFileSync(resolve(RAIZ, 'fabrica/entrenamiento/t5/resultados/coste_navegador_backbones.json'), JSON.stringify(out, null, 2));
console.log(JSON.stringify(out, null, 2));
