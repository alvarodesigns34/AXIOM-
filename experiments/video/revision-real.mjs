// Prueba REAL con Mistral Large 4 (vía la ruta de la fábrica, con su tope propio) de la revisión temporal exhaustiva
// frente al método anterior (3 hojas de contacto elegidas por la app + un único informe), sobre un vídeo con verdad
// conocida. Las imágenes se generan en el navegador con el código real de la app (servidor de desarrollo de Vite),
// con las personas tapadas; las llamadas salen desde Node con el token de la fábrica (fuera de git).
//
// Uso: node experiments/video/revision-real.mjs <video.mp4> <verdad.json> <salida-dir>   (Vite dev en 127.0.0.1:5173)
import {chromium} from 'playwright';
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import {join} from 'node:path';

const [videoPath, verdadPath, outDir] = process.argv.slice(2);
const verdad = JSON.parse(readFileSync(verdadPath, 'utf8'));
mkdirSync(outDir, {recursive: true});
const token = readFileSync('local/t6/.fabrica_token', 'utf8').trim();
const URL = 'https://waywemumfoperzdxzmxm.supabase.co/functions/v1/axiom';
const log = [];

async function fabrica(modo, pregunta, contexto, imagenes) {
  const t0 = Date.now();
  const res = await fetch(URL, {method: 'POST', headers: {'content-type': 'application/json', 'x-axiom-action': 'fabrica', 'x-axiom-fabrica': token},
    body: JSON.stringify({modo, modelo: 'mistral-large-4-0', tarea: {pregunta, contexto}, imagenes})});
  const body = await res.json();
  log.push({modo, status: res.status, coste: body.cost, uso: body.usage, ms: Date.now() - t0, gastado: body.spent, tope: body.cap, error: body.error});
  console.log(modo, res.status, 'coste', body.cost, 'uso', JSON.stringify(body.usage), 'ms', Date.now() - t0);
  if (!res.ok) throw new Error(`${res.status} ${body.error} ${JSON.stringify(body.diagnosis ?? '').slice(0, 300)}`);
  return body;
}

const browser = await chromium.launch({executablePath: process.env.AXIOM_CHROMIUM || undefined});
const page = await (await browser.newContext({viewport: {width: 1280, height: 900}})).newPage();
page.on('pageerror', e => console.log('pageerror', e.message));
await page.exposeFunction('axiomFabrica', (modo, pregunta, contexto, imagenes) => fabrica(modo, pregunta, contexto, imagenes));
await page.exposeFunction('axiomGuardar', (nombre, dataUrl) => { writeFileSync(join(outDir, nombre), Buffer.from(dataUrl.split(',')[1], 'base64')); });
await page.goto('http://127.0.0.1:5173/');
await page.getByRole('button', {name: /^Investigar/}).first().click();
const dlg = page.getByRole('dialog', {name: 'Investigar'});
const [chooser] = await Promise.all([page.waitForEvent('filechooser'), dlg.getByRole('button', {name: /Importar vídeo/}).first().click()]);
await chooser.setFiles(videoPath);
for (let i = 0; ; i++) {
  const ok = await page.evaluate(async () => (await import('/intelligence/store.ts')).liveSessions.value.some(s => s.videoName));
  if (ok) break;
  if (i > 300) throw new Error('El vídeo no se importó');
  await page.waitForTimeout(2000);
}
console.log('vídeo importado');

const out = await page.evaluate(async () => {
  const store = await import('/intelligence/store.ts');
  const vs = await import('/intelligence/videoscan.ts');
  const rv = await import('/intelligence/review.ts');
  let session = store.liveSessions.value.find(s => s.videoName);
  session = await vs.ensureVideoScan(session);
  const fab = (modo, q, c, imgs) => window.axiomFabrica(modo, q, c, imgs);
  // A) Método anterior: 3 hojas de contacto elegidas por la app (eventos, picos y uniforme) + un informe.
  const sheetsOld = await vs.buildContactSheets(session, {scan: session.videoScan, sheets: 3});
  for (const [i, s] of sheetsOld.entries()) await window.axiomGuardar(`antes-hoja-${i + 1}.jpg`, s.dataUrl);
  const brf = await import('/intelligence/briefing.ts');
  const callerOld = async (q, c, imgs) => { const r = await fab('informe', q, c, imgs); return {answer: r.answer, cost: r.cost, model: r.model, cached: r.cached}; };
  const old = await brf.generateFrontierBriefing({sessions: [session], sources: [], rules: [], hypotheses: [], focusSessionId: session.id,
    contactSheets: sheetsOld.map(s => s.dataUrl)}, callerOld);
  // B) Revisión temporal exhaustiva por tramos con memoria, segunda pasada y síntesis.
  const state = rv.planReview(session.durationSec, session.videoScan?.samples ?? []);
  let n = 0;
  await rv.runReview(session, state, {
    sheets: async (s, times) => {
      const sh = await vs.buildContactSheets(s, {times, cols: 4, rows: 3, sheets: 4});
      for (const x of sh) await window.axiomGuardar(`tramo-hoja-${++n}.jpg`, x.dataUrl);
      return sh;
    },
    call: async (q, c, imgs) => { const r = await fab('revision', q, c, imgs); return {answer: r.answer, cost: r.cost}; },
    save: async () => {},
  });
  const synth = await brf.generateFrontierBriefing({sessions: [session], sources: [], rules: [], hypotheses: [], focusSessionId: session.id,
    includeKeyframes: false, review: state}, callerOld);
  return {
    old: {imagesFrames: sheetsOld.reduce((a, s) => a + s.times.length, 0), times: sheetsOld.flatMap(s => s.times), briefing: old},
    review: {state, coverage: rv.coverageOf(state), missed: rv.missedByLocal(state), briefing: synth},
    scan: {samples: session.videoScan?.samples.length, people: session.videoScan?.samples.filter(s => s.people).length},
  };
});
await browser.close();

// Puntuación contra la verdad. Un corte cuenta como detectado si hay una observación/cambio/capítulo a ±2,5 s.
const near = (ts, t, tol = 2.5) => ts.some(x => Number.isFinite(x) && Math.abs(x - t) <= tol);
const num = v => (v === '' || v === undefined || v === null ? NaN : Number(v));
function score(times, catFirst, catLast, textAll) {
  const cuts = verdad.cortes_s.map(t => ({t, ok: near(times, t)}));
  const cat = /gato|felino/i.test(textAll);
  return {
    cortes_detectados: cuts.filter(c => c.ok).length, cortes_total: cuts.length, cortes: cuts,
    gato_mencionado: cat,
    gato_aparicion_ok: Number.isFinite(catFirst) && Math.abs(catFirst - verdad.objeto_insertado.aparece_s) <= 2.5,
    gato_desaparicion_ok: Number.isFinite(catLast) && Math.abs(catLast - verdad.objeto_insertado.desaparece_s) <= 2.5,
    repeticion_detectada: /(mism[oa]|vuelve|regres|repit|inicial|de nuevo|otra vez)/i.test(textAll.slice(textAll.search(/7[5-9]|8\d/) >= 0 ? 0 : 0)),
  };
}
const b = out.old.briefing;
const oldTimes = [...(b.chapters ?? []).flatMap(c => [c.startSec, c.endSec]), ...(b.timelineHighlights ?? []).map(h => h.atSec), ...(b.visualObservations ?? []).map(v => v.atSec), ...(b.claims ?? []).flatMap(c => [c.startSec, c.endSec])];
const oldCat = (b.objectInventory ?? []).find(o => /gato|felino/i.test(o.name));
const oldText = JSON.stringify(b);
const st = out.review.state;
const rvTimes = st.batches.flatMap(x => [...(x.result?.observations ?? []).flatMap(o => [num(o.start_sec)]), ...(x.result?.changes ?? []).map(c => num(c.at_sec))]);
const rvCatObjs = st.batches.flatMap(x => x.result?.objects ?? []).filter(o => /gato|felino/i.test(o.name));
const rvCatFirst = Math.min(...rvCatObjs.map(o => num(o.first_sec)).filter(Number.isFinite));
const rvCatLast = Math.max(...rvCatObjs.map(o => num(o.last_sec)).filter(Number.isFinite));
const rvText = JSON.stringify(st.batches.map(x => x.result)) + JSON.stringify(out.review.briefing);
// Cobertura del método anterior con la misma definición (±1 s alrededor de cada fotograma enviado).
const oldCov = (() => { const r = 1, d = verdad.duracion_s; const iv = out.old.times.map(t => [Math.max(0, t - r), Math.min(d, t + r)]).sort((x, y) => x[0] - y[0]);
  let tot = 0, end = 0; for (const [a, c] of iv) { if (c > end) { tot += c - Math.max(a, end); end = c; } } return Number((tot / d).toFixed(3)); })();
const resultado = {
  fecha: new Date().toISOString(),
  video: 'Montaje de 90 s con 6 fotos reales de la validación de Open Images (paneo lento), cortes a 15/30/45/60/75 s, gato superpuesto 50–56 s, la última escena repite la primera. NO es una grabación real de cámara.',
  modelo: 'mistral-large-4-0 (ruta de la fábrica; mismos prompts y esquemas que la app)',
  antes: {metodo: '3 hojas de contacto (app) + 1 informe', fotogramas: out.old.imagesFrames, cobertura_1s: oldCov, coste: b.costMicroUsd,
    puntuacion: score(oldTimes, num(oldCat?.firstSec), num(oldCat?.lastSec), oldText)},
  despues: {metodo: 'revisión por tramos con memoria + 2.ª pasada + síntesis', cobertura: out.review.coverage,
    coste_revision: out.review.coverage.costMicroUsd, coste_sintesis: out.review.briefing.costMicroUsd,
    tramos: st.batches.length, segunda_pasada: st.batches.filter(x => x.pass).length,
    no_detectado_localmente: out.review.missed.map(m => m.name),
    puntuacion: score(rvTimes, rvCatFirst, rvCatLast, rvText)},
  escaneo_local: out.scan,
  llamadas: log,
};
writeFileSync(join(outDir, 'resultado.json'), JSON.stringify(resultado, null, 2));
writeFileSync(join(outDir, 'detalle.json'), JSON.stringify({antes: b, revision: st, sintesis: out.review.briefing}, null, 2));
console.log(JSON.stringify({antes: resultado.antes, despues: {...resultado.despues, cobertura: {...resultado.despues.cobertura, reviewedIntervals: undefined}}}, null, 2));
