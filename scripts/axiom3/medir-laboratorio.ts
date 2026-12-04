// Mide el laboratorio actual de la app (src/lab/motion.ts) frente a las simulaciones con verdad de referencia de P-S1.
// Uso: node --experimental-strip-types --no-warnings scripts/axiom3/medir-laboratorio.ts
// La marca central se simula proyectando el centro verdadero con el mismo ruido que las esquinas (semilla fija).
import {readFileSync, readdirSync} from 'node:fs';
import {estimateMotion, planarCalibration, type Sample} from '../../src/lab/motion.ts';
const dir = new URL('../../fabrica/simulaciones/casos/', import.meta.url).pathname;
const proj = (H: number[], x: number, y: number) => { const z = H[6]! * x + H[7]! * y + H[8]!; return {x: (H[0]! * x + H[1]! * y + H[2]!) / z, y: (H[3]! * x + H[4]! * y + H[5]!) / z}; };
function rng(seed: number) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; }; }
const r = rng(1); const gauss = () => Math.sqrt(-2 * Math.log(r() || 1e-12)) * Math.cos(2 * Math.PI * r());
const res: Record<string, {n: number; valid: number; inside: number; relerr: number[]; calfail: number; noscale: number; reasons: Record<string, number>}> = {};
for (const f of readdirSync(dir).sort()) {
  const d = JSON.parse(readFileSync(dir + f, 'utf8'));
  const m = res[d.modelo] ??= {n: 0, valid: 0, inside: 0, relerr: [], calfail: 0, noscale: 0, reasons: {}};
  m.n++;
  const pk = d.camara.plano_conocido;
  if (!pk) { m.noscale++; continue; }
  const H = d.camara.homografia_plano_a_imagen as number[];
  const c0 = proj(H, pk.ancho_m / 2, pk.alto_m / 2), sc = d.ruido?.sigma_esquinas_px ?? 0;
  let cal;
  try { cal = planarCalibration(pk.esquinas_px.map(([x, y]: number[]) => ({x, y})), pk.ancho_m, pk.alto_m, {x: c0.x + sc * gauss(), y: c0.y + sc * gauss()}); }
  catch (e) { m.calfail++; m.reasons['cal: ' + (e as Error).message] = (m.reasons['cal: ' + (e as Error).message] ?? 0) + 1; continue; }
  const pts: Sample[] = d.observaciones.map((o: any) => ({time: o.t_s, ...cal.rectify({x: o.x_px, y: o.y_px})}));
  const est = estimateMotion(pts, cal);
  if (!est.valid) { m.reasons[est.reason.slice(0, 50)] = (m.reasons[est.reason.slice(0, 50)] ?? 0) + 1; continue; }
  m.valid++;
  // verdad: velocidad media por mínimos cuadrados sobre la trayectoria verdadera (misma magnitud que estima la app)
  const T = d.verdad.trayectoria_m; const t0 = T.reduce((s: number, p: any) => s + p.t_s, 0) / T.length;
  const stt = T.reduce((s: number, p: any) => s + (p.t_s - t0) ** 2, 0);
  const vx = T.reduce((s: number, p: any) => s + (p.t_s - t0) * p.x_m, 0) / stt, vy = T.reduce((s: number, p: any) => s + (p.t_s - t0) * p.y_m, 0) / stt;
  const truth = Math.hypot(vx, vy);
  if (Math.abs(est.speed - truth) <= 2 * est.sigma) m.inside++;
  m.relerr.push(Math.abs(est.speed - truth) / Math.max(truth, 0.05));
}
for (const [k, m] of Object.entries(res)) {
  const e = m.relerr.sort((a, b) => a - b);
  console.log(k, JSON.stringify({n: m.n, sin_escala: m.noscale, cal_falla: m.calfail, validas: m.valid, cobertura2s: m.valid ? +(m.inside / m.valid).toFixed(3) : null, err_rel_mediana: e.length ? +e[Math.floor(e.length / 2)]!.toFixed(3) : null, err_rel_p90: e.length ? +e[Math.floor(e.length * 0.9)]!.toFixed(3) : null, abstenciones: m.reasons}));
}
