// Vocabulario abierto (formato axiom3-cabeza-2, coordinacion/contratos/cabeza-vocab.schema.json): más de mil conceptos
// cotidianos sobre el pooler de SigLIP 2. Es multietiqueta: devuelve todos los conceptos que superan su umbral propio
// (calibrado para una precisión objetivo en validación), no una sola clase. Módulo puro y sin estado global.
// Reglas: solo con el motor de alta precisión; es una hipótesis («también veo…»); lo enseñado por el usuario gana; nunca
// guarda nada en la memoria.

export const VOCAB_FORMAT = 'axiom3-cabeza-2';

export interface VocabConcept {id: string; es: string; tipo: string; grupo: string}
export interface VocabFile {
  formato: string; id: string; version: string; espacio: string; extractor: string; tipo: 'multietiqueta'; dimension: number;
  conceptos: VocabConcept[];
  pesos: {codificacion: 'base64-float16-le' | 'base64-float32-le'; forma: [number, number]; datos: string; sha256: string};
  sesgo: string; umbrales: string;
  procedencia: {receta: string; commit: string; datos: string};
  metricas: Record<string, unknown>;
}
export interface VocabHead {
  id: string; version: string; dimension: number; concepts: VocabConcept[];
  weights: Float32Array; bias: Float32Array; thresholds: Float32Array;
}
export interface VocabTag {id: string; name: string; grupo: string; p: number; logit: number}

function bytesOf(text: string): Uint8Array {
  const binary = atob(text);
  const out = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) out[i] = binary.charCodeAt(i);
  return out;
}

/** IEEE 754 de media precisión (little-endian) a float32. */
export function halfToFloat(h: number): number {
  const s = h & 0x8000 ? -1 : 1, e = (h >> 10) & 0x1f, f = h & 0x3ff;
  if (e === 0) return s * f * 2 ** -24;
  if (e === 31) return f ? NaN : s * Infinity;
  return s * (1 + f / 1024) * 2 ** (e - 15);
}

function decode(bytes: Uint8Array, codificacion: string): Float32Array {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  if (codificacion === 'base64-float16-le') {
    if (bytes.length % 2) throw new Error('Pesos dañados.');
    const out = new Float32Array(bytes.length / 2);
    for (let i = 0; i < out.length; i++) out[i] = halfToFloat(view.getUint16(i * 2, true));
    return out;
  }
  if (bytes.length % 4) throw new Error('Pesos dañados.');
  const out = new Float32Array(bytes.length / 4);
  for (let i = 0; i < out.length; i++) out[i] = view.getFloat32(i * 4, true);
  return out;
}

async function sha256Hex(bytes: Uint8Array): Promise<string> {
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes as Uint8Array<ArrayBuffer>));
  return Array.from(digest, b => b.toString(16).padStart(2, '0')).join('');
}

/** Valida formato, espacio, integridad (SHA-256) y formas. Una cabeza dañada no se usa: lanza un error. */
export async function loadVocab(file: VocabFile): Promise<VocabHead> {
  if (file.formato !== VOCAB_FORMAT) throw new Error('Formato de vocabulario desconocido.');
  if (file.espacio !== 'siglip2-b16-q4-pooler-v1') throw new Error('El vocabulario no es del espacio de SigLIP 2.');
  const [rows, dim] = file.pesos.forma;
  if (rows !== file.conceptos.length || dim !== file.dimension) throw new Error('Formas incoherentes en el vocabulario.');
  const raw = bytesOf(file.pesos.datos);
  if ((await sha256Hex(raw)) !== file.pesos.sha256) throw new Error('El vocabulario no supera la comprobación de integridad.');
  const weights = decode(raw, file.pesos.codificacion);
  const bias = decode(bytesOf(file.sesgo), 'base64-float32-le');
  const thresholds = decode(bytesOf(file.umbrales), 'base64-float32-le');
  if (weights.length !== rows * dim || bias.length !== rows || thresholds.length !== rows) throw new Error('Vocabulario incompleto.');
  return {id: file.id, version: file.version, dimension: dim, concepts: file.conceptos, weights, bias, thresholds};
}

/** Conceptos que superan su umbral, de más a menos probable. `vec` es el pooler de SigLIP 2 (se normaliza aquí). */
export function vocabTags(head: VocabHead, vec: Float32Array, max = 6, exclude: ReadonlySet<string> = new Set()): VocabTag[] {
  if (vec.length !== head.dimension) return [];
  let norm = 0;
  for (let i = 0; i < vec.length; i++) norm += vec[i]! * vec[i]!;
  norm = Math.sqrt(norm) || 1;
  const out: VocabTag[] = [];
  const d = head.dimension;
  for (let c = 0; c < head.concepts.length; c++) {
    let s = 0;
    const o = c * d;
    for (let i = 0; i < d; i++) s += head.weights[o + i]! * vec[i]!;
    const logit = s / norm + head.bias[c]!;
    if (logit < head.thresholds[c]!) continue;
    const concept = head.concepts[c]!;
    if (exclude.has(concept.es)) continue;
    out.push({id: concept.id, name: concept.es, grupo: concept.grupo, logit, p: 1 / (1 + Math.exp(-Math.max(-40, Math.min(40, logit))))});
  }
  return out.sort((a, b) => b.logit - a.logit).slice(0, max);
}
