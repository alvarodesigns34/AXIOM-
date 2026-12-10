const RAIZ = new URL('../../', import.meta.url).pathname;
import {readFileSync} from 'node:fs';
import {estimateGlobalShift, isCameraMotion} from '../../src/perception/egomotion.ts';
import {frameChangeScore, frameShakeScore} from '../../src/lab/physics.ts';
const casos = JSON.parse(readFileSync(RAIZ + 'local/movimiento/' + (process.argv[2] ?? 'casos_ego') + '.json', 'utf8'));
const res: Record<string, {n: number; viejo: number; nuevo: number}> = {};
let errDir = 0, nDir = 0, errores: number[] = [];
let tp = [0, 0], fp = [0, 0], fn = [0, 0];
for (const c of casos) {
  const a16 = Float32Array.from(c.a16), b16 = Float32Array.from(c.b16);
  const viejo = frameChangeScore(a16, b16) >= 0.22 && frameShakeScore(a16, b16) >= 0.68;
  const s = estimateGlobalShift({w: 48, h: 36, data: Float32Array.from(c.a48)}, {w: 48, h: 36, data: Float32Array.from(c.b48)});
  const nuevo = isCameraMotion(s, 48, 36);
  const real = c.tipo === 'paneo';
  [viejo, nuevo].forEach((p, k) => { if (p && real) tp[k]++; else if (p && !real) fp[k]++; else if (!p && real) fn[k]++; });
  const r = (res[c.tipo] ??= {n: 0, viejo: 0, nuevo: 0}); r.n++; r.viejo += +viejo; r.nuevo += +nuevo;
  if (real && nuevo) { nDir++; const e = Math.hypot(s.dx - c.verdad[0], s.dy - c.verdad[1]); errores.push(e); }
}
errores.sort((a, b) => a - b);
console.log('detección de «la cámara se movió» por tipo de caso (fracción):');
for (const [t, r] of Object.entries(res)) console.log(`  ${t.padEnd(7)} n=${r.n}  anterior ${(r.viejo / r.n).toFixed(3)}  nuevo ${(r.nuevo / r.n).toFixed(3)}`);
for (const [k, nombre] of [[0, 'anterior'], [1, 'nuevo']] as const) {
  const p = tp[k] / Math.max(1, tp[k] + fp[k]), rc = tp[k] / Math.max(1, tp[k] + fn[k]);
  console.log(`${nombre}: precisión ${p.toFixed(3)} · recall ${rc.toFixed(3)} · F1 ${(2 * p * rc / Math.max(1e-9, p + rc)).toFixed(3)}`);
}
console.log(`error del desplazamiento estimado (paneos detectados, fracción de imagen): mediana ${errores[Math.floor(errores.length / 2)]?.toFixed(4)} · p90 ${errores[Math.floor(errores.length * 0.9)]?.toFixed(4)} (n=${nDir})`);
