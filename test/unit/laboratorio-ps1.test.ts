/// <reference types="node" />
// P-I1: el laboratorio de la app, a través de src/lab/medida.ts, frente a los casos P-S1 con verdad de referencia.
// Los toques se simulan dos veces por esquina, con error de toque conocido. La regla debe mantener honestas las cifras
// mostradas y no dar nunca una cifra métrica sin escala.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync} from 'node:fs';
import {calibrarConToques, medir} from '../../src/lab/medida.ts';

const dir = new URL('../../fabrica/simulaciones/casos/', import.meta.url);
const casos = readdirSync(dir).sort().map(f => JSON.parse(readFileSync(new URL(f, dir), 'utf8')));
function rng(seed: number) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; }; }
function verdad(c: any) {
  const v = c.verdad.trayectoria_m, m = v.reduce((s: number, p: any) => s + p.t_s, 0) / v.length;
  const d = v.reduce((s: number, p: any) => s + (p.t_s - m) ** 2, 0);
  return Math.hypot(...['x_m', 'y_m'].map(k => v.reduce((s: number, p: any) => s + p[k] * (p.t_s - m), 0) / d));
}

function ensayo(sigmaToque: number) {
  const r = rng(20261204), g = () => Math.sqrt(-2 * Math.log(r() || 1e-12)) * Math.cos(2 * Math.PI * r());
  let mostradas = 0, dentro = 0, fugas = 0, repetir = 0; const err: number[] = [];
  for (const c of casos) {
    const obs = c.observaciones.map((o: any) => ({t: o.t_s, x: o.x_px, y: o.y_px}));
    const pk = c.camara.plano_conocido;
    if (!pk) { if (medir(null, obs).tipo === 'cifra') fugas++; continue; }
    if (!['mru', 'mrua', 'proyectil'].includes(c.modelo)) continue;
    const esquinas = pk.esquinas_px.map(([x, y]: [number, number]) => [0, 1].map(() => ({x: x + sigmaToque * g(), y: y + sigmaToque * g()})));
    const cal = calibrarConToques(esquinas, pk.ancho_m, pk.alto_m);
    if (!cal.ok) { repetir++; continue; }
    const m = medir(cal.cal, obs);
    if (m.tipo !== 'cifra') continue;
    const v = verdad(c); mostradas++;
    if (v >= m.ic95[0] && v <= m.ic95[1]) dentro++;
    err.push(Math.abs(m.valor - v) / Math.max(v, 0.05));
  }
  err.sort((a, b) => a - b);
  return {mostradas, cobertura: dentro / mostradas, p90: err[Math.floor(err.length * 0.9)]!, fugas, repetir};
}

test('sin escala: nunca hay cifra métrica', () => {
  assert.equal(ensayo(1).fugas, 0);
});

for (const s of [1, 2]) test(`toques con σ = ${s} px: las cifras mostradas son honestas`, () => {
  const r = ensayo(s);
  assert.ok(r.mostradas >= 30, 'cifras mostradas: ' + r.mostradas);
  assert.ok(r.cobertura >= 0.9, 'cobertura de lo mostrado ' + r.cobertura.toFixed(3));
  assert.ok(r.p90 <= 0.12, 'p90 del error mostrado ' + r.p90.toFixed(3));
});

test('toques inconsistentes: se pide repetir la calibración', () => {
  const pts = [[100, 100], [500, 100], [500, 400], [100, 400]].map(([x, y]) => [{x: x!, y: y!}, {x: x! + 12, y: y! - 9}]);
  const r = calibrarConToques(pts, 0.297, 0.21);
  assert.equal(r.ok, false);
  const una = calibrarConToques([[{x: 1, y: 1}], [{x: 2, y: 1}], [{x: 2, y: 2}], [{x: 1, y: 2}]], 0.297, 0.21);
  assert.equal(una.ok, false, 'un solo toque por esquina no basta');
});
