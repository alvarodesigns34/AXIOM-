const RAIZ = new URL('../../', import.meta.url).pathname;
// Analiza los 24 vídeos deterministas con analyzeImportedVideo del servidor indicado y puntúa contra la verdad.
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const require = createRequire(new URL('../../package.json', import.meta.url).pathname);
const {chromium} = require('playwright');
const puerto = process.argv[2];
const dir = RAIZ + 'local/movimiento/videos/';
const verdad = JSON.parse(readFileSync(dir + 'verdad.json', 'utf8'));
const b = await chromium.launch({executablePath: '/usr/bin/google-chrome'});
const p = await b.newPage();
await p.goto(`http://127.0.0.1:${puerto}/`);
await p.waitForTimeout(1500);
const filas = [];
for (const [nombre, {esc}] of Object.entries(verdad)) {
  const b64 = readFileSync(dir + nombre + '.webm').toString('base64');
  const r = await p.evaluate(async ({b64, esc}) => {
    const W = 480, H = 360;
    const cam = t => esc === 'paneo_y_objeto' ? (t < 3 ? t * 140 : 420) : esc === 'fija' ? 0 : t * 80;
    const obj = t => esc === 'paneo_y_objeto' ? (t >= 3 ? {x: 420 + 40 + (t - 3) * 120, y: 150} : null) : esc === 'fija' ? {x: 40 + t * 65, y: 150} : {x: 300 + t * 60, y: 150};
    const bytes = Uint8Array.from(atob(b64), ch => ch.charCodeAt(0));
    const v = await import('/intelligence/video.ts');
    const ses = await v.analyzeImportedVideo(new File([bytes], 'x.webm', {type: 'video/webm'}), {sceneTag: 'bench', method: 'observe', fps: 6});
    const verdadEsc = t => { const o = obj(t); return o ? {x: (o.x + 28 - cam(0)) / W, y: (o.y + 28) / H} : null; };
    const verdadImg = t => { const o = obj(t); return o ? {x: (o.x + 28 - cam(t)) / W, y: (o.y + 28) / H} : null; };
    const cerca = (q, f) => { const vv = f(q.t); return !!vv && Math.hypot(q.x - vv.x, q.y - vv.y) < 0.12; };
    let con = 0, cub = 0;
    for (let t = 0.25; t < 5.8; t += 1 / 6) {
      if (!verdadEsc(t)) continue; con++;
      if (ses.trajectories.some(tr => tr.points.some(q => Math.abs(q.t - t) < 0.09 && (cerca({...q, t}, verdadEsc) || cerca({...q, t}, verdadImg))))) cub++;
    }
    const real = tr => tr.points.filter(q => cerca(q, verdadEsc) || cerca(q, verdadImg)).length >= tr.points.length / 2;
    const esp = ses.trajectories.filter(tr => !real(tr));
    // ¿La trayectoria real está en coordenadas de escena? Error medio frente a la verdad de escena en las pistas reales.
    const reales = ses.trajectories.filter(real).flatMap(tr => tr.points);
    const errEsc = reales.length ? reales.reduce((a, q) => { const vv = verdadEsc(q.t); return a + (vv ? Math.hypot(q.x - vv.x, q.y - vv.y) : 0); }, 0) / reales.length : null;
    return {espurias: esp.length, segundos_espurios: esp.reduce((a, tr) => a + tr.endSec - tr.startSec, 0), cobertura: cub / Math.max(1, con),
      eventos_zona: ses.events.filter(e => /zone|line/.test(e.kind)).length, eventos_camara: ses.events.filter(e => e.kind === 'camera_moved').length,
      cambios_escena: ses.events.filter(e => e.kind === 'scene_change').length, error_escena: errEsc};
  }, {b64, esc});
  filas.push({nombre, esc, ...r});
}
const media = (xs) => xs.reduce((a, x) => a + x, 0) / xs.length;
const salida = {};
for (const esc of ['paneo_y_objeto', 'fija', 'paneo_con_objeto']) {
  const f = filas.filter(x => x.esc === esc);
  salida[esc] = Object.fromEntries(['espurias', 'segundos_espurios', 'cobertura', 'eventos_zona', 'eventos_camara', 'cambios_escena', 'error_escena']
    .map(k => [k, Number(media(f.map(x => x[k] ?? 0)).toFixed(3))]));
}
console.log(JSON.stringify({puerto, por_escenario: salida, filas}));
await b.close();
