/// <reference types="node" />
// Validación del laboratorio por simulación: la incertidumbre declarada debe ser honesta (cobertura ~95 % a 2σ)
// y el sistema debe abstenerse con datos inválidos.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {estimateMotion, planarCalibration, kalmanSmooth, reacquireTrack, toKmh, type Sample} from '../../src/lab/motion.ts';

function rng(seed: number) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; }; }
function gauss(r: () => number) { return Math.sqrt(-2 * Math.log(r() || 1e-12)) * Math.cos(2 * Math.PI * r()); }
const cal = {residual: 0, width: 0.6, height: 0.4};

test('cobertura de la incertidumbre: el valor real cae en ±2σ en torno al 95 % de los ensayos', () => {
  const r = rng(42);
  let inside = 0, valid = 0;
  for (let trial = 0; trial < 400; trial++) {
    const v = {x: 0.05 + r() * 0.4, y: (r() - 0.5) * 0.2};
    const noise = 0.002 + r() * 0.006;
    const pts: Sample[] = [];
    for (let k = 0; k < 30; k++) { const t = k / 15 + (r() - 0.5) * 0.01; pts.push({time: t, x: 0.05 + v.x * t + noise * gauss(r), y: 0.2 + v.y * t + noise * gauss(r)}); }
    const est = estimateMotion(pts, cal);
    if (!est.valid) continue;
    valid++;
    if (Math.abs(est.speed - Math.hypot(v.x, v.y)) <= 2 * est.sigma) inside++;
  }
  const coverage = inside / valid;
  assert.ok(valid > 380, 'casi todos los ensayos limpios son válidos: ' + valid);
  assert.ok(coverage > 0.9 && coverage < 0.995, 'cobertura ' + coverage.toFixed(3));
});

test('se abstiene con pocas muestras, huecos o detecciones erráticas', () => {
  const few = Array.from({length: 5}, (_, k) => ({time: k / 10, x: k / 100, y: 0}));
  assert.equal(estimateMotion(few, cal).valid, false);
  const gap = Array.from({length: 20}, (_, k) => ({time: k < 10 ? k / 15 : 2 + k / 15, x: k / 100, y: 0}));
  assert.equal(estimateMotion(gap, cal).valid, false);
  const r = rng(7);
  const jumpy = Array.from({length: 30}, (_, k) => ({time: k / 15, x: k / 150 + (k % 3 === 0 ? (r() - 0.5) * 0.3 : 0), y: (k % 4 === 0 ? (r() - 0.5) * 0.3 : 0)}));
  const res = estimateMotion(jumpy, cal);
  assert.equal(res.valid, false, 'trayectoria errática');
});

test('el suavizado de Kalman reduce el ruido de posición', () => {
  const r = rng(3);
  const pts = Array.from({length: 40}, (_, k) => ({time: k / 20, x: 0.2 * k / 20 + 0.01 * gauss(r), y: 0.01 * gauss(r)}));
  const {smoothed} = kalmanSmooth(pts, 0.01);
  const err = (arr: {time: number; x: number; y: number}[]) => Math.sqrt(arr.reduce((s, p) => s + (p.x - 0.2 * p.time) ** 2 + p.y ** 2, 0) / arr.length);
  assert.ok(err(smoothed) < err(pts) * 0.7, `${err(smoothed)} < ${err(pts)}`);
});

test('la calibración plana recupera medidas reales de una perspectiva', () => {
  // Rectángulo de 0,6 × 0,4 m visto en perspectiva (homografía conocida).
  const H = (x: number, y: number) => { const w = 1 + 0.3 * x / 0.6 + 0.1 * y / 0.4; return {x: (0.2 + 0.5 * x / 0.6 + 0.05 * y / 0.4) / w, y: (0.3 + 0.02 * x / 0.6 + 0.45 * y / 0.4) / w}; };
  const corners = [H(0, 0), H(0.6, 0), H(0.6, 0.4), H(0, 0.4)];
  const c = planarCalibration(corners, 0.6, 0.4, H(0.3, 0.2));
  assert.ok(c.residual < 1e-6);
  const p = c.rectify(H(0.45, 0.1));
  assert.ok(Math.abs(p.x - 0.45) < 1e-6 && Math.abs(p.y - 0.1) < 1e-6);
  assert.throws(() => planarCalibration(corners, 0.6, 0.4, H(0.4, 0.3)), /marca central/);
});

test('reacquireTrack conserva la pista directa, reengancha dentro del plano y rechaza objetos lejanos o fuera', () => {
  const inside = (p: {x: number; y: number}) => p.x >= 0.1 && p.x <= 0.9 && p.y >= 0.1 && p.y <= 0.9;
  const list = [
    {id: 2, label: 'cup', box: {x: 0.40, y: 0.40, w: 0.1, h: 0.1}}, // contacto (0.45, 0.50)
    {id: 3, label: 'bottle', box: {x: 0.42, y: 0.40, w: 0.1, h: 0.1}}, // contacto (0.47, 0.50)
    {id: 4, label: 'cup', box: {x: 0.85, y: 0.85, w: 0.2, h: 0.2}}, // contacto (0.95, 1.05) fuera del plano
  ];
  assert.equal(reacquireTrack(list, 3, {x: 0.45, y: 0.50}, 'cup', inside)?.id, 3, 'si existe el mismo ID, lo conserva');
  assert.equal(reacquireTrack(list, 99, {x: 0.46, y: 0.50}, 'cup', inside)?.id, 2, 'reengancha priorizando misma etiqueta cercana');
  assert.equal(reacquireTrack(list, 99, {x: 0.15, y: 0.15}, 'cup', inside), null, 'no salta a un objeto lejano');
  assert.equal(reacquireTrack([list[2]!], 99, {x: 0.89, y: 0.89}, 'cup', inside), null, 'ignora pistas fuera del plano calibrado');
  assert.ok(Math.abs(toKmh(1) - 3.6) < 1e-9);
});
