// Relaciones espaciales entre objetos detectados, calculadas en el dispositivo a partir de las cajas y del tipo de objeto.
//
// Evaluación (experiments/relaciones/evaluar.py, relaciones visuales anotadas de Open Images V7 validación, sin personas,
// mitad A para ajustar y mitad B para informar; resultados en experiments/resultados/relaciones-*.json):
//   - «encima de»: precisión 0,60 y recall 0,79 (solo geometría: F1 0,11). Se muestra como probable, no como hecho.
//   - «contiene» / «dentro de»: precisión 1,00 en B (recall 0,48; «dentro de» con solo 5 casos).
//   - «debajo de»: sin casos suficientes para evaluarla; no se afirma.
// La geometría sola no distingue «dentro» de «encima» (una fresa sobre una tarta cae dentro de la caja de la tarta): por
// eso se exige que el objeto grande sea un contenedor o una superficie conocida. «A la izquierda / derecha» son hechos
// del plano de la imagen, no de la escena. No se relacionan personas.
import type {Box} from '../core/types.ts';

/** Contenedores: lo que cae dentro de su caja está dentro de ellos. Nombres del detector y del vocabulario en español. */
const CONTAINERS = new Set(['taza', 'copa', 'vaso', 'cuenco', 'jarrón', 'botella', 'maceta', 'caja', 'cesta', 'bolso', 'mochila', 'maleta',
  'coche', 'autobús', 'camión', 'furgoneta', 'taxi', 'barco', 'fregadero', 'frigorífico', 'horno', 'microondas', 'cubo', 'papelera',
  'bañera', 'carro de la compra', 'tetera', 'jarra', 'acuario', 'olla', 'sartén']);
/** Superficies: lo que cae en su parte superior está encima de ellas. */
const SURFACES = new Set(['mesa', 'escritorio', 'mesa de centro', 'pastel', 'tarta', 'plato', 'bandeja', 'cama', 'estantería', 'estante',
  'banco', 'sofá', 'encimera', 'tabla de cortar', 'pizza', 'silla', 'taburete', 'mueble', 'bicicleta', 'caballo', 'moto', 'alfombra']);

export type RelationKind = 'dentro_de' | 'encima_de' | 'contiene' | 'a_la_izquierda_de' | 'a_la_derecha_de';
export interface Relation {
  a: string; b: string; kind: RelationKind;
  /** «medida»: validada con precisión alta; «probable»: precisión moderada; «imagen»: hecho del plano de la imagen. */
  confidence: 'medida' | 'probable' | 'imagen';
}

const area = (x: Box) => Math.max(0, x.w) * Math.max(0, x.h);
function intersection(a: Box, b: Box) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return Math.max(0, w) * Math.max(0, h);
}

/** Parámetros elegidos en la mitad A del banco (dentro ≥ 0,95 de la caja pequeña, tamaño ≤ 0,7, parte alta ≤ 0,7). */
const INSIDE = 0.95, RATIO = 0.7, UPPER = 0.7;

/** Relación de A respecto a B, o null si la geometría y el tipo de objeto no permiten afirmar nada. */
export function relationBetween(a: {label: string; box: Box}, b: {label: string; box: Box}): Relation | null {
  const aa = area(a.box), ab = area(b.box), i = intersection(a.box, b.box);
  if (aa <= 0 || ab <= 0 || a.label === b.label) return null;
  if (i / aa >= INSIDE && aa <= RATIO * ab) {
    if (CONTAINERS.has(b.label)) return {a: a.label, b: b.label, kind: 'dentro_de', confidence: 'medida'};
    const cy = a.box.y + a.box.h / 2;
    if (SURFACES.has(b.label) && cy <= b.box.y + UPPER * b.box.h) return {a: a.label, b: b.label, kind: 'encima_de', confidence: 'probable'};
    return null;
  }
  if (i / ab >= INSIDE && ab <= RATIO * aa) return CONTAINERS.has(a.label) ? {a: a.label, b: b.label, kind: 'contiene', confidence: 'medida'} : null;
  // Sin solape apreciable y a la misma altura: posición en el plano de la imagen.
  const overlapY = Math.max(0, Math.min(a.box.y + a.box.h, b.box.y + b.box.h) - Math.max(a.box.y, b.box.y)) / Math.min(a.box.h, b.box.h);
  if (i === 0 && overlapY >= 0.5) {
    return {a: a.label, b: b.label, kind: a.box.x + a.box.w <= b.box.x ? 'a_la_izquierda_de' : 'a_la_derecha_de', confidence: 'imagen'};
  }
  return null;
}

const WORDS: Record<RelationKind, string> = {
  dentro_de: 'dentro de', encima_de: 'encima de', contiene: 'contiene', a_la_izquierda_de: 'a la izquierda de', a_la_derecha_de: 'a la derecha de',
};

/** Frase corta para la interfaz y para el contexto de Mistral: «taza encima de mesa (probable)». */
export function describeRelation(r: Relation) {
  return `${r.a} ${WORDS[r.kind]} ${r.b}${r.confidence === 'probable' ? ' (probable)' : ''}`;
}

/**
 * Relaciones de una escena: primero las de contención y apoyo (las informativas) y, si sobra sitio, la disposición en la
 * imagen. Sin duplicados simétricos y como mucho `max`.
 */
export function sceneRelations(objects: {label: string; box: Box}[], max = 6): Relation[] {
  const strong: Relation[] = [], layout: Relation[] = [];
  const seen = new Set<string>();
  for (let i = 0; i < objects.length; i++) for (let j = 0; j < objects.length; j++) {
    if (i === j) continue;
    const r = relationBetween(objects[i]!, objects[j]!);
    // De cada par en la misma altura se guarda solo la forma «a la izquierda de» (la otra es su simétrica).
    if (!r || r.kind === 'a_la_derecha_de') continue;
    const key = [r.a, r.b].sort().join('|') + (r.kind.startsWith('a_la') ? 'L' : 'S');
    if (seen.has(key)) continue;
    seen.add(key);
    (r.kind.startsWith('a_la') ? layout : strong).push(r);
  }
  return [...strong, ...layout].slice(0, max);
}
