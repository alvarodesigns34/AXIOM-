// Seguimiento multiobjeto entre fotogramas:
// - Supresión de duplicados (NMS por clase) para evitar cajas dobles sobre el mismo objeto.
// - Predicción de velocidad constante + reenganche tras oclusiones cortas con consistencia de tamaño.
// - Lee sus parámetros acotados desde RuntimePolicy para que las mejoras aprendidas actúen de verdad.
// No identifica personas: las personas salen del detector por un canal aparte y nunca llegan aquí.
import type {Box} from '../core/types.ts';
import {runtimePolicy} from '../intelligence/runtime.ts';

export interface Track {
  id: number;
  label: string;
  score: number;
  box: Box;
  vx: number;
  vy: number;
  time: number;
  observations: number;
  /** Cuánto se ha movido la caja respecto a su tamaño en el último paso (0 = quieta). */
  motion: number;
}

export function iou(a: Box, b: Box) {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  const inter = Math.max(0, w) * Math.max(0, h);
  return inter / (a.w * a.h + b.w * b.h - inter || 1);
}

/** Suprime detecciones duplicadas muy solapadas de la misma clase conservando la de mayor confianza. */
export function deduplicateDetections(
  detections: {label: string; score: number; box: Box}[],
  iouThreshold = runtimePolicy.value.trackDuplicateIou,
): {label: string; score: number; box: Box}[] {
  if (detections.length <= 1) return detections;
  const ordered = detections.map((d, idx) => ({d, idx})).sort((a, b) => b.d.score - a.d.score);
  const kept: {d: {label: string; score: number; box: Box}; idx: number}[] = [];
  for (const item of ordered) {
    const dup = kept.some(k => k.d.label === item.d.label && iou(k.d.box, item.d.box) >= iouThreshold);
    if (!dup) kept.push(item);
  }
  return kept.sort((a, b) => a.idx - b.idx).map(k => k.d);
}

export interface TrackerOptions {
  maxAgeSec?: number;
  duplicateIou?: number;
}

export class Tracker {
  tracks: Track[] = [];
  private nextId = 1;
  private readonly opts?: TrackerOptions;

  constructor(opts?: TrackerOptions) {
    this.opts = opts;
  }

  reset() { this.tracks = []; }

  update(rawDetections: {label: string; score: number; box: Box}[], time: number): Track[] {
    const maxAgeSec = this.opts?.maxAgeSec ?? runtimePolicy.value.trackMaxAgeSec;
    const dupIou = this.opts?.duplicateIou ?? runtimePolicy.value.trackDuplicateIou;
    const detections = deduplicateDetections(rawDetections, dupIou);

    // Un objeto quieto que el detector deja de ver un momento sigue siendo el mismo: se le da más margen (hasta 3 s).
    const ageOf = (t: Track) => (t.motion < 0.06 && t.observations >= 2 ? Math.max(maxAgeSec, 3) : maxAgeSec);
    const active = this.tracks.filter(t => time > t.time && time - t.time <= ageOf(t));
    const candidates: {index: number; track: Track; score: number}[] = [];
    detections.forEach((d, index) => {
      const dArea = Math.max(1e-4, d.box.w * d.box.h);
      const dCx = d.box.x + d.box.w / 2;
      const dCy = d.box.y + d.box.h / 2;
      for (const track of active) {
        const dt = time - track.time;
        // Etiqueta que parpadea (coche ↔ camión) sobre la misma caja: es el mismo objeto, no uno nuevo.
        if (d.label !== track.label) {
          const overlap = iou(d.box, track.box);
          if (overlap >= 0.5) candidates.push({index, track, score: overlap * 0.8});
          continue;
        }
        const predicted = {
          ...track.box,
          x: track.box.x + track.vx * dt,
          y: track.box.y + track.vy * dt,
        };
        let score = Math.max(iou(d.box, track.box) * 0.82, iou(d.box, predicted));
        // Reenganche tras oclusión corta (dt > 0,25 s): si el tamaño es coherente y cae cerca del punto predicho.
        if (score < 0.25 && dt >= 0.25 && dt <= ageOf(track)) {
          const tArea = Math.max(1e-4, track.box.w * track.box.h);
          const areaRatio = dArea / tArea;
          const pCx = predicted.x + predicted.w / 2;
          const pCy = predicted.y + predicted.h / 2;
          const dist = Math.hypot(dCx - pCx, dCy - pCy);
          const scale = Math.max(0.06, Math.sqrt(tArea));
          if (areaRatio >= 0.55 && areaRatio <= 1.8 && dist <= scale * 1.1) {
            score = Math.max(score, 0.26 + (1 - dist / (scale * 1.1)) * 0.25);
          }
        }
        if (score >= 0.25) candidates.push({index, track, score});
      }
    });
    const matches = new Map<number, Track>();
    const used = new Set<number>();
    for (const {index, track} of candidates.sort((a, b) => b.score - a.score)) {
      if (matches.has(index) || used.has(track.id)) continue;
      matches.set(index, track);
      used.add(track.id);
    }
    const current = detections.map((d, index): Track => {
      const prev = matches.get(index);
      const dt = prev ? Math.max(0.01, time - prev.time) : 1;
      const dx = prev ? (d.box.x - prev.box.x) / dt : 0;
      const dy = prev ? (d.box.y - prev.box.y) / dt : 0;
      const motion = prev ? Math.hypot(d.box.x - prev.box.x, d.box.y - prev.box.y) / Math.max(0.02, Math.sqrt(d.box.w * d.box.h)) : 1;
      // Si la etiqueta parpadea, se conserva la del objeto ya seguido salvo que la nueva tenga clara mayor confianza.
      const label = prev && prev.label !== d.label && d.score < prev.score + 0.15 ? prev.label : d.label;
      return {id: prev?.id ?? this.nextId++, label, score: d.score, box: d.box, time,
        vx: prev ? prev.vx * 0.45 + dx * 0.55 : 0, vy: prev ? prev.vy * 0.45 + dy * 0.55 : 0,
        observations: (prev?.observations ?? 0) + 1, motion};
    });
    this.tracks = [...active.filter(t => !used.has(t.id)), ...current];
    return current;
  }
}
