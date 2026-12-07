/// <reference types="node" />
// Pruebas de calidad visual: supresión de etiquetas absurdas («gato» en sombras) y detección de recortes planos.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {filterDetectionLabel, measureVisualStructure, isBlankOrShadow} from '../../src/perception/quality.ts';

test('filterDetectionLabel bloquea animales alucinados en sombras y detecciones débiles, pero permite detecciones sólidas', () => {
  assert.equal(filterDetectionLabel('cat', 0.35), null, 'sombra etiquetada como gato con 0,35 se descarta');
  assert.equal(filterDetectionLabel('cat', 0.65), null, 'gato con confianza media sigue bloqueado');
  assert.equal(filterDetectionLabel('cat', 0.82), 'gato', 'gato con confianza muy alta sí se muestra');
  assert.equal(filterDetectionLabel('dog', 0.55), null);
  assert.equal(filterDetectionLabel('cup', 0.45), null, 'detección débil no se muestra como etiqueta cruda');
  assert.equal(filterDetectionLabel('cup', 0.65), 'taza', 'objeto cotidiano con confianza suficiente sí se traduce');
  assert.equal(filterDetectionLabel('person', 0.99), null, 'personas siempre excluidas');
});

test('isBlankOrShadow distingue sombras/paredes lisas frente a objetos con contraste real', () => {
  const w = 32, h = 32;
  // Pared oscura uniforme
  const flat = new Uint8ClampedArray(w * h * 4);
  for (let i = 0; i < w * h; i++) { flat[i * 4] = 28; flat[i * 4 + 1] = 27; flat[i * 4 + 2] = 25; flat[i * 4 + 3] = 255; }
  assert.equal(isBlankOrShadow(measureVisualStructure(flat, w, h)), true);

  // Sombra suave (gradiente sin bordes nítidos)
  const shadow = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const v = Math.round(25 + (x / w) * 35);
      const i = (y * w + x) * 4;
      shadow[i] = v; shadow[i + 1] = v; shadow[i + 2] = v; shadow[i + 3] = 255;
    }
  }
  assert.equal(isBlankOrShadow(measureVisualStructure(shadow, w, h)), true);

  // Objeto con contraste y bordes reales (patrón nítido)
  const obj = new Uint8ClampedArray(w * h * 4);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const inside = x >= 8 && x <= 24 && y >= 6 && y <= 26;
      const v = inside ? ((x + y) % 4 < 2 ? 220 : 120) : 35;
      const i = (y * w + x) * 4;
      obj[i] = v; obj[i + 1] = v; obj[i + 2] = v; obj[i + 3] = 255;
    }
  }
  assert.equal(isBlankOrShadow(measureVisualStructure(obj, w, h)), false);
});
