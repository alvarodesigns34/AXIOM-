// Geometría pura de la exploración de escena (ventanas y supresión de duplicados). Sin DOM: se prueba en Node.
import type {Box} from '../core/types.ts';
import {iou} from './tracking.ts';

export interface Found {conceptId: string; name: string; box: Box; score: number; over: number; margin: number}
export interface Exploration {found: Found[]; windows: number; ms: number; unrecognized: Box[]; /** Ventanas de la segunda pasada (alrededor de casi-aciertos). */ refined: number}

/** Una ventana que casi supera el umbral de algún concepto: semilla para afinar la búsqueda a su alrededor. */
export interface Seed {box: Box; conceptId: string; over: number}

/** Desplazamientos de un cuarto de ventana en las cuatro direcciones y un acercamiento al 70 %, dentro del encuadre. */
export function refine(b: Box): Box[] {
  const clamp = (x: number, y: number, w: number, h: number): Box => ({x: Math.min(Math.max(0, x), 1 - w), y: Math.min(Math.max(0, y), 1 - h), w, h});
  const dx = b.w / 4, dy = b.h / 4, zw = b.w * 0.7, zh = b.h * 0.7;
  return [clamp(b.x - dx, b.y, b.w, b.h), clamp(b.x + dx, b.y, b.w, b.h), clamp(b.x, b.y - dy, b.w, b.h), clamp(b.x, b.y + dy, b.w, b.h),
    clamp(b.x + (b.w - zw) / 2, b.y + (b.h - zh) / 2, zw, zh)]
    .filter(r => Math.abs(r.x - b.x) > 1e-6 || Math.abs(r.y - b.y) > 1e-6 || r.w !== b.w);
}

/** Las semillas más prometedoras, como mucho una por zona y concepto. */
export function seeds(candidates: Seed[], max = 4): Seed[] {
  const out: Seed[] = [];
  for (const c of [...candidates].sort((a, b) => b.over - a.over)) {
    if (out.length >= max) break;
    if (out.some(o => o.conceptId === c.conceptId && iou(o.box, c.box) > 0.2)) continue;
    out.push(c);
  }
  return out;
}

/** Ventanas cuadradas (en píxeles del fotograma) normalizadas: imagen completa, 2×2 a 0,6 y 3×3 a 0,4 del lado corto. */
export function windows(width: number, height: number): Box[] {
  const out: Box[] = [];
  const short = Math.min(width, height);
  for (const [scale, steps] of [[1, 1], [0.6, 2], [0.4, 3]] as const) {
    const side = short * scale;
    const w = side / width, h = side / height;
    for (let iy = 0; iy < steps; iy++) for (let ix = 0; ix < steps; ix++) {
      const x = steps === 1 ? (1 - w) / 2 : ix * (1 - w) / (steps - 1);
      const y = steps === 1 ? (1 - h) / 2 : iy * (1 - h) / (steps - 1);
      out.push({x, y, w, h});
    }
  }
  return out;
}

/**
 * Agrupa las ventanas aceptadas del mismo concepto que se solapan (comparten al menos un 30 % de la más pequeña):
 * señalan el mismo objeto. De cada grupo se informa la ventana más ajustada entre las casi tan convincentes como
 * la mejor (a menos de `slack`), porque una ventana grande «contiene» el objeto junto con fondo.
 * Limitación: dos objetos iguales pegados pueden fundirse en uno.
 */
export function suppress(found: Found[], slack = 0.1): Found[] {
  const groups: Found[][] = [];
  for (const f of [...found].sort((a, b) => b.over - a.over)) {
    const g = groups.find(g => g[0]!.conceptId === f.conceptId && g.some(m => overSmaller(m.box, f.box) >= 0.3));
    if (g) g.push(f); else groups.push([f]);
  }
  return groups.map(g => {
    const best = g[0]!.over;
    return g.filter(m => m.over >= best - slack).sort((a, b) => area(a.box) - area(b.box) || b.over - a.over)[0]!;
  });
}

const area = (b: Box) => b.w * b.h;
function overSmaller(a: Box, b: Box) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return w > 0 && h > 0 ? w * h / Math.min(area(a), area(b)) : 0;
}

