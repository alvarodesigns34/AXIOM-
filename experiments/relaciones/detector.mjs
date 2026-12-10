// Relaciones espaciales con las cajas del detector real de la app (no las verdaderas): para cada par anotado se buscan
// las detecciones que coinciden con las cajas verdaderas (misma clase, IoU ≥ 0,5) y se aplica relationBetween.
// Uso: node experiments/relaciones/detector.mjs <pares.json> <img-dir> <salida.json>   (vista previa en 127.0.0.1:3102)
import {chromium} from 'playwright';
import {readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {relationBetween} from '../../src/perception/relations.ts';
import {spanishLabel} from '../../src/perception/labels.ts';

const [paresPath, imgDir, out] = process.argv.slice(2);
const pares = JSON.parse(readFileSync(paresPath, 'utf8'));
const ids = [...new Set(pares.map(p => p.id))];
const browser = await chromium.launch({executablePath: process.env.AXIOM_CHROMIUM || undefined});
const page = await (await browser.newContext({serviceWorkers: 'block'})).newPage();
await page.route('**/banco/*.jpg', r => r.fulfill({body: readFileSync(join(imgDir, r.request().url().split('/').pop())), contentType: 'image/jpeg'}));
await page.goto('http://127.0.0.1:3102/');
const dets = await page.evaluate(async ([ids, UMBRAL]) => {
  const worker = new Worker(new URL('workers/vision-worker.js', document.baseURI));
  let next = 1;
  const call = frame => new Promise((res, rej) => { const id = next++; const h = ({data}) => { if (data.id !== id) return; worker.removeEventListener('message', h); data.error ? rej(new Error(data.error)) : res(data.result); }; worker.addEventListener('message', h); worker.postMessage({id, task: 'detect', frame}, [frame]); });
  const out = {};
  for (const id of ids) {
    const img = new Image(); img.src = 'banco/' + id + '.jpg'; await img.decode();
    const c = document.createElement('canvas'); const s = Math.min(1, 640 / Math.max(img.width, img.height));
    c.width = Math.round(img.width * s); c.height = Math.round(img.height * s); c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    out[id] = (await call(await createImageBitmap(c))).objects.filter(d => d.score >= Number(UMBRAL));
  }
  return out;
}, [ids, process.env.UMBRAL ?? 0.4]);
await browser.close();
const iou = (a, b) => { const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y); const i = Math.max(0, w) * Math.max(0, h); return i / (a.w * a.h + b.w * b.h - i || 1); };
const box = v => ({x: v[0], y: v[1], w: v[2] - v[0], h: v[3] - v[1]});
const match = (id, label, gt) => (dets[id] ?? []).map(d => ({label: spanishLabel(d.label), box: d.box})).filter(d => d.label === label && iou(d.box, gt) >= 0.5).sort((x, y) => iou(y.box, gt) - iou(x.box, gt))[0];
const esperada = {on: 'encima_de', inside_of: 'dentro_de', contain: 'contiene', at: null};
const filas = pares.map(p => {
  const a = match(p.id, p.a, box(p.ba)), b = match(p.id, p.b, box(p.bb));
  const pred = a && b ? relationBetween(a, b)?.kind ?? null : undefined; // undefined = el detector no vio alguno de los dos
  const pv = (pred === 'a_la_izquierda_de' || pred === 'a_la_derecha_de') ? null : pred;
  return {rel: p.rel, esperada: esperada[p.rel], detectados: Boolean(a && b), pred: pv};
});
const by = r => filas.filter(f => f.rel === r);
const res = {
  fecha: new Date().toISOString(), umbral_detector: Number(process.env.UMBRAL ?? 0.4), imagenes: ids.length, pares: filas.length,
  nota: 'Cajas del detector EfficientDet-Lite0 (umbral 0,4) emparejadas con las verdaderas (misma clase, IoU ≥ 0,5). «at» (silla a la mesa) no es una relación de apoyo ni de contención: cualquier «encima» o «dentro» allí es un falso positivo.',
  por_relacion: Object.fromEntries(['on', 'inside_of', 'at'].map(r => [r, {
    pares: by(r).length,
    ambos_detectados: by(r).filter(f => f.detectados).length,
    acierta_si_detectados: by(r).filter(f => f.detectados && f.pred === f.esperada).length,
    falsos_positivos: r === 'at' ? by(r).filter(f => f.detectados && f.pred).length : undefined,
  }])),
};
writeFileSync(out, JSON.stringify(res, null, 2));
console.log(JSON.stringify(res, null, 2));
