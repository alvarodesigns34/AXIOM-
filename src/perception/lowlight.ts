// Percepción con poca luz (noche, farolas, interiores en penumbra).
// Puro y sin DOM obligatorio: se prueba en Node y se aplica en el navegador sobre ImageData.
//
// Qué hace, en este orden, solo cuando la escena es oscura:
// 1. Estiramiento robusto de niveles por percentiles (p1 → 0, p99.5 → 255) con ganancia máxima limitada,
//    para no convertir el ruido del sensor en «objetos».
// 2. Gamma adaptativa que lleva la mediana de luminancia a un nivel de día (~0,42).
// 3. Balance de blancos «mundo gris» parcial: compensa el naranja de las farolas de sodio y el azul de los LED
//    sin destruir el color real de los objetos (intensidad 0,75, ganancias acotadas).
// 4. Reducción de ruido opcional (media 3×3 ponderada por similitud) solo si la ganancia es alta.
// Todo se resume en una LUT por canal: aplicar el realce a un fotograma de 640 px cuesta ~2–4 ms.

export interface LumaStats {
  mean: number;
  p01: number;
  p50: number;
  p99: number;
  /** Medias por canal (para el balance de blancos). */
  r: number; g: number; b: number;
  /** Fracción de píxeles casi negros (< 16). */
  darkFraction: number;
}

export interface EnhancePlan {
  /** True si la escena es lo bastante oscura como para realzarla. */
  active: boolean;
  /** Nivel de oscuridad 0 (día) … 1 (casi negro), para la interfaz y la telemetría. */
  darkness: number;
  gain: number;
  gamma: number;
  wb: [number, number, number];
  lut: [Uint8Array, Uint8Array, Uint8Array] | null;
  denoise: boolean;
}

const luma = (r: number, g: number, b: number) => 0.299 * r + 0.587 * g + 0.114 * b;

/** Estadísticas de luminancia con histograma (submuestreo `step` para ir rápido en fotogramas grandes). */
export function measureLuma(rgba: Uint8ClampedArray | Uint8Array, width: number, height: number, step = 1): LumaStats {
  const hist = new Uint32Array(256);
  let n = 0, sr = 0, sg = 0, sb = 0, sum = 0, dark = 0;
  for (let y = 0; y < height; y += step) {
    for (let x = 0; x < width; x += step) {
      const i = (y * width + x) * 4;
      const r = rgba[i]!, g = rgba[i + 1]!, b = rgba[i + 2]!;
      const l = luma(r, g, b);
      hist[Math.min(255, Math.round(l))]!++;
      sr += r; sg += g; sb += b; sum += l; n++;
      if (l < 16) dark++;
    }
  }
  if (!n) return {mean: 0, p01: 0, p50: 0, p99: 0, r: 0, g: 0, b: 0, darkFraction: 1};
  const pct = (q: number) => {
    const target = q * n;
    let acc = 0;
    for (let v = 0; v < 256; v++) { acc += hist[v]!; if (acc >= target) return v; }
    return 255;
  };
  return {mean: sum / n, p01: pct(0.01), p50: pct(0.5), p99: pct(0.995), r: sr / n, g: sg / n, b: sb / n, darkFraction: dark / n};
}

/** ¿Es una escena con poca luz? (media o mediana bajas, o casi todo el rango comprimido abajo). */
export function isLowLight(s: LumaStats): boolean {
  return s.mean < 72 || s.p50 < 60 || (s.p99 < 150 && s.mean < 95);
}

/** Calcula el plan de realce (LUT por canal) a partir de las estadísticas del fotograma. */
export function planEnhancement(s: LumaStats, opts: {maxGain?: number; targetMedian?: number; wbStrength?: number} = {}): EnhancePlan {
  const maxGain = opts.maxGain ?? 4.5;
  const target = opts.targetMedian ?? 0.42;
  const wbStrength = opts.wbStrength ?? 0.75;
  const darkness = Math.max(0, Math.min(1, (95 - s.mean) / 85));
  if (!isLowLight(s)) return {active: false, darkness, gain: 1, gamma: 1, wb: [1, 1, 1], lut: null, denoise: false};

  const black = Math.min(s.p01, 40) * 0.8;
  const span = Math.max(12, s.p99 - black);
  const gain = Math.min(maxGain, 255 / span);
  // Mediana tras el estiramiento, normalizada a [0, 1].
  const medianStretched = Math.max(0.02, Math.min(0.98, ((s.p50 - black) * gain) / 255));
  // Gamma para llevar la mediana al objetivo; acotada para no lavar la imagen ni posterizar.
  const gamma = Math.max(0.38, Math.min(1, Math.log(target) / Math.log(medianStretched)));

  // Balance de blancos mundo gris parcial (las farolas de sodio dan R ≫ B).
  const grey = (s.r + s.g + s.b) / 3 || 1;
  const wb = [s.r, s.g, s.b].map(c => {
    const full = grey / Math.max(1, c);
    const g = 1 + (full - 1) * wbStrength;
    return Math.max(0.65, Math.min(1.8, g));
  }) as [number, number, number];

  const lut: [Uint8Array, Uint8Array, Uint8Array] = [new Uint8Array(256), new Uint8Array(256), new Uint8Array(256)];
  for (let c = 0; c < 3; c++) {
    for (let v = 0; v < 256; v++) {
      // Primero se equilibra el color (así ningún canal cae bajo el punto negro), después se estiran los niveles.
      const balanced = v * wb[c]!;
      const stretched = Math.max(0, Math.min(1, ((balanced - black) * gain) / 255));
      lut[c]![v] = Math.round(Math.pow(stretched, gamma) * 255);
    }
  }
  return {active: true, darkness, gain, gamma, wb, lut, denoise: gain / gamma > 2.2};
}

/** Aplica la LUT (y la reducción de ruido si procede) sobre píxeles RGBA, en el sitio. */
export function applyEnhancement(rgba: Uint8ClampedArray | Uint8Array, width: number, height: number, plan: EnhancePlan): void {
  if (!plan.active || !plan.lut) return;
  const [lr, lg, lb] = plan.lut;
  for (let i = 0; i < rgba.length; i += 4) {
    rgba[i] = lr[rgba[i]!]!;
    rgba[i + 1] = lg[rgba[i + 1]!]!;
    rgba[i + 2] = lb[rgba[i + 2]!]!;
  }
  // El ruido se quita DESPUÉS de aclarar: en la imagen oscura los bordes reales son diferencias de pocos niveles y
  // un filtro previo los borraría. La tolerancia se adapta al ruido medido tras el realce.
  if (plan.denoise) {
    const sigma = estimateNoise(rgba, width, height);
    if (sigma > 3) {
      const tol = Math.max(10, Math.min(44, sigma * 2.4));
      denoise3x3(rgba, width, height, tol);
      if (sigma > 12) denoise3x3(rgba, width, height, tol);
    }
  }
}

/**
 * Estimación robusta del ruido (σ en niveles de luminancia): mediana de |diferencia horizontal| entre vecinos,
 * dominada por las zonas lisas (los bordes son minoría y no mueven la mediana).
 */
export function estimateNoise(rgba: Uint8ClampedArray | Uint8Array, width: number, height: number): number {
  const hist = new Uint32Array(256);
  let n = 0;
  const step = Math.max(1, Math.floor(Math.sqrt((width * height) / 20000)));
  for (let y = 0; y < height; y += step) {
    for (let x = 0; x + 1 < width; x += step) {
      const i = (y * width + x) * 4;
      const d = Math.abs(luma(rgba[i]!, rgba[i + 1]!, rgba[i + 2]!) - luma(rgba[i + 4]!, rgba[i + 5]!, rgba[i + 6]!));
      hist[Math.min(255, Math.round(d))]!++;
      n++;
    }
  }
  let acc = 0;
  for (let v = 0; v < 256; v++) { acc += hist[v]!; if (acc >= n / 2) return (1.4826 * v) / Math.SQRT2; }
  return 0;
}

/**
 * Media 3×3 que preserva bordes: solo promedia vecinos cuya luminancia difiere poco del píxel central.
 * Atenúa el grano del sensor (que el realce amplifica) sin difuminar los contornos de los objetos.
 */
export function denoise3x3(rgba: Uint8ClampedArray | Uint8Array, width: number, height: number, tolerance = 14): void {
  const src = rgba.slice();
  for (let y = 1; y < height - 1; y++) {
    for (let x = 1; x < width - 1; x++) {
      const i = (y * width + x) * 4;
      const lc = luma(src[i]!, src[i + 1]!, src[i + 2]!);
      let r = 0, g = 0, b = 0, n = 0;
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const j = ((y + dy) * width + (x + dx)) * 4;
          if (Math.abs(luma(src[j]!, src[j + 1]!, src[j + 2]!) - lc) > tolerance) continue;
          r += src[j]!; g += src[j + 1]!; b += src[j + 2]!; n++;
        }
      }
      rgba[i] = r / n; rgba[i + 1] = g / n; rgba[i + 2] = b / n;
    }
  }
}

/**
 * Plan estable en vídeo: suaviza ganancia, gamma y balance entre fotogramas (media exponencial) para que el
 * realce no parpadee y no cree «cambios de escena» falsos en el observador.
 */
export class LowLightStabilizer {
  private stats: LumaStats | null = null;
  private alpha: number;
  constructor(alpha = 0.25) { this.alpha = alpha; }
  update(next: LumaStats): EnhancePlan {
    const a = this.alpha;
    const prev = this.stats;
    this.stats = prev ? {
      mean: prev.mean + (next.mean - prev.mean) * a,
      p01: prev.p01 + (next.p01 - prev.p01) * a,
      p50: prev.p50 + (next.p50 - prev.p50) * a,
      p99: prev.p99 + (next.p99 - prev.p99) * a,
      r: prev.r + (next.r - prev.r) * a,
      g: prev.g + (next.g - prev.g) * a,
      b: prev.b + (next.b - prev.b) * a,
      darkFraction: prev.darkFraction + (next.darkFraction - prev.darkFraction) * a,
    } : next;
    return planEnhancement(this.stats);
  }
  reset() { this.stats = null; }
}

/**
 * Normaliza una rejilla de luminancia (p. ej. 32×24 del observador o del análisis de vídeo) para que el
 * movimiento de noche tenga la misma escala que de día. Devuelve la misma rejilla si hay luz suficiente.
 */
export function normalizeLumaGrid(grid: Float32Array, ref?: {black: number; gain: number}): {grid: Float32Array; black: number; gain: number} {
  let black = ref?.black, gain = ref?.gain;
  if (black === undefined || gain === undefined) {
    const sorted = Array.from(grid).sort((a, b) => a - b);
    const p02 = sorted[Math.floor(sorted.length * 0.02)] ?? 0;
    const p98 = sorted[Math.floor(sorted.length * 0.98)] ?? 255;
    const mean = sorted.reduce((a, v) => a + v, 0) / Math.max(1, sorted.length);
    if (mean >= 72 && p98 >= 150) return {grid, black: 0, gain: 1};
    black = Math.min(p02, 40);
    gain = Math.min(3, 255 / Math.max(24, p98 - black));
  }
  if (gain <= 1.02) return {grid, black, gain};
  const out = new Float32Array(grid.length);
  for (let i = 0; i < grid.length; i++) out[i] = Math.max(0, Math.min(255, (grid[i]! - black) * gain));
  return {grid: out, black, gain};
}
