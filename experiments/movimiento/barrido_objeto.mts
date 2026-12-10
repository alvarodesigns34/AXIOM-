// Barrido: objetos de varios tamaños y contrastes que se desplazan sobre un fondo quieto con textura; cuenta los
// falsos paneos. Uso: node --experimental-strip-types experiments/movimiento/barrido_objeto.mts
import {estimateGlobalShift, isCameraMotion, type LumaGrid} from '../../src/perception/egomotion.ts';
function mundo(semilla: number) {
  let s = semilla;
  const rnd = () => ((s = (s * 1103515245 + 12345) % 2147483648) / 2147483648);
  const ondas = Array.from({length: 9}, () => ({fx: 0.05 + rnd() * 0.35, fy: 0.05 + rnd() * 0.35, f: rnd() * 6.28, a: 12 + rnd() * 20}));
  return (x: number, y: number) => 120 + ondas.reduce((t, o) => t + o.a * Math.sin(o.fx * x + o.fy * y + o.f), 0);
}
let fp = 0, tot = 0;
for (let seed = 1; seed <= 30; seed++) for (const size of [10, 14, 18, 22]) for (const amp of [0.5, 1, 2]) {
  const f = mundo(seed);
  const marco = (ox: number): LumaGrid => {
    const data = new Float32Array(48 * 36);
    for (let y = 0; y < 36; y++) for (let x = 0; x < 48; x++) data[y * 48 + x] = f(x, y);
    const g = mundo(seed + 100);
    for (let y = 6; y < 6 + size * 0.75; y++) for (let x = 8 + ox; x < 8 + size + ox; x++) data[y * 48 + x] = 120 + amp * (g(x - ox, y) - 120);
    return {w: 48, h: 36, data};
  };
  const s = estimateGlobalShift(marco(0), marco(3));
  tot++; if (isCameraMotion(s, 48, 36)) fp++;
}
console.log('falsos paneos', fp, 'de', tot);
