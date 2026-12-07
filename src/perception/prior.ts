// Conocimiento previo de categorías (AXIOM 3.0, objetivo T1). Módulo puro: todavía no está conectado a la interfaz.
// Aplica una cabeza con el contrato coordinacion/contratos/cabeza.schema.json sobre el CLS del extractor de
// producción, con la misma semántica que la referencia fabrica/comun/cabeza.py (paridad en
// test/fixtures/cabeza-paridad.json). Reglas de integración (docs/axiom3/integracion.md):
//   - solo funciona con el ajuste «Modelos experimentales» activado, desactivado por defecto;
//   - su respuesta es una hipótesis («parece una taza»), nunca un reconocimiento;
//   - lo que el usuario ha enseñado o confirmado siempre tiene prioridad;
//   - nunca guarda nada en la memoria sin la confirmación del usuario.

export const HEAD_FORMAT = 'axiom3-cabeza-1';

export interface HeadFile {
  formato: string;
  id: string;
  version: string;
  espacio: string;
  extractor: string;
  taxonomia: string;
  tipo: 'prototipos' | 'lineal';
  dimension: number;
  clases: string[];
  centrado?: string;
  pesos: {codificacion: 'base64-float32-le'; forma: [number, number]; datos: string; sha256: string};
  sesgo?: string;
  umbral: number | null;
  calibracion: {tipo: 'sigmoide_top1'; a: number; b: number};
  procedencia: {ficha: string; receta: string; commit: string; resultado?: string; decision?: string};
}

export interface PriorHead {
  id: string;
  version: string;
  espacio: string;
  classes: string[];
  dimension: number;
  weights: Float32Array;
  bias: Float32Array;
  center: Float32Array | null;
  threshold: number | null;
  a: number;
  b: number;
}

export interface PriorSuggestion {
  /** Clase sugerida, o null si la cabeza se abstiene. */
  classId: string | null;
  /** Clase con la puntuación máxima, aunque se abstenga (solo para diagnóstico). */
  best: string;
  score: number;
  /** Probabilidad calibrada de que la clase máxima sea correcta (sigmoide de desarrollo, no una garantía). */
  confidence: number;
  /** Margen entre la mejor puntuación y la segunda mejor clase. */
  margin?: number;
}

function decodeLE(text: string): Float32Array {
  const binary = atob(text);
  if (binary.length % 4) throw new Error('Vector dañado.');
  const view = new DataView(new ArrayBuffer(binary.length));
  for (let i = 0; i < binary.length; i++) view.setUint8(i, binary.charCodeAt(i));
  const out = new Float32Array(binary.length / 4);
  for (let i = 0; i < out.length; i++) out[i] = view.getFloat32(i * 4, true);
  return out;
}

function leBytes(v: Float32Array): Uint8Array {
  const view = new DataView(new ArrayBuffer(v.length * 4));
  v.forEach((x, i) => view.setFloat32(i * 4, x, true));
  return new Uint8Array(view.buffer);
}

async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes as Uint8Array<ArrayBuffer>));
  return Array.from(digest, b => b.toString(16).padStart(2, '0')).join('');
}

/** Comprueba formato, espacio, integridad (SHA-256) y coherencia de formas. Lanza un error si algo no cuadra. */
export async function loadHead(file: HeadFile, expected: {espacio: string; taxonomia?: string}): Promise<PriorHead> {
  if (file.formato !== HEAD_FORMAT) throw new Error('Formato de cabeza desconocido.');
  if (file.espacio !== expected.espacio) throw new Error(`La cabeza es del espacio ${file.espacio}, no de ${expected.espacio}.`);
  if (expected.taxonomia && file.taxonomia !== expected.taxonomia) throw new Error('Versión de taxonomía distinta.');
  const weights = decodeLE(file.pesos.datos);
  if ((await sha256Hex(leBytes(weights))) !== file.pesos.sha256) throw new Error('Los pesos de la cabeza están dañados.');
  const [c, d] = file.pesos.forma;
  if (weights.length !== c * d || c !== file.clases.length || d !== file.dimension) throw new Error('Forma de pesos incoherente.');
  const bias = file.tipo === 'lineal' ? decodeLE(file.sesgo ?? '') : new Float32Array(c);
  if (bias.length !== c) throw new Error('Sesgo incoherente.');
  const center = file.centrado ? decodeLE(file.centrado) : null;
  if (center && center.length !== d) throw new Error('Centrado incoherente.');
  if (![...weights, ...bias].every(Number.isFinite)) throw new Error('Pesos no finitos.');
  return {id: file.id, version: file.version, espacio: file.espacio, classes: file.clases, dimension: d, weights, bias,
    center, threshold: file.umbral, a: file.calibracion.a, b: file.calibracion.b};
}

function l2(v: ArrayLike<number>): Float64Array {
  let n = 0;
  for (let i = 0; i < v.length; i++) n += v[i]! * v[i]!;
  n = Math.sqrt(n);
  const out = new Float64Array(v.length);
  for (let i = 0; i < v.length; i++) out[i] = n > 0 ? v[i]! / n : v[i]!;
  return out;
}

/** Puntúa un vector crudo. Se abstiene en classId si no hay umbral o la mejor puntuación no lo alcanza. */
export function suggest(head: PriorHead, cls: ArrayLike<number>): PriorSuggestion {
  if (cls.length !== head.dimension) throw new Error('Dimensión del vector distinta de la de la cabeza.');
  let x = l2(cls);
  if (head.center) x = l2(x.map((v, i) => v - head.center![i]!));
  let best = 0, bestScore = -Infinity, secondScore = -Infinity;
  for (let c = 0; c < head.classes.length; c++) {
    let s = head.bias[c]!;
    const row = c * head.dimension;
    for (let i = 0; i < head.dimension; i++) s += head.weights[row + i]! * x[i]!;
    if (s > bestScore) { secondScore = bestScore; bestScore = s; best = c; } // la primera clase gana en un empate, como numpy.argmax
    else if (s > secondScore) { secondScore = s; }
  }
  const z = Math.max(-40, Math.min(40, head.a + head.b * bestScore));
  const abstain = head.threshold === null || bestScore < head.threshold;
  const margin = Number.isFinite(secondScore) ? bestScore - secondScore : 0;
  return {classId: abstain ? null : head.classes[best]!, best: head.classes[best]!, score: bestScore, confidence: 1 / (1 + Math.exp(-z)), margin};
}

export interface UserRecognition {
  /** Concepto enseñado por el usuario reconocido en esta región, o null si el reconocedor se abstuvo. */
  conceptId: string | null;
}

/**
 * Decide si se muestra la hipótesis del conocimiento previo. Lo enseñado por el usuario siempre gana, y sin el
 * ajuste activo no se muestra nada. Devuelve el texto de la hipótesis o null.
 */
export function priorHint(enabled: boolean, user: UserRecognition, prior: PriorSuggestion | null,
  label: (classId: string) => string): string | null {
  if (!enabled || !prior || prior.classId === null || user.conceptId !== null) return null;
  return `parece ${label(prior.classId)}`;
}

export interface PriorDisplay {
  tier: 'strong' | 'soft';
  classId: string;
  name: string;
  text: string;
  confidence: number;
}

/**
 * Presentación en dos niveles honestos:
 * - strong: supera el umbral estricto calibrado (precisión alta).
 * - soft: por debajo del umbral estricto, pero con probabilidad calibrada >= 0,68 y margen claro (>= 0,8).
 * Lo enseñado por el usuario siempre tiene prioridad absoluta.
 */
export function priorDisplay(
  enabled: boolean,
  user: UserRecognition,
  prior: PriorSuggestion | null,
  label: (classId: string) => string,
  options?: {softConfidence?: number; softMargin?: number},
): PriorDisplay | null {
  if (!enabled || !prior || user.conceptId !== null) return null;
  if (prior.classId !== null) {
    const name = label(prior.classId);
    return {tier: 'strong', classId: prior.classId, name, text: `Parece ${name}`, confidence: prior.confidence};
  }
  const minConf = options?.softConfidence ?? 0.68;
  const minMargin = options?.softMargin ?? 0.8;
  if ((prior.confidence >= minConf && (prior.margin ?? 0) >= minMargin) || (prior.score >= -0.4 && (prior.margin ?? 0) >= Math.max(2.0, minMargin + 1.0))) {
    const name = label(prior.best);
    return {tier: 'soft', classId: prior.best, name, text: `¿${name}?`, confidence: prior.confidence};
  }
  return null;
}
