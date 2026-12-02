// Seguimiento ligero de objetos entre fotogramas (IoU con predicción de velocidad constante).
// No identifica personas: el detector las excluye antes de llegar aquí.
import type {Box} from '../core/types.ts';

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

export class Tracker {
  tracks: Track[] = [];
  private nextId = 1;

  reset() { this.tracks = []; }

  update(detections: {label: string; score: number; box: Box}[], time: number): Track[] {
    const active = this.tracks.filter(t => time > t.time && time - t.time <= 1);
    const candidates: {index: number; track: Track; score: number}[] = [];
    detections.forEach((d, index) => {
      for (const track of active) {
        if (d.label !== track.label) continue;
        const dt = time - track.time;
        const predicted = {...track.box, x: track.box.x + track.vx * dt, y: track.box.y + track.vy * dt};
        const score = Math.max(iou(d.box, track.box) * 0.82, iou(d.box, predicted));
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
      const dt = prev ? time - prev.time : 1;
      const dx = prev ? (d.box.x - prev.box.x) / dt : 0;
      const dy = prev ? (d.box.y - prev.box.y) / dt : 0;
      const motion = prev ? Math.hypot(d.box.x - prev.box.x, d.box.y - prev.box.y) / Math.max(0.02, Math.sqrt(d.box.w * d.box.h)) : 1;
      return {id: prev?.id ?? this.nextId++, label: d.label, score: d.score, box: d.box, time,
        vx: prev ? prev.vx * 0.45 + dx * 0.55 : 0, vy: prev ? prev.vy * 0.45 + dy * 0.55 : 0,
        observations: (prev?.observations ?? 0) + 1, motion};
    });
    this.tracks = [...active.filter(t => !used.has(t.id)), ...current];
    return current;
  }
}
