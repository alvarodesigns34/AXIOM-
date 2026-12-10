// Presencia humana genérica y anónima (mandato §5.2).
// Lo único que sale del detector son cajas efímeras de la categoría «persona». Aquí se reducen de inmediato a cifras
// agregadas (cuántas, qué fracción de la imagen ocupan y en qué tercio están) y se descartan las cajas.
// Prohibido por diseño: reconocimiento facial, identificación, reidentificación, atributos (edad, género, etnia,
// emociones), trayectorias individuales y seguimiento persistente. Ninguna función de este módulo asigna identificadores.
import type {Box} from '../core/types.ts';

export interface PeopleFrame {
  /** Personas visibles en el fotograma (estimación del detector local). */
  count: number;
  /** Fracción de la imagen ocupada por personas (0–1), con solapes contados una sola vez de forma aproximada. */
  coverage: number;
  /** Personas por tercio horizontal: izquierda, centro, derecha. */
  thirds: [number, number, number];
}

/** Agrega las cajas de un fotograma. Las cajas no se devuelven ni se guardan. */
export function aggregatePeople(all: {box: Box; score?: number}[], minScore = 0.4): PeopleFrame {
  // Para contar se exige más confianza que para tapar (la anonimización usa todas las cajas, ante la duda se tapa).
  const boxes = all.filter(b => (b.score ?? 1) >= minScore);
  const thirds: [number, number, number] = [0, 0, 0];
  let area = 0;
  for (const {box} of boxes) {
    const cx = Math.min(0.999, Math.max(0, box.x + box.w / 2));
    thirds[Math.floor(cx * 3) as 0 | 1 | 2]++;
    area += Math.max(0, Math.min(1, box.w)) * Math.max(0, Math.min(1, box.h));
  }
  return {count: boxes.length, coverage: Number(Math.min(1, area).toFixed(3)), thirds};
}

/** Tramo agregado de presencia humana: nunca contiene posiciones ni identidades. */
export interface PeopleBucket {
  startSec: number;
  endSec: number;
  /** Fotogramas analizados en el tramo. */
  frames: number;
  /** Fotogramas con al menos una persona. */
  framesWithPeople: number;
  /** Media y máximo de personas visibles a la vez. */
  mean: number;
  max: number;
  /** Ocupación media de la imagen por personas (0–1): densidad agregada. */
  density: number;
  /** Suma de personas por tercio horizontal (izquierda, centro, derecha) en el tramo. */
  thirds: [number, number, number];
}

/** Acumulador por tramos de duración fija (por defecto 5 s). */
export class PeopleSeries {
  readonly bucketSec: number;
  private buckets: PeopleBucket[] = [];
  constructor(bucketSec = 5) { this.bucketSec = bucketSec; }

  add(tSec: number, frame: PeopleFrame) {
    const start = Math.floor(Math.max(0, tSec) / this.bucketSec) * this.bucketSec;
    let b = this.buckets.at(-1);
    if (!b || b.startSec !== start) {
      b = {startSec: start, endSec: start + this.bucketSec, frames: 0, framesWithPeople: 0, mean: 0, max: 0, density: 0, thirds: [0, 0, 0]};
      this.buckets.push(b);
    }
    const n = b.frames + 1;
    b.mean = Number(((b.mean * b.frames + frame.count) / n).toFixed(2));
    b.density = Number(((b.density * b.frames + frame.coverage) / n).toFixed(3));
    b.max = Math.max(b.max, frame.count);
    if (frame.count > 0) b.framesWithPeople++;
    for (let i = 0; i < 3; i++) b.thirds[i]! += frame.thirds[i]!;
    b.frames = n;
  }

  toJSON(): PeopleBucket[] { return this.buckets.map(b => ({...b, thirds: [...b.thirds] as [number, number, number]})); }
  reset() { this.buckets = []; }
}

export interface PeopleSummary {
  /** Fracción de tramos con presencia humana. */
  presence: number;
  peakCount: number;
  peakAtSec: number | null;
  meanCount: number;
  /** Cambio de la media entre el primer y el último tercio de la grabación (personas); null si es demasiado corta. */
  trend: number | null;
  /** Tercio horizontal con más presencia acumulada, o null si no hubo personas. */
  busiestThird: 'izquierda' | 'centro' | 'derecha' | null;
  buckets: number;
}

/** Resumen honesto de la serie: sin personas individuales, solo estadísticas del conjunto. */
export function summarizePeople(buckets: PeopleBucket[]): PeopleSummary {
  const valid = buckets.filter(b => b.frames > 0);
  if (!valid.length) return {presence: 0, peakCount: 0, peakAtSec: null, meanCount: 0, trend: null, busiestThird: null, buckets: 0};
  const peak = valid.reduce((a, b) => (b.max > a.max ? b : a));
  const frames = valid.reduce((a, b) => a + b.frames, 0);
  const meanCount = valid.reduce((a, b) => a + b.mean * b.frames, 0) / frames;
  let trend: number | null = null;
  if (valid.length >= 3) {
    const k = Math.max(1, Math.floor(valid.length / 3));
    const avg = (xs: PeopleBucket[]) => xs.reduce((a, b) => a + b.mean, 0) / xs.length;
    trend = Number((avg(valid.slice(-k)) - avg(valid.slice(0, k))).toFixed(2));
  }
  const thirds = valid.reduce((acc, b) => acc.map((v, i) => v + b.thirds[i]!) as [number, number, number], [0, 0, 0] as [number, number, number]);
  const top = Math.max(...thirds);
  return {
    presence: Number((valid.filter(b => b.framesWithPeople > 0).length / valid.length).toFixed(2)),
    peakCount: peak.max,
    peakAtSec: peak.max > 0 ? peak.startSec : null,
    meanCount: Number(meanCount.toFixed(2)),
    trend,
    busiestThird: top > 0 ? (['izquierda', 'centro', 'derecha'] as const)[thirds.indexOf(top)]! : null,
    buckets: valid.length,
  };
}

/**
 * Anonimiza un lienzo en el sitio: tapa cada persona con un bloque opaco (margen del 12 %) del color medio del borde,
 * de modo que no quedan rostro, ropa ni silueta reconocibles, pero el modelo remoto sabe que ahí había una persona.
 * Devuelve cuántas regiones tapó. Se aplica a toda imagen que salga hacia Mistral.
 */
export function maskPeople(canvas: HTMLCanvasElement, boxes: {box: Box}[], margin = 0.12): number {
  const ctx = canvas.getContext('2d');
  if (!ctx || !boxes.length) return 0;
  const W = canvas.width, H = canvas.height;
  for (const {box} of boxes) {
    const mx = box.w * margin, my = box.h * margin;
    const x = Math.max(0, Math.floor((box.x - mx) * W)), y = Math.max(0, Math.floor((box.y - my) * H));
    const w = Math.min(W - x, Math.ceil((box.w + 2 * mx) * W)), h = Math.min(H - y, Math.ceil((box.h + 2 * my) * H));
    if (w <= 0 || h <= 0) continue;
    ctx.fillStyle = '#5b6470';
    ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = '#e8ecf1';
    ctx.lineWidth = Math.max(1, Math.round(Math.min(w, h) / 40));
    ctx.strokeRect(x + 0.5, y + 0.5, w - 1, h - 1);
  }
  return boxes.length;
}

/** Detecta y tapa personas en un lienzo antes de enviarlo fuera. Si el detector falla, devuelve null: no se envía. */
export async function anonymizeCanvas(canvas: HTMLCanvasElement): Promise<{masked: number} | null> {
  try {
    const {detectPeopleDense} = await import('./workers.ts');
    // Detección densa (completo + 2×2 mosaicos, umbral 0,15): ante la duda se tapa. Medido en Open Images validación:
    // 91 % de las personas quedan tapadas al 90 % o más (95 % de las grandes); experiments/resultados/personas-*.json.
    const people = await detectPeopleDense(await createImageBitmap(canvas));
    return {masked: maskPeople(canvas, people)};
  } catch {
    return null;
  }
}
