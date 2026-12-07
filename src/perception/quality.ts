// Filtros de calidad visual y supresión de etiquetas absurdas en sombras o zonas planas.
// Puro (sin DOM obligatorio): medible y verificable con pruebas unitarias.
import {spanishLabel} from './labels.ts';

/** Clases COCO de animales que EfficientDet-Lite0 alucina con frecuencia en sombras, ropa oscura o cojines. */
const SHADOW_PRONE_CLASSES = new Set([
  'cat', 'dog', 'bird', 'bear', 'horse', 'sheep', 'cow', 'elephant', 'zebra', 'giraffe',
]);

export interface VisualStructure {
  lumaMean: number;
  lumaStd: number;
  edgeMean: number;
}

/**
 * Filtra la etiqueta cruda de EfficientDet-Lite0 antes de mostrarla al usuario.
 * La caja sigue sirviendo para localizar o seguir el objeto, pero una detección débil o una clase propensa a
 * alucinarse en sombras (como «cat» -> «gato») no se muestra como etiqueta salvo confianza alta.
 */
export function filterDetectionLabel(rawLabel: string, score: number): string | null {
  const clean = rawLabel.trim().toLowerCase();
  if (!clean || clean === 'person') return null;
  if (SHADOW_PRONE_CLASSES.has(clean)) {
    return score >= 0.78 ? spanishLabel(clean) : null;
  }
  return score >= 0.58 ? spanishLabel(clean) : null;
}

/** Mide contraste global (desviación de luminancia) y densidad media de bordes sobre píxeles RGBA. */
export function measureVisualStructure(rgba: Uint8ClampedArray, width: number, height: number): VisualStructure {
  const n = width * height;
  if (n <= 0 || rgba.length < n * 4) return {lumaMean: 0, lumaStd: 0, edgeMean: 0};
  const luma = new Float32Array(n);
  let sum = 0;
  for (let i = 0; i < n; i++) {
    const y = 0.299 * rgba[i * 4]! + 0.587 * rgba[i * 4 + 1]! + 0.114 * rgba[i * 4 + 2]!;
    luma[i] = y;
    sum += y;
  }
  const lumaMean = sum / n;
  let variance = 0;
  for (let i = 0; i < n; i++) {
    const d = luma[i]! - lumaMean;
    variance += d * d;
  }
  const lumaStd = Math.sqrt(variance / n);
  let edgeSum = 0;
  let edgeCount = 0;
  for (let y = 0; y < height - 1; y++) {
    const row = y * width;
    for (let x = 0; x < width - 1; x++) {
      const c = luma[row + x]!;
      edgeSum += Math.abs(c - luma[row + x + 1]!) + Math.abs(c - luma[row + width + x]!);
      edgeCount += 2;
    }
  }
  return {lumaMean, lumaStd, edgeMean: edgeCount > 0 ? edgeSum / edgeCount : 0};
}

/** True si el recorte es una pared lisa, una sombra suave o una zona casi sin textura donde no conviene etiquetar. */
export function isBlankOrShadow(stats: VisualStructure): boolean {
  if (stats.edgeMean < 3.2) return true;
  if (stats.lumaStd < 13 && stats.edgeMean < 5.5) return true;
  if (stats.lumaMean < 24 && stats.edgeMean < 6.5) return true;
  return false;
}

let probeCanvas: HTMLCanvasElement | null = null;

/** Comprueba en < 0,2 ms (32×32) si un recorte de cámara contiene estructura visual real o es una sombra/superficie plana. */
export function cropHasStructure(canvas: HTMLCanvasElement): boolean {
  if (typeof document === 'undefined') return true;
  probeCanvas ??= document.createElement('canvas');
  probeCanvas.width = 32;
  probeCanvas.height = 32;
  const ctx = probeCanvas.getContext('2d', {willReadFrequently: true});
  if (!ctx) return true;
  ctx.drawImage(canvas, 0, 0, 32, 32);
  const {data} = ctx.getImageData(0, 0, 32, 32);
  return !isBlankOrShadow(measureVisualStructure(data, 32, 32));
}
