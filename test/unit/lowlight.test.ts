/// <reference types="node" />
// Percepción con poca luz: detección de escena oscura, realce con LUT, balance de farolas, ruido y estabilidad.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {measureLuma, isLowLight, planEnhancement, applyEnhancement, LowLightStabilizer, normalizeLumaGrid, denoise3x3} from '../../src/perception/lowlight.ts';
import {measureVisualStructure, isBlankOrShadow} from '../../src/perception/quality.ts';

/** Escena sintética: fondo, objeto con bordes y textura, iluminación escalada, tinte de farola y ruido. */
function scene(w: number, h: number, light: number, tint: [number, number, number] = [1, 1, 1], noise = 0, seed = 7) {
  let s = seed;
  const rand = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff - 0.5; };
  const px = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const inObj = x > w * 0.3 && x < w * 0.7 && y > h * 0.3 && y < h * 0.7;
      const stripe = inObj && Math.floor(x / 4) % 2 === 0;
      const base: [number, number, number] = inObj ? (stripe ? [200, 60, 50] : [230, 220, 200]) : [120, 125, 130];
      const i = (y * w + x) * 4;
      for (let c = 0; c < 3; c++) px[i + c] = base[c]! * light * tint[c]! + noise * rand() * 2;
      px[i + 3] = 255;
    }
  }
  return px;
}

test('distingue una escena de día de una de noche', () => {
  const day = measureLuma(scene(64, 48, 1), 64, 48);
  const night = measureLuma(scene(64, 48, 0.16), 64, 48);
  assert.equal(isLowLight(day), false, `día con media ${day.mean.toFixed(0)}`);
  assert.equal(isLowLight(night), true, `noche con media ${night.mean.toFixed(0)}`);
  assert.equal(planEnhancement(day).active, false, 'de día no se toca la imagen');
});

test('el realce devuelve a una escena nocturna la luminancia y el contraste de día y deja de parecer «sombra»', () => {
  const w = 64, h = 48;
  const night = scene(w, h, 0.15, [1, 1, 1], 2);
  const before = measureVisualStructure(night, w, h);
  assert.equal(isBlankOrShadow(before), true, 'sin realce el recorte nocturno se descarta como sombra');
  const plan = planEnhancement(measureLuma(night, w, h));
  assert.equal(plan.active, true);
  applyEnhancement(night, w, h, plan);
  const after = measureVisualStructure(night, w, h);
  const day = measureVisualStructure(scene(w, h, 1), w, h);
  assert.equal(isBlankOrShadow(after), false, 'tras el realce hay estructura reconocible');
  assert.ok(after.lumaMean > 85 && after.lumaMean < 190, `media realzada ${after.lumaMean.toFixed(0)}`);
  assert.ok(after.edgeMean > day.edgeMean * 0.55, `bordes ${after.edgeMean.toFixed(1)} frente a ${day.edgeMean.toFixed(1)} de día`);
});

test('compensa el naranja de las farolas de sodio sin inventar color', () => {
  const w = 48, h = 36;
  const sodium = scene(w, h, 0.22, [1.25, 0.82, 0.42]);
  const s = measureLuma(sodium, w, h);
  assert.ok(s.r > s.b * 2, 'la escena de farola es muy naranja');
  const plan = planEnhancement(s);
  applyEnhancement(sodium, w, h, plan);
  const after = measureLuma(sodium, w, h);
  assert.ok(after.r / after.b < (s.r / s.b) * 0.6, `cociente R/B ${(s.r / s.b).toFixed(2)} → ${(after.r / after.b).toFixed(2)}`);
  for (const g of plan.wb) assert.ok(g >= 0.65 && g <= 1.8, 'ganancias de balance acotadas');
});

test('la ganancia está limitada: una imagen casi negra no se convierte en ruido amplificado sin control', () => {
  const plan = planEnhancement({mean: 3, p01: 0, p50: 2, p99: 9, r: 3, g: 3, b: 3, darkFraction: 1});
  assert.equal(plan.active, true);
  assert.ok(plan.gain <= 4.5, `ganancia ${plan.gain}`);
  assert.equal(plan.denoise, true, 'con ganancia alta se activa la reducción de ruido');
});

test('la reducción de ruido atenúa el grano y conserva los bordes', () => {
  const w = 40, h = 30;
  const noisy = scene(w, h, 0.5, [1, 1, 1], 10, 3);
  const clean = scene(w, h, 0.5);
  const err = (a: Uint8ClampedArray) => { let e = 0; for (let i = 0; i < a.length; i += 4) e += Math.abs(a[i]! - clean[i]!); return e / (a.length / 4); };
  const before = err(noisy);
  denoise3x3(noisy, w, h);
  assert.ok(err(noisy) < before * 0.8, `error ${before.toFixed(2)} → ${err(noisy).toFixed(2)}`);
  assert.ok(measureVisualStructure(noisy, w, h).edgeMean > measureVisualStructure(clean, w, h).edgeMean * 0.6, 'bordes conservados');
});

test('en vídeo el plan es estable entre fotogramas (sin parpadeo)', () => {
  const st = new LowLightStabilizer(0.25);
  const gains: number[] = [];
  for (let i = 0; i < 12; i++) {
    const light = i % 2 ? 0.14 : 0.2; // la farola parpadea
    gains.push(st.update(measureLuma(scene(32, 24, light), 32, 24)).gain);
  }
  const tail = gains.slice(-6);
  assert.ok(Math.max(...tail) - Math.min(...tail) < 0.35, `ganancias ${tail.map(g => g.toFixed(2)).join(', ')}`);
});

test('normalizeLumaGrid escala el movimiento nocturno a rango de día y no toca rejillas bien iluminadas', () => {
  const day = new Float32Array(32 * 24).map((_, i) => 60 + (i % 32) * 5);
  assert.equal(normalizeLumaGrid(day).grid, day, 'de día devuelve la misma rejilla');
  const night = new Float32Array(32 * 24).map((_, i) => 8 + (i % 32) * 1.2);
  const {grid, gain} = normalizeLumaGrid(night);
  assert.ok(gain > 1.5, `ganancia ${gain}`);
  const range = Math.max(...grid) - Math.min(...grid);
  assert.ok(range > 80, `rango normalizado ${range.toFixed(0)}`);
});
