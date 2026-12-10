/// <reference types="node" />
// Movimiento global de la cámara: traslaciones conocidas sobre texturas sintéticas reproducibles.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {CameraTrack, describeCameraMotion, estimateGlobalShift, isCameraMotion, shiftGrid, type LumaGrid} from '../../src/perception/egomotion.ts';

/** Textura suave reproducible (suma de senos con fases de una semilla) muestreada en una ventana de un mundo mayor. */
function mundo(semilla: number) {
  let s = semilla;
  const rnd = () => ((s = (s * 1103515245 + 12345) % 2147483648) / 2147483648);
  const ondas = Array.from({length: 9}, () => ({fx: 0.05 + rnd() * 0.35, fy: 0.05 + rnd() * 0.35, f: rnd() * 6.28, a: 12 + rnd() * 20}));
  return (x: number, y: number) => 120 + ondas.reduce((t, o) => t + o.a * Math.sin(o.fx * x + o.fy * y + o.f), 0);
}

function ventana(f: (x: number, y: number) => number, ox: number, oy: number, w = 48, h = 36, luz = 0): LumaGrid {
  const data = new Float32Array(w * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) data[y * w + x] = f(x + ox, y + oy) + luz;
  return {w, h, data};
}

test('egomovimiento: recupera paneos conocidos en ambos ejes', () => {
  const f = mundo(7);
  for (const [cx, cy] of [[3, 0], [-5, 0], [0, 4], [6, -3], [-8, 5]] as const) {
    // La cámara se desplaza (cx, cy) celdas: el contenido se desplaza (-cx, -cy).
    const s = estimateGlobalShift(ventana(f, 0, 0), ventana(f, cx, cy));
    assert.ok(Math.abs(s.dx * 48 + cx) < 0.51 && Math.abs(s.dy * 36 + cy) < 0.51, `esperado ${-cx},${-cy}; obtenido ${s.dx * 48},${s.dy * 36}`);
    assert.ok(isCameraMotion(s, 48, 36), `confianza ${s.confidence}`);
  }
});

test('egomovimiento: un cambio de luz global no es movimiento', () => {
  const f = mundo(11);
  const s = estimateGlobalShift(ventana(f, 0, 0), ventana(f, 0, 0, 48, 36, 40));
  assert.equal(isCameraMotion(s, 48, 36), false);
  assert.equal(s.dx, 0);
  assert.equal(s.dy, 0);
});

test('egomovimiento: un objeto que se mueve con la cámara quieta no se toma por paneo', () => {
  const f = mundo(3);
  const a = ventana(f, 0, 0), b = ventana(f, 0, 0);
  // Un bloque brillante de 8×8 cambia de sitio (≈ 4 % de la imagen).
  for (let y = 10; y < 18; y++) for (let x = 6; x < 14; x++) a.data[y * 48 + x] = 250;
  for (let y = 10; y < 18; y++) for (let x = 20; x < 28; x++) b.data[y * 48 + x] = 250;
  const s = estimateGlobalShift(a, b);
  assert.equal(isCameraMotion(s, 48, 36), false, `dx ${s.dx * 48}, conf ${s.confidence}`);
});

test('egomovimiento: un cambio de escena sin moverse no se explica con una traslación', () => {
  const s = estimateGlobalShift(ventana(mundo(1), 0, 0), ventana(mundo(2), 0, 0));
  assert.equal(isCameraMotion(s, 48, 36), false, `conf ${s.confidence}`);
});

test('egomovimiento: una imagen uniforme no da medida', () => {
  const plano = {w: 48, h: 36, data: new Float32Array(48 * 36).fill(90)};
  const s = estimateGlobalShift(plano, {...plano, data: new Float32Array(48 * 36).fill(95)});
  assert.equal(s.confidence, 0);
});

test('egomovimiento: un objeto quieto en la escena conserva sus coordenadas al panear', () => {
  const f = mundo(5);
  const cam = new CameraTrack();
  // Un punto fijo del mundo en x = 30 celdas; la cámara avanza 2 celdas por fotograma.
  const xs: number[] = [];
  for (let k = 0; k < 6; k++) {
    cam.push(ventana(f, 2 * k, 0));
    const enImagen = (30 - 2 * k) / 48;
    xs.push(cam.toScene(enImagen, 0.5).x);
  }
  const deriva = Math.max(...xs) - Math.min(...xs);
  assert.ok(deriva < 0.02, `deriva en la escena ${deriva}`);
  assert.equal(cam.compensated, 5);
  assert.equal(describeCameraMotion({dx: -0.05, dy: 0}), 'paneo a la derecha');
});

test('egomovimiento: el fondo desplazado con la cámara coincide con el fotograma nuevo', () => {
  const f = mundo(9);
  const fondo = ventana(f, 0, 0), actual = ventana(f, 4, -2);
  const s = estimateGlobalShift(fondo, actual);
  const movido = shiftGrid(fondo.data, actual.data, 48, 36, Math.round(s.dx * 48), Math.round(s.dy * 36));
  let antes = 0, despues = 0;
  for (let i = 0; i < movido.length; i++) { antes += Math.abs(fondo.data[i]! - actual.data[i]!); despues += Math.abs(movido[i]! - actual.data[i]!); }
  assert.ok(despues / movido.length < 0.5, `error tras desplazar ${despues / movido.length}`);
  assert.ok(antes / movido.length > 5, `error sin desplazar ${antes / movido.length}`);
});

test('egomovimiento: un objeto muy contrastado sobre un fondo quieto con textura no es un paneo', () => {
  // Objeto del tamaño de un bloque, mucho más contrastado que el fondo: el fondo quieto contradice el desplazamiento.
  const f = mundo(5);
  const marco = (ox: number): LumaGrid => {
    const g = ventana(f, 0, 0);
    for (let y = 12; y < 24; y++) for (let x = 18 + ox; x < 32 + ox; x++) g.data[y * 48 + x] = (x - ox) % 4 < 2 ? 240 : 20;
    return g;
  };
  const s = estimateGlobalShift(marco(0), marco(3));
  assert.equal(isCameraMotion(s, 48, 36), false, `respaldo neto ${s.spread}, confianza ${s.confidence}`);
});

test('egomovimiento: límite conocido, con fondo totalmente liso un objeto aislado se lee como paneo', () => {
  // Sin ningún bloque que contradiga, imagen y paneo son indistinguibles: se documenta, no se oculta.
  const marco = (ox: number): LumaGrid => {
    const data = new Float32Array(48 * 36).fill(110);
    for (let y = 13; y < 20; y++) for (let x = 6 + ox; x < 15 + ox; x++) data[y * 48 + x] = 225;
    return {w: 48, h: 36, data};
  };
  const s = estimateGlobalShift(marco(0), marco(2));
  assert.ok((s.spread ?? 0) > 0);
});

test('egomovimiento: un paneo sobre textura suave (cielo, desenfoque) sí se reconoce', () => {
  // Gradiente lento con ondulación débil: |gradiente| < 4 niveles por celda en casi todo el encuadre.
  const suave = (x: number, y: number) => 90 + x * 1.2 + y * 0.8 + 3 * Math.sin(x * 0.35) * Math.cos(y * 0.3);
  const s = estimateGlobalShift(ventana(suave, 0, 0), ventana(suave, 3, 0));
  assert.ok(isCameraMotion(s, 48, 36), `respaldo ${s.spread}, confianza ${s.confidence}, alineamiento ${s.alignment}`);
});
