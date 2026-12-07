// Motor físico y de escena multimétodo (puro, sin DOM):
// - Rampa/movimiento: velocidad OLS vs mediana robusta Theil-Sen, aceleración cuadrática, desviación lateral al final.
// - Péndulo/oscilación: período por cruces por cero vs picos extremos, IC 95 %, longitud equivalente y amortiguación.
// - Zonas y cruces: recuentos agregados, permanencias y tiempos de tránsito A -> B sin identidades personales.
// - Cambio de escena compensado por luz y anomalías robustas por mediana + MAD.
import type {Box} from '../core/types.ts';
import type {PendulumAnalysis, RampAnalysis, TrajectoryPoint, TrajectoryRecord, ZoneDef} from '../intelligence/types.ts';

const G = 9.80665;

const median = (arr: number[]): number => {
  if (!arr.length) return 0;
  const s = [...arr].sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m]! : (s[m - 1]! + s[m]!) / 2;
};

/** Z-score robusto basado en mediana y MAD (inmune a valores extremos). */
export function robustAnomalyZ(value: number, baseline: number[]): number {
  if (baseline.length < 3) return 0;
  const med = median(baseline);
  const mad = median(baseline.map(v => Math.abs(v - med)));
  const scale = mad > 1e-6 ? 1.4826 * mad : Math.max(1e-6, Math.sqrt(baseline.reduce((s, v) => s + (v - med) ** 2, 0) / baseline.length));
  return (value - med) / scale;
}

function solve3x3(A: number[][], b: number[]): number[] | null {
  const M = A.map((r, i) => [...r, b[i]!]);
  for (let c = 0; c < 3; c++) {
    let p = c;
    for (let i = c + 1; i < 3; i++) if (Math.abs(M[i]![c]!) > Math.abs(M[p]![c]!)) p = i;
    if (Math.abs(M[p]![c]!) < 1e-10) return null;
    [M[c], M[p]] = [M[p]!, M[c]!];
    const d = M[c]![c]!;
    for (let j = c; j < 4; j++) M[c]![j]! /= d;
    for (let i = 0; i < 3; i++) {
      if (i === c) continue;
      const f = M[i]![c]!;
      for (let j = c; j < 4; j++) M[i]![j]! -= f * M[c]![j]!;
    }
  }
  return [M[0]![3]!, M[1]![3]!, M[2]![3]!];
}

/**
 * Análisis completo de rampa o trayectoria plana con dos estimadores independientes de velocidad,
 * aceleración por ajuste cuadrático y perfil de desviación lateral respecto al rumbo inicial.
 */
export function analyzeRamp(points: TrajectoryPoint[]): RampAnalysis {
  const empty = (reason: string): RampAnalysis => ({
    valid: false, reason, samples: points.length, durationSec: 0, path: 0, unit: 'norm',
    speedOls: 0, speedRobust: 0, speedIc95: [0, 0], methodAgreement: 'difieren', methodDeltaPct: 100,
    accel: 0, accelIc95: [0, 0], lateralEarlyMax: 0, lateralEndMax: 0, lateralEndSigned: 0,
    lateralDirection: 'recto', driftedBeforeEnd: false,
  });
  if (points.length < 8) return empty('Se necesitan al menos 8 observaciones para analizar la trayectoria.');
  const useMetric = points.every(p => typeof p.mx === 'number' && typeof p.my === 'number');
  const unit: 'm' | 'norm' = useMetric ? 'm' : 'norm';
  const pts = points.map(p => ({t: p.t - points[0]!.t, x: useMetric ? p.mx! : p.x, y: useMetric ? p.my! : p.y}));
  const durationSec = pts.at(-1)!.t;
  if (durationSec < 0.35) return empty('Duración demasiado corta (< 0,35 s).');

  // Recorrido total y vector de rumbo inicial (primer 45 % de la trayectoria).
  let path = 0;
  for (let i = 1; i < pts.length; i++) path += Math.hypot(pts[i]!.x - pts[i - 1]!.x, pts[i]!.y - pts[i - 1]!.y);
  const earlyEndIdx = Math.max(3, Math.floor(pts.length * 0.45));
  const dx0 = pts[earlyEndIdx]!.x - pts[0]!.x;
  const dy0 = pts[earlyEndIdx]!.y - pts[0]!.y;
  const headingNorm = Math.hypot(dx0, dy0);
  if (headingNorm < (useMetric ? 0.02 : 0.03)) return empty('Desplazamiento insuficiente para definir el eje de movimiento.');
  const ux = dx0 / headingNorm, uy = dy0 / headingNorm;
  // Normal perpendicular a la izquierda del rumbo inicial.
  const nx = -uy, ny = ux;

  // Coordenada longitudinal s(t) y desviación lateral d(t).
  const sArr = pts.map(p => (p.x - pts[0]!.x) * ux + (p.y - pts[0]!.y) * uy);
  const dArr = pts.map(p => (p.x - pts[0]!.x) * nx + (p.y - pts[0]!.y) * ny);
  const tArr = pts.map(p => p.t);

  // Método 1: velocidad OLS sobre s(t).
  const tMean = tArr.reduce((a, b) => a + b, 0) / pts.length;
  const sMean = sArr.reduce((a, b) => a + b, 0) / pts.length;
  const stt = tArr.reduce((a, t) => a + (t - tMean) ** 2, 0);
  if (stt < 1e-9) return empty('Marcas temporales degeneradas.');
  const speedOls = Math.abs(tArr.reduce((a, t, i) => a + (t - tMean) * (sArr[i]! - sMean), 0) / stt);

  // Método 2: estimador robusto Theil-Sen (mediana de pendientes por pares separados >= 3 muestras).
  const slopes: number[] = [];
  const step = Math.max(1, Math.floor(pts.length / 24));
  for (let i = 0; i < pts.length; i += step) {
    for (let j = i + 3; j < pts.length; j += step) {
      const dt = tArr[j]! - tArr[i]!;
      if (dt > 0.08) slopes.push((sArr[j]! - sArr[i]!) / dt);
    }
  }
  const speedRobust = slopes.length ? Math.abs(median(slopes)) : speedOls;

  // Ajuste cuadrático s(t) = c0 + v0·t + 0.5·a·t² para estimar aceleración y residuos.
  let s0 = pts.length, s1 = 0, s2 = 0, s3 = 0, s4 = 0, y0 = 0, y1 = 0, y2 = 0;
  for (let i = 0; i < pts.length; i++) {
    const t = tArr[i]!, t2 = t * t, y = sArr[i]!;
    s1 += t; s2 += t2; s3 += t2 * t; s4 += t2 * t2;
    y0 += y; y1 += y * t; y2 += y * t2;
  }
  const coef = solve3x3([[s0, s1, s2], [s1, s2, s3], [s2, s3, s4]], [y0, y1, y2]);
  let accel = 0, accelSigma = 0, speedSigma = 0;
  if (coef) {
    const [c0, v0, c2] = coef as [number, number, number];
    accel = 2 * c2;
    const rss = pts.reduce((acc, _, i) => {
      const pred = c0 + v0 * tArr[i]! + c2 * tArr[i]! * tArr[i]!;
      return acc + (sArr[i]! - pred) ** 2;
    }, 0);
    const dof = Math.max(1, pts.length - 3);
    const sigmaPos = Math.sqrt(rss / dof);
    speedSigma = sigmaPos / Math.sqrt(stt);
    // Error típico aproximado del coeficiente cuadrático (2 * sigmaPos / sqrt(sum((t² - mean)²))).
    const t2Mean = s2 / pts.length;
    const st4 = tArr.reduce((acc, t) => acc + (t * t - t2Mean) ** 2, 0);
    accelSigma = st4 > 1e-9 ? 2 * sigmaPos / Math.sqrt(st4 * 0.25) : 0;
  } else {
    const rss = pts.reduce((acc, _, i) => acc + (sArr[i]! - (sMean + speedOls * (tArr[i]! - tMean))) ** 2, 0);
    speedSigma = Math.sqrt(rss / Math.max(1, pts.length - 2)) / Math.sqrt(stt);
  }

  const methodDeltaPct = speedOls > 1e-6 ? Math.abs(speedOls - speedRobust) / speedOls * 100 : 0;
  const speedIc95: [number, number] = [Math.max(0, speedOls - 1.96 * speedSigma), speedOls + 1.96 * speedSigma];
  const accelIc95: [number, number] = [accel - 1.96 * accelSigma, accel + 1.96 * accelSigma];
  const methodAgreement = methodDeltaPct <= 12 || (speedRobust >= speedIc95[0] && speedRobust <= speedIc95[1]) ? 'coinciden' : 'difieren';

  // Desviación lateral: compara tramo [0..60 %] frente al tramo final [60..100 %].
  const splitIdx = Math.max(earlyEndIdx, Math.floor(pts.length * 0.6));
  const earlySlice = dArr.slice(0, splitIdx);
  const endSlice = dArr.slice(splitIdx);
  const lateralEarlyMax = Math.max(0, ...earlySlice.map(Math.abs));
  const lateralEndMax = Math.max(0, ...endSlice.map(Math.abs));
  const lateralEndSigned = endSlice.reduce((a, b) => a + b, 0) / Math.max(1, endSlice.length);
  const driftThreshold = Math.max(useMetric ? 0.015 : 0.025, path * 0.05);
  const driftedBeforeEnd = lateralEndMax > driftThreshold && lateralEndMax > lateralEarlyMax * 1.45;
  const lateralDirection = !driftedBeforeEnd ? 'recto' : lateralEndSigned > 0 ? 'izquierda' : 'derecha';

  return {
    valid: true, samples: pts.length, durationSec, path, unit,
    speedOls, speedRobust, speedIc95, methodAgreement, methodDeltaPct,
    accel, accelIc95, lateralEarlyMax, lateralEndMax, lateralEndSigned,
    lateralDirection, driftedBeforeEnd,
  };
}

/**
 * Análisis de péndulo u oscilación periódica con dos métodos independientes:
 * 1) cruces por equilibrio con interpolación lineal; 2) distancias entre picos extremos.
 */
export function analyzePendulum(points: TrajectoryPoint[]): PendulumAnalysis {
  const empty = (reason: string): PendulumAnalysis => ({
    valid: false, reason, samples: points.length, durationSec: 0, cycles: 0,
    periodZeroCross: 0, periodPeaks: null, periodIc95: [0, 0], frequencyHz: 0,
    methodAgreement: 'unico', methodDeltaPct: null, equivalentLengthM: null, dampingRatio: 0,
  });
  if (points.length < 16) return empty('Graba al menos 2 oscilaciones completas (mínimo 16 observaciones).');
  const useMetric = points.every(p => typeof p.mx === 'number' && typeof p.my === 'number');
  const pts = points.map(p => ({t: p.t - points[0]!.t, x: useMetric ? p.mx! : p.x, y: useMetric ? p.my! : p.y}));
  const durationSec = pts.at(-1)!.t;
  if (durationSec < 1.2) return empty('Se necesita más tiempo para medir el período con fiabilidad.');

  // Proyección al eje principal de oscilación (PCA 2D analítica).
  const mx = pts.reduce((s, p) => s + p.x, 0) / pts.length;
  const my = pts.reduce((s, p) => s + p.y, 0) / pts.length;
  let cxx = 0, cxy = 0, cyy = 0;
  for (const p of pts) { const dx = p.x - mx, dy = p.y - my; cxx += dx * dx; cxy += dx * dy; cyy += dy * dy; }
  const angle = 0.5 * Math.atan2(2 * cxy, cxx - cyy);
  const ax = Math.cos(angle), ay = Math.sin(angle);
  const u = pts.map(p => (p.x - mx) * ax + (p.y - my) * ay);
  const amp = Math.max(...u) - Math.min(...u);
  if (amp < (useMetric ? 0.02 : 0.04)) return empty('La amplitud de oscilación es demasiado pequeña.');

  // Método 1: cruces por cero (equilibrio = 0) con interpolación lineal.
  const crossings: number[] = [];
  for (let i = 1; i < u.length; i++) {
    const a = u[i - 1]!, b = u[i]!;
    if ((a <= 0 && b > 0) || (a >= 0 && b < 0)) {
      const frac = Math.abs(b - a) > 1e-12 ? Math.abs(a) / Math.abs(b - a) : 0.5;
      const tCross = pts[i - 1]!.t + frac * (pts[i]!.t - pts[i - 1]!.t);
      if (!crossings.length || tCross - crossings.at(-1)! > 0.12) crossings.push(tCross);
    }
  }
  if (crossings.length < 4) return empty('Se detectaron menos de 2 ciclos completos: graba durante unos segundos más.');
  const halfPeriods = crossings.slice(1).map((t, i) => t - crossings[i]!);
  const fullPeriods = halfPeriods.map(h => h * 2);
  const periodZeroCross = fullPeriods.reduce((a, b) => a + b, 0) / fullPeriods.length;
  const sd = Math.sqrt(fullPeriods.reduce((s, v) => s + (v - periodZeroCross) ** 2, 0) / Math.max(1, fullPeriods.length - 1));
  const se = sd / Math.sqrt(fullPeriods.length);
  const periodIc95: [number, number] = [Math.max(0.05, periodZeroCross - 1.96 * se), periodZeroCross + 1.96 * se];

  // Método 2: picos positivos locales separados al menos 0,4·T.
  const peaks: {t: number; amp: number}[] = [];
  for (let i = 1; i < u.length - 1; i++) {
    if (u[i]! > u[i - 1]! && u[i]! >= u[i + 1]! && u[i]! > amp * 0.15) {
      if (!peaks.length || pts[i]!.t - peaks.at(-1)!.t > periodZeroCross * 0.45) peaks.push({t: pts[i]!.t, amp: u[i]!});
    }
  }
  const peakDiffs = peaks.slice(1).map((p, i) => p.t - peaks[i]!.t);
  const periodPeaks = peakDiffs.length >= 1 ? peakDiffs.reduce((a, b) => a + b, 0) / peakDiffs.length : null;
  const methodDeltaPct = periodPeaks !== null && periodZeroCross > 1e-6 ? Math.abs(periodZeroCross - periodPeaks) / periodZeroCross * 100 : null;
  const methodAgreement = periodPeaks === null ? 'unico' : methodDeltaPct! <= 8 ? 'coinciden' : 'difieren';

  const relErr = (periodIc95[1] - periodIc95[0]) / (2 * periodZeroCross);
  const equivalentLengthM = relErr <= 0.15 ? G * (periodZeroCross / (2 * Math.PI)) ** 2 : null;
  const dampingRatio = peaks.length >= 2 && peaks[0]!.amp > 1e-6 ? (peaks.at(-1)!.amp - peaks[0]!.amp) / peaks[0]!.amp : 0;

  return {
    valid: true, samples: pts.length, durationSec, cycles: Math.floor(halfPeriods.length / 2),
    periodZeroCross, periodPeaks, periodIc95, frequencyHz: 1 / periodZeroCross,
    methodAgreement, methodDeltaPct, equivalentLengthM, dampingRatio,
  };
}

/** Comprueba si un punto normalizado cae dentro de una zona rectangular. */
export function pointInBox(x: number, y: number, b: Box): boolean {
  return x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h;
}

export interface ZoneMetrics {
  zoneId: string;
  zoneName: string;
  entries: number;
  meanDwellSec: number;
  maxDwellSec: number;
}

export interface TransitMeasurement {
  trackId: number;
  label: string;
  fromZone: string;
  toZone: string;
  startSec: number;
  endSec: number;
  transitSec: number;
}

/** Calcula recuentos agregados, tiempos de permanencia y tiempos de tránsito A -> B sobre trayectorias y zonas. */
export function analyzeZones(trajectories: TrajectoryRecord[], zones: ZoneDef[]): {
  perZone: ZoneMetrics[];
  transits: TransitMeasurement[];
} {
  const perZone = zones.map(z => {
    const dwells: number[] = [];
    for (const tr of trajectories) {
      let insideSince: number | null = null;
      for (const p of tr.points) {
        const inside = pointInBox(p.x, p.y, z.box);
        if (inside && insideSince === null) insideSince = p.t;
        else if (!inside && insideSince !== null) {
          dwells.push(Math.max(0.05, p.t - insideSince));
          insideSince = null;
        }
      }
      if (insideSince !== null && tr.points.length) {
        dwells.push(Math.max(0.05, tr.points.at(-1)!.t - insideSince));
      }
    }
    return {
      zoneId: z.id,
      zoneName: z.name,
      entries: dwells.length,
      meanDwellSec: dwells.length ? dwells.reduce((a, b) => a + b, 0) / dwells.length : 0,
      maxDwellSec: dwells.length ? Math.max(...dwells) : 0,
    };
  });

  const transits: TransitMeasurement[] = [];
  if (zones.length >= 2) {
    for (const tr of trajectories) {
      const firstEntry = new Map<string, number>();
      for (const p of tr.points) {
        for (const z of zones) {
          if (!firstEntry.has(z.id) && pointInBox(p.x, p.y, z.box)) firstEntry.set(z.id, p.t);
        }
      }
      for (let i = 0; i < zones.length; i++) {
        for (let j = 0; j < zones.length; j++) {
          if (i === j) continue;
          const tA = firstEntry.get(zones[i]!.id);
          const tB = firstEntry.get(zones[j]!.id);
          if (tA !== undefined && tB !== undefined && tB > tA) {
            transits.push({
              trackId: tr.trackId, label: tr.label,
              fromZone: zones[i]!.name, toZone: zones[j]!.name,
              startSec: tA, endSec: tB, transitSec: tB - tA,
            });
          }
        }
      }
    }
  }
  return {perZone, transits};
}

function segmentsIntersect(
  ax: number, ay: number, bx: number, by: number,
  cx: number, cy: number, dx: number, dy: number,
): boolean {
  const cross = (ux: number, uy: number, vx: number, vy: number) => ux * vy - uy * vx;
  const d1 = cross(dx - cx, dy - cy, ax - cx, ay - cy);
  const d2 = cross(dx - cx, dy - cy, bx - cx, by - cy);
  const d3 = cross(bx - ax, by - ay, cx - ax, cy - ay);
  const d4 = cross(bx - ax, by - ay, dx - ax, dy - ay);
  if (((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) && ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))) return true;
  return false;
}

export interface CrossingHit {
  trackId: number;
  label: string;
  zoneId: string;
  zoneName: string;
  atSec: number;
}

/**
 * Comprueba cruces reales:
 * - Si la zona es `line`, verifica intersección geométrica exacta de segmentos contra la línea media de la zona.
 * - Si la zona es `zone`, verifica transiciones reales fuera -> dentro de la caja (cada entrada cuenta como cruce real).
 */
export function countLineCrossings(trajectories: TrajectoryRecord[], zone: ZoneDef): CrossingHit[] {
  const hits: CrossingHit[] = [];
  const b = zone.box;
  const vertical = b.h >= b.w;
  const lx1 = vertical ? b.x + b.w / 2 : b.x;
  const ly1 = vertical ? b.y : b.y + b.h / 2;
  const lx2 = vertical ? b.x + b.w / 2 : b.x + b.w;
  const ly2 = vertical ? b.y + b.h : b.y + b.h / 2;

  for (const tr of trajectories) {
    if (tr.points.length < 2) continue;
    let wasInside = pointInBox(tr.points[0]!.x, tr.points[0]!.y, b);
    const sideOfLine = (px: number, py: number) => (lx2 - lx1) * (py - ly1) - (ly2 - ly1) * (px - lx1);
    const inSpan = (px: number, py: number) =>
      px >= Math.min(lx1, lx2) - 0.02 && px <= Math.max(lx1, lx2) + 0.02 &&
      py >= Math.min(ly1, ly2) - 0.02 && py <= Math.max(ly1, ly2) + 0.02;
    let prevNonZeroSide = Math.abs(sideOfLine(tr.points[0]!.x, tr.points[0]!.y)) > 1e-6
      ? sideOfLine(tr.points[0]!.x, tr.points[0]!.y) : 0;
    let passedThroughLine = false;

    for (let i = 1; i < tr.points.length; i++) {
      const p0 = tr.points[i - 1]!;
      const p1 = tr.points[i]!;
      if (zone.kind === 'line') {
        const s1 = sideOfLine(p1.x, p1.y);
        if (segmentsIntersect(p0.x, p0.y, p1.x, p1.y, lx1, ly1, lx2, ly2)) {
          hits.push({trackId: tr.trackId, label: tr.label, zoneId: zone.id, zoneName: zone.name, atSec: p1.t});
          passedThroughLine = false;
        } else if (Math.abs(s1) <= 1e-6 && inSpan(p1.x, p1.y)) {
          passedThroughLine = true;
        } else if (passedThroughLine && prevNonZeroSide !== 0 && ((prevNonZeroSide < 0 && s1 > 0) || (prevNonZeroSide > 0 && s1 < 0))) {
          hits.push({trackId: tr.trackId, label: tr.label, zoneId: zone.id, zoneName: zone.name, atSec: p0.t});
          passedThroughLine = false;
        } else {
          passedThroughLine = false;
        }
        if (Math.abs(s1) > 1e-6) prevNonZeroSide = s1;
      } else {
        const nowInside = pointInBox(p1.x, p1.y, b);
        // También cuenta si el segmento atraviesa la caja entre dos muestras rápidas
        const crossed = (!wasInside && nowInside) ||
          (!wasInside && !nowInside && segmentsIntersect(p0.x, p0.y, p1.x, p1.y, lx1, ly1, lx2, ly2));
        if (crossed) {
          hits.push({trackId: tr.trackId, label: tr.label, zoneId: zone.id, zoneName: zone.name, atSec: p1.t});
        }
        wasInside = nowInside;
      }
    }
  }
  return hits;
}

/**
 * Cambio estructural entre dos rejillas de luminancia (escala 0..255) compensando cambios globales de iluminación/exposición.
 * Devuelve un índice normalizado 0..1 (>= 0,14 indica cambio real de escena).
 */
export function frameChangeScore(prev: Float32Array, next: Float32Array): number {
  const n = Math.min(prev.length, next.length);
  if (!n) return 0;
  let meanPrev = 0, meanNext = 0;
  for (let i = 0; i < n; i++) { meanPrev += prev[i]!; meanNext += next[i]!; }
  const shift = (meanNext - meanPrev) / n;
  let diffSum = 0;
  for (let i = 0; i < n; i++) diffSum += Math.abs((next[i]! - shift) - prev[i]!);
  return Math.min(1, (diffSum / n) / 128);
}

/**
 * Estima si un cambio visual procede de movimiento del propio teléfono (sacudida global) en lugar de un objeto local:
 * mide qué fracción de las celdas de la rejilla cambió a la vez tras compensar la luminancia media.
 * Devuelve 0..1 (valores >= 0,68 con cambio alto indican movimiento de cámara).
 */
export function frameShakeScore(prev: Float32Array, next: Float32Array): number {
  const n = Math.min(prev.length, next.length);
  if (!n) return 0;
  const diffs = new Array<number>(n);
  for (let i = 0; i < n; i++) diffs[i] = next[i]! - prev[i]!;
  const sorted = [...diffs].sort((a, b) => a - b);
  const mid = Math.floor(n / 2);
  const medianShift = n % 2 === 1 ? sorted[mid]! : (sorted[mid - 1]! + sorted[mid]!) / 2;
  let movedCells = 0;
  for (let i = 0; i < n; i++) {
    if (Math.abs(diffs[i]! - medianShift) >= 14) movedCells++;
  }
  return movedCells / n;
}

export interface ChangePointResult {
  found: boolean;
  /** Índice del primer elemento donde comienza el nuevo régimen. */
  index: number;
  beforeMean: number;
  afterMean: number;
  deltaPct: number;
  /** Reducción relativa de varianza (0..1, >= 0,38 indica cambio de régimen real). */
  varianceReduction: number;
  effectSize: number;
}

/**
 * Detección de punto de cambio (segmentación binaria por reducción de varianza) sobre una serie cronológica.
 * Permite responder con rigor preguntas como «¿cuándo empezó a fallar el recuento?» o «¿cuándo cambió el patrón?».
 */
export function detectChangePoint(values: number[]): ChangePointResult {
  const n = values.length;
  if (n < 4) return {found: false, index: -1, beforeMean: 0, afterMean: 0, deltaPct: 0, varianceReduction: 0, effectSize: 0};
  const meanAll = values.reduce((a, b) => a + b, 0) / n;
  const totalSse = values.reduce((a, v) => a + (v - meanAll) ** 2, 0);
  if (totalSse < 1e-12) return {found: false, index: -1, beforeMean: meanAll, afterMean: meanAll, deltaPct: 0, varianceReduction: 0, effectSize: 0};

  let bestIdx = -1;
  let bestGain = 0;
  let bestBefore = meanAll;
  let bestAfter = meanAll;
  const minSeg = n >= 6 ? 2 : 1;

  for (let split = minSeg; split <= n - minSeg; split++) {
    const left = values.slice(0, split);
    const right = values.slice(split);
    const ml = left.reduce((a, b) => a + b, 0) / left.length;
    const mr = right.reduce((a, b) => a + b, 0) / right.length;
    const sseL = left.reduce((a, v) => a + (v - ml) ** 2, 0);
    const sseR = right.reduce((a, v) => a + (v - mr) ** 2, 0);
    const gain = (totalSse - (sseL + sseR)) / totalSse;
    if (gain > bestGain) {
      bestGain = gain;
      bestIdx = split;
      bestBefore = ml;
      bestAfter = mr;
    }
  }

  const pooledSd = Math.sqrt(totalSse / n);
  const effectSize = pooledSd > 1e-9 ? Math.abs(bestAfter - bestBefore) / pooledSd : 0;
  const deltaPct = Math.abs(bestBefore) > 1e-6 ? ((bestAfter - bestBefore) / Math.abs(bestBefore)) * 100 : (bestAfter !== bestBefore ? 100 : 0);
  const found = bestIdx >= 0 && bestGain >= 0.38 && effectSize >= 1.1;
  return {
    found,
    index: found ? bestIdx : -1,
    beforeMean: bestBefore,
    afterMean: bestAfter,
    deltaPct,
    varianceReduction: bestGain,
    effectSize,
  };
}

/** Correlación de rangos de Spearman (-1..1), robusta ante relaciones monótonas no lineales. */
export function spearman(xs: number[], ys: number[]): number | null {
  const n = Math.min(xs.length, ys.length);
  if (n < 3) return null;
  const ranks = (arr: number[]) => {
    const indexed = arr.slice(0, n).map((v, i) => ({v, i})).sort((a, b) => a.v - b.v);
    const out = new Array<number>(n);
    for (let i = 0; i < n;) {
      let j = i;
      while (j + 1 < n && indexed[j + 1]!.v === indexed[i]!.v) j++;
      const avg = (i + j) / 2 + 1;
      for (let k = i; k <= j; k++) out[indexed[k]!.i] = avg;
      i = j + 1;
    }
    return out;
  };
  const rx = ranks(xs), ry = ranks(ys);
  const mx = rx.reduce((a, b) => a + b, 0) / n;
  const my = ry.reduce((a, b) => a + b, 0) / n;
  let sxx = 0, syy = 0, sxy = 0;
  for (let i = 0; i < n; i++) {
    const dx = rx[i]! - mx, dy = ry[i]! - my;
    sxx += dx * dx; syy += dy * dy; sxy += dx * dy;
  }
  if (sxx < 1e-12 || syy < 1e-12) return null;
  return sxy / Math.sqrt(sxx * syy);
}

