// Evalúa la presencia humana anónima con el detector real de la app (worker MediaPipe en Chromium).
// Banco: validación de Open Images V7 (nunca test, que está sellado); cajas Person/Man/Woman/Boy/Girl verificadas por
// humanos, sin cajas de grupo. Mide presencia (sensibilidad y especificidad), error de conteo y cobertura del tapado.
// Uso: node experiments/personas/evaluar.mjs <url-app> <banco.json> <carpeta-imagenes> <salida.json>
import {chromium} from 'playwright';
import {readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const [url, bancoPath, imgDir, out] = process.argv.slice(2);
const banco = JSON.parse(readFileSync(bancoPath, 'utf8'));
const items = [...banco.positivos.map(p => ({id: p.id, cajas: p.cajas})), ...banco.negativos.map(id => ({id, cajas: []}))];
const browser = await chromium.launch({executablePath: process.env.AXIOM_CHROMIUM || undefined});
const page = await (await browser.newContext({serviceWorkers: 'block'})).newPage();
await page.route('**/banco/*.jpg', r => r.fulfill({body: readFileSync(join(imgDir, r.request().url().split('/').pop())), contentType: 'image/jpeg'}));
await page.goto(url);
const res = await page.evaluate(async items => {
  const worker = new Worker(new URL('workers/vision-worker.js', document.baseURI));
  let next = 1;
  const call = frame => new Promise((resolve, reject) => {
    const id = next++;
    const h = ({data}) => { if (data.id !== id) return; worker.removeEventListener('message', h); data.error ? reject(new Error(data.error)) : resolve(data.result); };
    worker.addEventListener('message', h);
    worker.postMessage({id, task: 'detect', frame}, [frame]);
  });
  const out = [];
  for (const it of items) {
    const img = new Image();
    img.src = 'banco/' + it.id + '.jpg';
    await img.decode();
    // Mismo tamaño que el bucle en vivo: lado mayor 640 px.
    const s = Math.min(1, 640 / Math.max(img.width, img.height));
    const c = document.createElement('canvas');
    c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    const r = await call(await createImageBitmap(c));
    // Tapado: detección densa a 1280 px (mosaicos solapados, umbral bajo), como al anonimizar.
    const s2 = Math.min(1, 1280 / Math.max(img.width, img.height));
    const c2 = document.createElement('canvas');
    c2.width = Math.round(img.width * s2); c2.height = Math.round(img.height * s2);
    c2.getContext('2d').drawImage(img, 0, 0, c2.width, c2.height);
    const dense = await new Promise((resolve, reject) => {
      const id = next++;
      const h = ({data}) => { if (data.id !== id) return; worker.removeEventListener('message', h); data.error ? reject(new Error(data.error)) : resolve(data.result); };
      worker.addEventListener('message', h);
      createImageBitmap(c2).then(frame => worker.postMessage({id, task: 'people-dense', frame, options: {}}, [frame]));
    });
    out.push({id: it.id, people: r.people, dense});
  }
  return out;
}, items);
await browser.close();

// Métricas. Conteo con el umbral de la app (0,4); tapado con todas las cajas (umbral 0,3) y margen del 12 %.
const byId = new Map(res.map(r => [r.id, r.people]));
const denseById = new Map(res.map(r => [r.id, r.dense]));
const grow = (b, m = 0.12) => ({x0: b.box.x - b.box.w * m, y0: b.box.y - b.box.h * m, x1: b.box.x + b.box.w * (1 + m), y1: b.box.y + b.box.h * (1 + m)});
/** Fracción del área de una caja verdadera tapada por la unión de máscaras (rejilla 40×40). */
function coveredFraction(gt, masks) {
  let inside = 0, total = 0;
  for (let i = 0; i < 40; i++) for (let j = 0; j < 40; j++) {
    const x = gt[0] + (gt[2] - gt[0]) * (i + 0.5) / 40, y = gt[1] + (gt[3] - gt[1]) * (j + 0.5) / 40;
    total++;
    if (masks.some(m => x >= m.x0 && x <= m.x1 && y >= m.y0 && y <= m.y1)) inside++;
  }
  return inside / total;
}
const rows = items.map(it => {
  const ps = byId.get(it.id) ?? [];
  const counted = ps.filter(p => p.score >= 0.4).length;
  const masksR1 = ps.map(p => grow(p));
  const masks = (denseById.get(it.id) ?? []).map(p => grow(p));
  const cov = it.cajas.map(g => coveredFraction(g, masks));
  const area = it.cajas.map(g => (g[2] - g[0]) * (g[3] - g[1]));
  const covR1 = it.cajas.map(g => coveredFraction(g, masksR1));
  // Área de imagen tapada (rejilla 40×40): en imágenes sin personas es información perdida sin necesidad.
  const masked = coveredFraction([0, 0, 1, 1], masks);
  return {id: it.id, gt: it.cajas.length, counted, masks: masks.length, cov, covR1, area, masked};
});
const pos = rows.filter(r => r.gt > 0), neg = rows.filter(r => r.gt === 0);
const boot = (arr, f, n = 1000) => {
  let seed = 7; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
  const vals = [];
  for (let k = 0; k < n; k++) vals.push(f(arr.map(() => arr[Math.floor(rnd() * arr.length)])));
  vals.sort((a, b) => a - b);
  return [vals[Math.floor(n * 0.025)], vals[Math.floor(n * 0.975)]].map(v => Number(v.toFixed(3)));
};
const sens = a => a.filter(r => r.counted > 0).length / a.length;
const spec = a => a.filter(r => r.counted === 0).length / a.length;
const mae = a => a.reduce((s, r) => s + Math.abs(r.counted - r.gt), 0) / a.length;
const allBoxes = pos.flatMap(r => r.cov.map((c, i) => ({c, area: r.area[i]})));
const fully = a => a.filter(x => x.c >= 0.9).length / a.length;
const big = allBoxes.filter(x => x.area >= 0.02);
const r1Boxes = pos.flatMap(r => r.covR1.map(c => ({c})));
const result = {
  fecha: new Date().toISOString(),
  banco: 'Open Images V7 validación (no test): ' + pos.length + ' imágenes con personas, ' + neg.length + ' sin personas; cajas verificadas por humanos, sin grupos',
  detector: 'EfficientDet-Lite0 COCO (MediaPipe) en el worker de la app, lado 640 px; contar con score ≥ 0,4; tapar con score ≥ 0,3 y margen 12 %',
  emulacion: 'Chromium de escritorio, no hardware móvil',
  presencia: {sensibilidad: Number(sens(pos).toFixed(3)), ic95: boot(pos, sens), especificidad: Number(spec(neg).toFixed(3)), ic95_esp: boot(neg, spec)},
  conteo: {mae: Number(mae(pos).toFixed(2)), ic95: boot(pos, mae),
    sesgo_medio: Number((pos.reduce((s, r) => s + r.counted - r.gt, 0) / pos.length).toFixed(2))},
  tapado: {cajas: allBoxes.length, tapadas_90: Number(fully(allBoxes).toFixed(3)), ic95: boot(allBoxes, fully),
    grandes_cajas: big.length, grandes_tapadas_90: Number(fully(big).toFixed(3)), ic95_grandes: boot(big, fully),
    metodo: 'denso: 1280 px, completo + 2×2 mosaicos al 60 %, umbral 0,15, margen 12 %',
    r1_rapido_tapadas_90: Number(fully(r1Boxes).toFixed(3)),
    area_tapada_media_sin_personas: Number((neg.reduce((s, r) => s + r.masked, 0) / neg.length).toFixed(3)),
    imagenes_sin_personas_con_algo_tapado: neg.filter(r => r.masked > 0).length},
};
writeFileSync(out, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
