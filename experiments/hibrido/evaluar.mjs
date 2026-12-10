// Arquitectura híbrida: ¿mejora el reconocimiento si Mistral verifica lo que T6 afirma o duda?
// Reglas fijadas antes de medir:
//   - Solo T6: un concepto es positivo si su logit supera su umbral publicado (1.2.0).
//   - Híbrido: candidatos = positivos de T6 + dudosos (umbral − 1,5 ≤ logit < umbral), como mucho 10 por imagen, más 2
//     controles al azar del vocabulario; Mistral Large 4 (ruta «etiquetar» de la fábrica) marca los «presentes».
//     Positivo si Mistral lo marca. Todo lo que no es candidato es negativo en ambos sistemas.
//   - Verdad: etiquetas verificadas por humanos de Open Images V7 validación (1 = sí, 0 = no); el resto no puntúa.
// Imágenes sin personas anotadas; aun así se tapan personas antes de enviarlas. JPEG de 512 px, 8 por petición.
// Uso: node experiments/hibrido/evaluar.mjs <banco.json> <img-dir> <val-imagelabels.csv> <salida.json> [n]
import {chromium} from 'playwright';
import {readFileSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';

const [bancoPath, imgDir, labelsPath, out, nArg] = process.argv.slice(2);
const N = Number(nArg ?? 80);
const BAND = Number(process.env.BANDA ?? 1.5), MAXC = Number(process.env.MAXC ?? 10);
const banco = JSON.parse(readFileSync(bancoPath, 'utf8'));
const ids = banco.negativos.slice(0, N);
const want = new Set(ids);
const gt = new Map(); // id -> Map(mid -> 0|1)
for (const line of readFileSync(labelsPath, 'utf8').split('\n').slice(1)) {
  const [id, , mid, conf] = line.split(',');
  if (!want.has(id)) continue;
  if (!gt.has(id)) gt.set(id, new Map());
  gt.get(id).set(mid, Number(conf));
}
const token = readFileSync('local/t6/.fabrica_token', 'utf8').trim();
const log = [];
async function etiquetar(tarea, imagenes) {
  const res = await fetch('https://waywemumfoperzdxzmxm.supabase.co/functions/v1/axiom', {method: 'POST',
    headers: {'content-type': 'application/json', 'x-axiom-action': 'fabrica', 'x-axiom-fabrica': token},
    body: JSON.stringify({modo: 'etiquetar', modelo: 'mistral-large-4-0', tarea: JSON.stringify(tarea), imagenes})});
  const body = await res.json();
  log.push({status: res.status, coste: body.cost, uso: body.usage, gastado: body.spent});
  console.log('etiquetar', res.status, body.cost, JSON.stringify(body.usage));
  if (!res.ok) throw new Error(res.status + ' ' + body.error);
  return body.answer;
}

const browser = await chromium.launch({executablePath: process.env.AXIOM_CHROMIUM || undefined});
const page = await (await browser.newContext({serviceWorkers: 'block'})).newPage();
await page.route('**/banco/*.jpg', r => r.fulfill({body: readFileSync(join(imgDir, r.request().url().split('/').pop())), contentType: 'image/jpeg'}));
await page.goto('http://127.0.0.1:5173/');
const local = await page.evaluate(async ([ids, BAND, MAXC]) => {
  const exp = await import('/perception/experimental.ts');
  const {embedPrior} = await import('/perception/workers.ts');
  const vocabMod = await import('/perception/vocab.ts');
  const {anonymizeCanvas} = await import('/perception/people.ts');
  const {cleanJpegSegments} = await import('/intelligence/jpeg.ts');
  exp.setPriorEngine('precision', true);
  await exp.setPriorEnabled(true, exp.PUBLISHED_PRECISION);
  const head = await vocabMod.loadVocab(await (await fetch('models/cabezas/t6-vocab-siglip2-1.2.0.json')).json());
  const outp = [];
  for (const id of ids) {
    const img = new Image(); img.src = 'banco/' + id + '.jpg'; await img.decode();
    const c = document.createElement('canvas'); const s = Math.min(1, 512 / Math.max(img.width, img.height));
    c.width = Math.round(img.width * s); c.height = Math.round(img.height * s);
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
    const r = await embedPrior([await createImageBitmap(c)]);
    const vec = r.means[0]; let norm = 0; for (const v of vec) norm += v * v; norm = Math.sqrt(norm) || 1;
    const cand = [];
    for (let k = 0; k < head.concepts.length; k++) {
      let z = 0; const o = k * head.dimension;
      for (let i = 0; i < head.dimension; i++) z += head.weights[o + i] * vec[i];
      const logit = z / norm + head.bias[k];
      if (logit >= head.thresholds[k] - BAND) cand.push({mid: head.concepts[k].id, es: head.concepts[k].es, pos: logit >= head.thresholds[k], m: logit - head.thresholds[k]});
    }
    cand.sort((a, b) => b.m - a.m);
    const masked = await anonymizeCanvas(c);
    outp.push({id, cand: cand.slice(0, MAXC), jpeg: masked ? cleanJpegSegments(c.toDataURL('image/jpeg', 0.82)) : null,
      vocab: head.concepts.map(x => [x.id, x.es])[0] ? undefined : undefined});
  }
  return {items: outp, concepts: head.concepts.map(x => [x.id, x.es])};
}, [ids, BAND, MAXC]);
await browser.close();

// Controles al azar (semilla fija) para medir si Mistral marca cosas que no están.
let seed = 11; const rnd = () => (seed = (seed * 1103515245 + 12345) % 2147483648) / 2147483648;
const items = local.items.filter(x => x.jpeg);
const answers = new Map();
for (let k = 0; k < items.length; k += 8) {
  const lote = items.slice(k, k + 8);
  const tarea = {instrucciones: 'Para cada imagen, pon en «presentes» SOLO los candidatos de SU lista que se ven con claridad en la foto (aunque sean pequeños o estén al fondo). No pongas los que no se ven o de los que dudas. Usa los nombres exactamente como aparecen en la lista.', imagenes: []};
  lote.forEach((it, i) => {
    const ctrl = [0, 1].map(() => local.concepts[Math.floor(rnd() * local.concepts.length)]).filter(([mid]) => !it.cand.some(c => c.mid === mid));
    it.ctrl = ctrl.map(([mid, es]) => ({mid, es}));
    const lista = [...it.cand.map(c => c.es), ...it.ctrl.map(c => c.es)].sort(() => rnd() - 0.5);
    tarea.imagenes.push({indice: i, candidatos: lista});
  });
  const a = await etiquetar(tarea, lote.map(x => x.jpeg));
  for (const r of a.imagenes) if (lote[r.indice]) answers.set(lote[r.indice].id, {presentes: r.presentes, principal: r.principal, escena: r.escena, confianza: r.confianza});
}

// Puntuación sobre pares (imagen, concepto) con verdad verificada.
function score(pred) {
  let tp = 0, fp = 0, fn = 0, n = 0;
  for (const it of items) {
    const g = gt.get(it.id) ?? new Map();
    for (const [mid, conf] of g) {
      const yes = pred(it, mid); n++;
      if (yes && conf === 1) tp++; else if (yes && conf === 0) fp++; else if (!yes && conf === 1) fn++;
    }
  }
  const p = tp / (tp + fp || 1), r = tp / (tp + fn || 1);
  return {pares: n, tp, fp, fn, precision: +p.toFixed(3), recall: +r.toFixed(3), f1: +(2 * p * r / (p + r || 1)).toFixed(3)};
}
const t6 = (it, mid) => it.cand.some(c => c.mid === mid && c.pos);
const said = (it, mid) => { const a = answers.get(it.id); const c = [...it.cand, ...(it.ctrl ?? [])].find(x => x.mid === mid); return Boolean(a && c && a.presentes.includes(c.es)); };
const hibrido = (it, mid) => said(it, mid);
const union = (it, mid) => t6(it, mid) || said(it, mid);
const ctrlMarked = items.reduce((a, it) => a + (it.ctrl ?? []).filter(c => said(it, c.mid)).length, 0);
const ctrlTotal = items.reduce((a, it) => a + (it.ctrl ?? []).length, 0);
const res = {
  fecha: new Date().toISOString(), imagenes: items.length, banda_duda: BAND, max_candidatos: MAXC,
  banco: 'Open Images V7 validación sin personas anotadas; verdad = etiquetas verificadas por humanos',
  solo_t6: score(t6), hibrido_mistral_verifica: score(hibrido), union_t6_o_mistral: score(union),
  controles_marcados: `${ctrlMarked} de ${ctrlTotal}`,
  coste_microusd: log.reduce((a, x) => a + (x.coste ?? 0), 0), llamadas: log,
};
writeFileSync(out, JSON.stringify(res, null, 2));
console.log(JSON.stringify({...res, llamadas: undefined}, null, 2));
