// Geometría y estimación de movimiento del laboratorio. Puro (sin DOM): se valida con simulaciones en test/unit.
// Principio: si los datos no permiten una medida fiable, el laboratorio se abstiene y explica por qué.

export interface Pt {x: number; y: number}
export interface Sample extends Pt {time: number}

function solve(rows: number[][]): number[] {
  const n = rows.length;
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let i = c + 1; i < n; i++) if (Math.abs(rows[i]![c]!) > Math.abs(rows[p]![c]!)) p = i;
    if (Math.abs(rows[p]![c]!) < 1e-5) throw new Error('Las marcas no definen una perspectiva estable.');
    [rows[c], rows[p]] = [rows[p]!, rows[c]!];
    const d = rows[c]![c]!;
    rows[c] = rows[c]!.map(v => v / d);
    for (let i = 0; i < n; i++) if (i !== c) { const f = rows[i]![c]!; rows[i] = rows[i]!.map((v, j) => v - f * rows[c]![j]!); }
  }
  return rows.map(r => r.at(-1)!);
}

const cross = (a: Pt, b: Pt, p: Pt) => (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);

export interface Calibration {rectify: (p: Pt) => Pt; inside: (p: Pt) => boolean; residual: number; width: number; height: number}

/** Homografía de un rectángulo de medidas conocidas (metros) a partir de sus 4 esquinas en la imagen y una marca central de control. */
export function planarCalibration(corners: Pt[], width: number, height: number, center: Pt): Calibration {
  if (corners.length !== 4 || ![width, height].every(v => Number.isFinite(v) && v >= 0.05 && v <= 30))
    throw new Error('Indica las cuatro esquinas y unas medidas entre 5 cm y 30 m.');
  const turns = corners.map((a, i) => cross(a, corners[(i + 1) % 4]!, corners[(i + 2) % 4]!));
  if (!turns.every(t => t > 0.015) && !turns.every(t => t < -0.015)) throw new Error('Enmarca una superficie mayor y marca las esquinas en orden.');
  const unit = [[0, 0], [1, 0], [1, 1], [0, 1]] as const;
  const [a, b, c, d, e, f, g, h] = solve(corners.flatMap(({x: u, y: v}, i) => {
    const [x, y] = unit[i]!;
    return [[u, v, 1, 0, 0, 0, -u * x, -v * x, x], [0, 0, 0, u, v, 1, -u * y, -v * y, y]];
  })) as [number, number, number, number, number, number, number, number];
  const rectify = ({x, y}: Pt) => {
    const z = 1 + g * x + h * y;
    if (Math.abs(z) < 1e-4) throw new Error('La proyección no es estable.');
    return {x: width * (a * x + b * y + c) / z, y: height * (d * x + e * y + f) / z};
  };
  const scales = corners.map(({x, y}) => 1 + g * x + h * y);
  if ((!scales.every(s => s > 1e-3) && !scales.every(s => s < -1e-3)) || Math.max(...scales.map(Math.abs)) / Math.min(...scales.map(Math.abs)) > 8)
    throw new Error('La perspectiva es demasiado oblicua para medir.');
  const check = rectify(center);
  const residual = Math.hypot(check.x - width / 2, check.y - height / 2);
  if (residual > 0.05 * Math.min(width, height)) throw new Error('La marca central difiere demasiado. Vuelve a calibrar.');
  return {rectify, residual, width, height, inside: p => corners.every((q, i) => cross(q, corners[(i + 1) % 4]!, p) * Math.sign(turns[0]!) >= 0)};
}

export interface MotionEstimate {
  valid: true;
  /** Velocidad media (m/s) por mínimos cuadrados de velocidad constante. */
  speed: number;
  /** Incertidumbre típica (1σ) combinando la dispersión del detector y el error de calibración. */
  sigma: number;
  /** Velocidad máxima de la trayectoria suavizada (filtro de Kalman + suavizado RTS). */
  peak: number;
  path: number; duration: number; samples: number;
  /** Fracción de innovaciones del filtro fuera del 99 % esperado (consistencia del modelo). */
  outliers: number;
  smoothed: Sample[];
}
export type MotionResult = MotionEstimate | {valid: false; reason: string};

/** Filtro de Kalman de velocidad constante por eje con suavizado de Rauch-Tung-Striebel. */
export function kalmanSmooth(points: Sample[], measurementSigma: number, accelerationSigma = 1.5) {
  const r = measurementSigma ** 2, q = accelerationSigma ** 2;
  const axes = (['x', 'y'] as const).map(axis => {
    const n = points.length;
    const xs: number[][] = [], Ps: number[][][] = [], xp: number[][] = [], Pp: number[][][] = [];
    let x = [points[0]![axis], 0];
    let P = [[r, 0], [0, 4]];
    let nisOut = 0;
    for (let k = 0; k < n; k++) {
      const dt = k ? points[k]!.time - points[k - 1]!.time : 0;
      // Predicción.
      const xPred = [x[0]! + dt * x[1]!, x[1]!];
      const Q = [[q * dt ** 3 / 3, q * dt ** 2 / 2], [q * dt ** 2 / 2, q * dt]];
      const PPred = [
        [P[0]![0]! + dt * (P[1]![0]! + P[0]![1]!) + dt * dt * P[1]![1]! + Q[0]![0]!, P[0]![1]! + dt * P[1]![1]! + Q[0]![1]!],
        [P[1]![0]! + dt * P[1]![1]! + Q[1]![0]!, P[1]![1]! + Q[1]![1]!]];
      // Actualización con la medida de posición.
      const innovation = points[k]![axis] - xPred[0]!;
      const S = PPred[0]![0]! + r;
      if (k > 1 && innovation * innovation / S > 6.63) nisOut++; // χ² 1 gdl, 99 %
      const K = [PPred[0]![0]! / S, PPred[1]![0]! / S];
      x = [xPred[0]! + K[0]! * innovation, xPred[1]! + K[1]! * innovation];
      P = [[(1 - K[0]!) * PPred[0]![0]!, (1 - K[0]!) * PPred[0]![1]!], [PPred[1]![0]! - K[1]! * PPred[0]![0]!, PPred[1]![1]! - K[1]! * PPred[0]![1]!]];
      xp.push(xPred); Pp.push(PPred); xs.push(x); Ps.push(P);
    }
    // Suavizado RTS hacia atrás.
    const out = xs.map(v => [...v]);
    for (let k = n - 2; k >= 0; k--) {
      const dt = points[k + 1]!.time - points[k]!.time;
      const P_ = Ps[k]!, Pn = Pp[k + 1]!;
      const PF = [[P_[0]![0]! + dt * P_[0]![1]!, P_[0]![1]!], [P_[1]![0]! + dt * P_[1]![1]!, P_[1]![1]!]]; // P·Fᵀ
      const det = Pn[0]![0]! * Pn[1]![1]! - Pn[0]![1]! * Pn[1]![0]!;
      if (Math.abs(det) < 1e-18) continue;
      const inv = [[Pn[1]![1]! / det, -Pn[0]![1]! / det], [-Pn[1]![0]! / det, Pn[0]![0]! / det]];
      const C = [[PF[0]![0]! * inv[0]![0]! + PF[0]![1]! * inv[1]![0]!, PF[0]![0]! * inv[0]![1]! + PF[0]![1]! * inv[1]![1]!],
        [PF[1]![0]! * inv[0]![0]! + PF[1]![1]! * inv[1]![0]!, PF[1]![0]! * inv[0]![1]! + PF[1]![1]! * inv[1]![1]!]];
      const dx = [out[k + 1]![0]! - xp[k + 1]![0]!, out[k + 1]![1]! - xp[k + 1]![1]!];
      out[k] = [xs[k]![0]! + C[0]![0]! * dx[0]! + C[0]![1]! * dx[1]!, xs[k]![1]! + C[1]![0]! * dx[0]! + C[1]![1]! * dx[1]!];
    }
    return {states: out, nisOut};
  });
  const smoothed = points.map((p, k) => ({time: p.time, x: axes[0]!.states[k]![0]!, y: axes[1]!.states[k]![0]!, vx: axes[0]!.states[k]![1]!, vy: axes[1]!.states[k]![1]!}));
  return {smoothed, outliers: (axes[0]!.nisOut + axes[1]!.nisOut) / Math.max(1, 2 * (points.length - 2))};
}

/** Estimación con abstención: devuelve el motivo en lugar de un número cuando la medida no es fiable. */
export function estimateMotion(points: Sample[], calibration: {residual: number; width: number; height: number}): MotionResult {
  if (points.length < 8) return {valid: false, reason: 'Muy pocas observaciones (mínimo 8). Mueve el objeto más despacio o acerca la cámara.'};
  const duration = points.at(-1)!.time - points[0]!.time;
  if (duration < 0.7) return {valid: false, reason: 'El movimiento duró menos de 0,7 s: no basta para estimar la velocidad.'};
  if (points.some((p, i) => i && (p.time <= points[i - 1]!.time || p.time - points[i - 1]!.time > 0.55)))
    return {valid: false, reason: 'Se perdió el objeto durante más de medio segundo. Repite con buena luz y sin tapar el objeto.'};
  const mean = (f: (p: Sample) => number) => points.reduce((s, p) => s + f(p), 0) / points.length;
  const t0 = mean(p => p.time), x0 = mean(p => p.x), y0 = mean(p => p.y);
  const stt = points.reduce((s, p) => s + (p.time - t0) ** 2, 0);
  const vx = points.reduce((s, p) => s + (p.time - t0) * (p.x - x0), 0) / stt;
  const vy = points.reduce((s, p) => s + (p.time - t0) * (p.y - y0), 0) / stt;
  const rss = points.reduce((s, p) => s + (p.x - x0 - vx * (p.time - t0)) ** 2 + (p.y - y0 - vy * (p.time - t0)) ** 2, 0);
  const sigmaPos = Math.sqrt(rss / (2 * (points.length - 2))); // dispersión por eje respecto a la recta
  const speed = Math.hypot(vx, vy);
  // Incertidumbre: estadística (pendiente) + sistemática (escala de la calibración, por la marca de control).
  const statistical = sigmaPos / Math.sqrt(stt);
  const systematic = speed * calibration.residual / Math.min(calibration.width, calibration.height);
  const sigma = Math.hypot(statistical, systematic);
  // Ruido de medida robusto (MAD): los saltos del detector no deben inflar su propia tolerancia.
  const abs = points.flatMap(p => [Math.abs(p.x - x0 - vx * (p.time - t0)), Math.abs(p.y - y0 - vy * (p.time - t0))]).sort((m, n) => m - n);
  const robust = 1.4826 * abs[Math.floor(abs.length / 2)]!;
  const {smoothed, outliers} = kalmanSmooth(points, Math.max(robust, 0.002));
  if (outliers > 0.1) return {valid: false, reason: 'Las detecciones saltan demasiado (no encajan con un movimiento suave). Usa un objeto con más contraste.'};
  if (sigma > 0.5 * speed && speed > 0.02) return {valid: false, reason: 'La incertidumbre supera la mitad de la velocidad medida: la medida no es útil.'};
  const path = points.slice(1).reduce((s, p, i) => s + Math.hypot(p.x - points[i]!.x, p.y - points[i]!.y), 0);
  const peak = Math.max(...smoothed.map(s => Math.hypot(s.vx, s.vy)));
  return {valid: true, speed, sigma, peak, path, duration, samples: points.length, outliers,
    smoothed: smoothed.map(({time, x, y}) => ({time, x, y}))};
}

export interface TrackCandidate {id: number; label: string; box: {x: number; y: number; w: number; h: number}}

/** Punto de apoyo estimado de una caja normalizada sobre el plano (centro de la base). */
export const contactPoint = (box: {x: number; y: number; w: number; h: number}): Pt => ({x: box.x + box.w / 2, y: box.y + box.h});

/**
 * Busca la pista seguida en el fotograma actual. Si el detector asignó brevemente otro ID al mismo objeto,
 * reengancha la pista más cercana dentro del plano calibrado (distancia normalizada <= maxDist), priorizando misma etiqueta.
 */
export function reacquireTrack<T extends TrackCandidate>(
  list: T[],
  currentId: number | null,
  lastContact: Pt | null,
  lastLabel: string | null,
  inside: (p: Pt) => boolean,
  maxDist = 0.14,
): T | null {
  if (currentId !== null) {
    const direct = list.find(t => t.id === currentId);
    if (direct) return direct;
  }
  if (!lastContact) return null;
  let best: {track: T; score: number} | null = null;
  for (const t of list) {
    const p = contactPoint(t.box);
    if (!inside(p)) continue;
    const dist = Math.hypot(p.x - lastContact.x, p.y - lastContact.y);
    if (dist > maxDist) continue;
    const penalty = lastLabel && t.label !== lastLabel ? 0.04 : 0;
    const score = dist + penalty;
    if (!best || score < best.score) best = {track: t, score};
  }
  return best?.track ?? null;
}

/** Convierte m/s a km/h. */
export const toKmh = (ms: number) => ms * 3.6;
