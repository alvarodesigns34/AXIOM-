// Selección de vistas durante la enseñanza por cámara. Se procesa cada fotograma en el dispositivo y solo se
// conservan las vistas que aportan: nítidas, no redundantes y, a ser posible, de perspectivas nuevas.
// Puro (sin DOM): la interfaz le pasa vector, nitidez e histograma del borde del recorte.
import {dot, normalize, type Vec} from './vec.ts';

export interface Candidate {vector: Vec; sharpness: number; /** Histograma de color del borde del recorte (fondo), normalizado. */ border?: number[]}
export type Verdict = 'accepted' | 'blurry' | 'redundant' | 'full';

export const captureTuning = {
  /** Igual que la memoria: por encima, la vista aporta casi lo mismo. */
  redundantAbove: 0.93,
  /** Por debajo de esta similitud con todo lo elegido, es una perspectiva nueva. */
  novelBelow: 0.82,
  /** Borrosa: nitidez por debajo de esta fracción de la mediana de la sesión. */
  blurRatio: 0.45,
  target: 8,
  max: 14,
  /** Si las últimas N candidatas fueron redundantes, girar más no está aportando. */
  stallAfter: 6,
  /** Fondo casi idéntico en todas las vistas (intersección de histogramas). */
  sameBackgroundAbove: 0.85
};

export class CaptureSelector {
  readonly chosen: (Candidate & {index: number; novel: boolean})[] = [];
  blurry = 0;
  redundant = 0;
  seen = 0;
  private sharpHistory: number[] = [];
  private streak = 0;

  private readonly existing: Vec[];
  readonly tuning: typeof captureTuning;
  constructor(existing: Vec[] = [], tuning = captureTuning) { this.existing = existing; this.tuning = tuning; }

  consider(c: Candidate): {verdict: Verdict; novel: boolean; similarity: number} {
    this.seen++;
    this.sharpHistory.push(c.sharpness);
    const median = [...this.sharpHistory].sort((a, b) => a - b)[Math.floor(this.sharpHistory.length / 2)]!;
    if (this.sharpHistory.length >= 3 && c.sharpness < median * this.tuning.blurRatio) { this.blurry++; this.streak++; return {verdict: 'blurry', novel: false, similarity: 0}; }
    if (this.chosen.length >= this.tuning.max) return {verdict: 'full', novel: false, similarity: 0};
    const v = normalize(c.vector);
    const pool = [...this.existing.map(normalize), ...this.chosen.map(x => normalize(x.vector))];
    const similarity = pool.reduce((m, o) => Math.max(m, dot(v, o)), -1);
    if (similarity >= this.tuning.redundantAbove) { this.redundant++; this.streak++; return {verdict: 'redundant', novel: false, similarity}; }
    const novel = pool.length > 0 && similarity < this.tuning.novelBelow;
    this.chosen.push({...c, index: this.seen, novel});
    this.streak = 0;
    return {verdict: 'accepted', novel, similarity};
  }

  /** Similitud media entre pares de lo elegido (más baja = más variedad). */
  diversity(): number | null {
    const vs = this.chosen.map(x => normalize(x.vector));
    if (vs.length < 2) return null;
    let s = 0, n = 0;
    for (let i = 0; i < vs.length; i++) for (let j = i + 1; j < vs.length; j++) { s += dot(vs[i]!, vs[j]!); n++; }
    return s / n;
  }

  /** ¿Todas las vistas comparten el mismo fondo? Riesgo de que el modelo aprenda el fondo en lugar del objeto. */
  sameBackground(): boolean {
    const hs = this.chosen.map(x => x.border).filter((h): h is number[] => Array.isArray(h));
    if (hs.length < 4) return false;
    let min = 1;
    for (let i = 1; i < hs.length; i++) min = Math.min(min, intersection(hs[0]!, hs[i]!));
    return min >= this.tuning.sameBackgroundAbove;
  }

  status() {
    const novel = this.chosen.filter(x => x.novel).length;
    const diversity = this.diversity();
    const stalled = this.streak >= this.tuning.stallAfter;
    const enough = this.chosen.length >= this.tuning.max || (this.chosen.length >= this.tuning.target && (stalled || novel >= 2));
    const advice: string[] = [];
    if (this.blurry >= 3 && this.blurry > this.chosen.length / 2) advice.push('Muchas imágenes salen movidas: gira más despacio o con más luz.');
    if (stalled && !enough) advice.push('Las últimas vistas se parecen a las que ya tengo: gíralo, inclínalo o cambia la distancia.');
    if (diversity !== null && diversity > 0.85 && this.chosen.length >= 4) advice.push('Las vistas son muy parecidas entre sí: muéstrale otras caras del objeto.');
    if (this.sameBackground()) advice.push('Todas las vistas tienen el mismo fondo: AXIOM podría aprender el fondo. Cámbialo de sitio o repítelo en otro lugar.');
    if (enough) advice.push('Suficiente para esta sesión. Para que sea fiable, repítelo otro día o con otra luz.');
    return {chosen: this.chosen.length, novel, blurry: this.blurry, redundant: this.redundant, seen: this.seen, diversity, stalled, enough, advice};
  }
}

function intersection(a: number[], b: number[]) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += Math.min(a[i]!, b[i] ?? 0);
  return s;
}

/** Histograma de color (4×4×4) del anillo exterior de un recorte RGBA: aproxima el fondo. */
export function borderHistogram(rgba: Uint8ClampedArray, size: number, ring = 0.15): number[] {
  const bins = new Array<number>(64).fill(0);
  const edge = Math.max(1, Math.round(size * ring));
  let n = 0;
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    if (x >= edge && x < size - edge && y >= edge && y < size - edge) continue;
    const i = (y * size + x) * 4;
    bins[(rgba[i]! >> 6) * 16 + (rgba[i + 1]! >> 6) * 4 + (rgba[i + 2]! >> 6)]!++;
    n++;
  }
  return bins.map(b => b / Math.max(1, n));
}
