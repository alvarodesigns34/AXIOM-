/**
 * Movimiento global de la cámara (egomovimiento) entre dos fotogramas, para separarlo del movimiento propio de los
 * objetos.
 *
 * Método: emparejamiento de bloques de grueso a fino sobre una rejilla de luminancia pequeña. Para cada desplazamiento
 * candidato se compara la zona común de los dos fotogramas con la diferencia absoluta media, después de restar a cada
 * fotograma su media (así un cambio de luz global no parece movimiento). Primero se busca en una rejilla reducida a la
 * mitad con un radio amplio y después se refina en la rejilla completa alrededor del mejor desplazamiento.
 *
 * Solo estima traslación (paneo e inclinación). No modela zoom ni rotación: en esos casos la confianza baja y el
 * llamador no debe compensar. Todo trabaja con fracciones del ancho y del alto, no con píxeles.
 */

export interface LumaGrid {w: number; h: number; data: Float32Array}

export interface GlobalShift {
  /** Desplazamiento del contenido de la imagen, en fracción del ancho (positivo: la escena se mueve a la derecha). */
  dx: number;
  /** Desplazamiento del contenido, en fracción del alto (positivo: hacia abajo). */
  dy: number;
  /** Error medio del mejor alineamiento (0..255). */
  residual: number;
  /** Error medio sin desplazar (0..255). */
  residualStill: number;
  /**
   * 0..1: cuánto explica la traslación la diferencia entre fotogramas. 0 si no hay textura suficiente o si desplazar
   * no mejora al fotograma quieto. Solo por encima de MIN_CONFIDENCE se considera movimiento de cámara.
   */
  confidence: number;
  /**
   * Error del mejor alineamiento dividido entre la textura del fotograma (desviación típica). Una traslación real deja
   * un error pequeño frente a la textura; un corte de escena, no aunque algún desplazamiento lo reduzca un poco.
   */
  alignment: number;
  /**
   * −1..1: bloques que respaldan el desplazamiento menos los que lo contradicen, en novenos (ver `blockSupport`).
   * Si la textura quieta del fondo lo contradice, el «mejor desplazamiento» sigue a un objeto y no a la cámara.
   */
  spread?: number;
}

export const MIN_CONFIDENCE = 0.35;
/** Máximo de `alignment` para aceptar una traslación (en fotos reales: paneos ≤ 0,36 y cortes ≥ 0,48). */
export const MAX_ALIGNMENT = 0.42;
/** Por debajo de esta desviación típica de luminancia (0..255) la imagen es demasiado uniforme para medir. */
const MIN_TEXTURE = 4;

/**
 * Respaldo del desplazamiento por bloques (rejilla 3×3 sobre el fotograma nuevo). En cada bloque, desplazar puede
 * mejorar el error (lo respalda: contenido que se movió con la cámara), empeorarlo (lo contradice: textura que
 * siguió quieta, típico de un objeto que se mueve sobre un fondo fijo) o no cambiarlo (bloque sin información: cielo,
 * pared lisa o ruido del sensor). Devuelve `support - contradict` en novenos: > 0 cuando lo respaldan más bloques de
 * los que lo contradicen.
 *
 * Límite conocido: con un fondo totalmente liso, un objeto que se mueve y un paneo sobre una escena casi sin textura
 * son indistinguibles en la imagen; ahí no hay bloques que contradigan y se interpreta como movimiento de cámara.
 */
export function blockSupport(a: Float32Array, b: Float32Array, w: number, h: number, sx: number, sy: number): number {
  const still = new Float64Array(9), moved = new Float64Array(9), n = new Uint32Array(9);
  const x0 = Math.max(0, sx), x1 = Math.min(w, w + sx);
  const y0 = Math.max(0, sy), y1 = Math.min(h, h + sy);
  for (let y = y0; y < y1; y++) {
    const by = Math.min(2, Math.floor((y * 3) / h)) * 3;
    for (let x = x0; x < x1; x++) {
      const k = by + Math.min(2, Math.floor((x * 3) / w));
      const v = b[y * w + x]!;
      still[k] = still[k]! + Math.abs(v - a[y * w + x]!);
      moved[k] = moved[k]! + Math.abs(v - a[(y - sy) * w + x - sx]!);
      n[k] = n[k]! + 1;
    }
  }
  let net = 0;
  for (let k = 0; k < 9; k++) {
    if (n[k]! < 4) continue;
    const es = still[k]! / n[k]!, em = moved[k]! / n[k]!;
    if (em < es * 0.8 && es - em > 0.5) net++;
    else if (em > es * 1.25 && em - es > 0.5) net--;
  }
  return net / 9;
}

function centered(g: LumaGrid): Float32Array {
  let s = 0;
  for (let i = 0; i < g.data.length; i++) s += g.data[i]!;
  const m = s / Math.max(1, g.data.length);
  const out = new Float32Array(g.data.length);
  for (let i = 0; i < g.data.length; i++) out[i] = g.data[i]! - m;
  return out;
}

function std(a: Float32Array): number {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i]! * a[i]!;
  return Math.sqrt(s / Math.max(1, a.length));
}

/** Error medio en la zona común cuando el contenido de `b` está desplazado (sx, sy) celdas respecto de `a`. */
function sad(a: Float32Array, b: Float32Array, w: number, h: number, sx: number, sy: number): number {
  const x0 = Math.max(0, sx), x1 = Math.min(w, w + sx);
  const y0 = Math.max(0, sy), y1 = Math.min(h, h + sy);
  // Zona común mínima: la mitad de cada eje (evita que un desplazamiento enorme gane por comparar dos celdas).
  if (x1 - x0 < w / 2 || y1 - y0 < h / 2) return Infinity;
  let s = 0, n = 0;
  for (let y = y0; y < y1; y++) {
    const rb = y * w, ra = (y - sy) * w;
    for (let x = x0; x < x1; x++) {
      s += Math.abs(b[rb + x]! - a[ra + x - sx]!);
      n++;
    }
  }
  return s / n;
}

function halve(g: Float32Array, w: number, h: number): {data: Float32Array; w: number; h: number} {
  const hw = Math.floor(w / 2), hh = Math.floor(h / 2);
  const out = new Float32Array(hw * hh);
  for (let y = 0; y < hh; y++) {
    for (let x = 0; x < hw; x++) {
      const i = 2 * y * w + 2 * x;
      out[y * hw + x] = (g[i]! + g[i + 1]! + g[i + w]! + g[i + w + 1]!) / 4;
    }
  }
  return {data: out, w: hw, h: hh};
}

function best(a: Float32Array, b: Float32Array, w: number, h: number, cx: number, cy: number, r: number) {
  let bx = cx, by = cy, be = Infinity;
  for (let sy = cy - r; sy <= cy + r; sy++) {
    for (let sx = cx - r; sx <= cx + r; sx++) {
      const e = sad(a, b, w, h, sx, sy);
      // A igualdad de error, el desplazamiento más corto (no inventa movimiento en zonas sin textura).
      if (e < be - 1e-9 || (Math.abs(e - be) <= 1e-9 && Math.hypot(sx, sy) < Math.hypot(bx, by))) {
        be = e; bx = sx; by = sy;
      }
    }
  }
  return {sx: bx, sy: by, err: be};
}

/** Estima la traslación global entre dos rejillas del mismo tamaño. `maxShift` es la fracción máxima por eje. */
export function estimateGlobalShift(prev: LumaGrid, next: LumaGrid, maxShift = 0.25): GlobalShift {
  const {w, h} = prev;
  const none: GlobalShift = {dx: 0, dy: 0, residual: 0, residualStill: 0, confidence: 0, alignment: 1};
  if (next.w !== w || next.h !== h || w < 8 || h < 6) return none;
  const a = centered(prev), b = centered(next);
  const still = sad(a, b, w, h, 0, 0);
  const textura = std(b);
  if (std(a) < MIN_TEXTURE || textura < MIN_TEXTURE) return {...none, residualStill: still};
  const ha = halve(a, w, h), hb = halve(b, w, h);
  const r = Math.max(1, Math.round(maxShift * ha.w));
  const coarse = best(ha.data, hb.data, ha.w, ha.h, 0, 0, r);
  const fine = best(a, b, w, h, coarse.sx * 2, coarse.sy * 2, 2);
  const err = Math.min(fine.err, still);
  const moved = fine.err < still;
  // Refinamiento subcelda: parábola por el error en los vecinos de cada eje (vértice acotado a ±0,5 celdas).
  const sub = (em: number, e0: number, ep: number) => {
    const den = em - 2 * e0 + ep;
    return Number.isFinite(den) && den > 1e-9 ? Math.max(-0.5, Math.min(0.5, (em - ep) / (2 * den))) : 0;
  };
  const sx = moved ? fine.sx + sub(sad(a, b, w, h, fine.sx - 1, fine.sy), fine.err, sad(a, b, w, h, fine.sx + 1, fine.sy)) : 0;
  const sy = moved ? fine.sy + sub(sad(a, b, w, h, fine.sx, fine.sy - 1), fine.err, sad(a, b, w, h, fine.sx, fine.sy + 1)) : 0;
  // Confianza: mejora relativa del error al desplazar. Una escena que cambia sin moverse la cámara no mejora.
  // Si lo contradicen tantos bloques como lo respaldan (fondo quieto con textura), no es la cámara (confianza 0).
  const spread = moved ? blockSupport(a, b, w, h, fine.sx, fine.sy) : 0;
  const confidence = still > 1e-6 && moved && spread > 0 ? Math.max(0, Math.min(1, (still - err) / still)) : 0;
  return {dx: sx / w, dy: sy / h, residual: err, residualStill: still, confidence, alignment: err / textura, spread};
}

/** La estimación es fiable para alinear (aunque el desplazamiento sea pequeño): confianza y alineamiento suficientes. */
export function isReliableShift(s: GlobalShift): boolean {
  return s.confidence >= MIN_CONFIDENCE && s.alignment <= MAX_ALIGNMENT;
}

/** Movimiento de cámara significativo: confianza suficiente, buen alineamiento y más de media celda de desplazamiento. */
export function isCameraMotion(s: GlobalShift, w: number, h: number): boolean {
  return s.confidence >= MIN_CONFIDENCE && s.alignment <= MAX_ALIGNMENT && Math.hypot(s.dx * w, s.dy * h) >= 0.5;
}

/** Descripción en español de la dirección del movimiento de la cámara (opuesta al desplazamiento del contenido). */
export function describeCameraMotion(s: {dx: number; dy: number}): string {
  const partes: string[] = [];
  if (Math.abs(s.dx) >= Math.abs(s.dy) * 0.5 && Math.abs(s.dx) > 0) partes.push(s.dx < 0 ? 'paneo a la derecha' : 'paneo a la izquierda');
  if (Math.abs(s.dy) >= Math.abs(s.dx) * 0.5 && Math.abs(s.dy) > 0) partes.push(s.dy < 0 ? 'inclinación hacia abajo' : 'inclinación hacia arriba');
  return partes.join(' y ') || 'sin desplazamiento';
}

/**
 * Acumula el desplazamiento de la cámara para referir posiciones a la escena. Un punto quieto en la escena conserva
 * sus coordenadas de escena aunque se mueva en la imagen.
 */
export class CameraTrack {
  /** Desplazamiento acumulado del contenido (fracciones). */
  offsetX = 0;
  offsetY = 0;
  /** Fotogramas en los que se compensó movimiento de cámara. */
  compensated = 0;
  private prev: LumaGrid | null = null;

  /** Añade un fotograma; devuelve la estimación respecto del anterior (o null en el primero). */
  push(grid: LumaGrid): GlobalShift | null {
    const prev = this.prev;
    this.prev = grid;
    if (!prev) return null;
    const s = estimateGlobalShift(prev, grid);
    if (isCameraMotion(s, grid.w, grid.h)) {
      this.offsetX += s.dx;
      this.offsetY += s.dy;
      this.compensated++;
    }
    return s;
  }

  /** Coordenadas de escena de un punto de la imagen (fracciones), restando el desplazamiento acumulado. */
  toScene(x: number, y: number): {x: number; y: number} {
    return {x: x - this.offsetX, y: y - this.offsetY};
  }
}

/**
 * Desplaza una rejilla (sx, sy) celdas, igual que el contenido de la imagen, con interpolación bilineal para los
 * desplazamientos fraccionarios; las celdas que quedan al descubierto se rellenan con el fotograma actual.
 */
export function shiftGrid(grid: Float32Array, current: Float32Array, w: number, h: number, sx: number, sy: number): Float32Array {
  if (Math.abs(sx) < 1e-3 && Math.abs(sy) < 1e-3) return grid;
  const out = new Float32Array(current);
  for (let y = 0; y < h; y++) {
    const fy = y - sy;
    const y0 = Math.floor(fy), ty = fy - y0;
    if (y0 < 0 || y0 + 1 > h - 1 + (ty < 1e-6 ? 1 : 0)) continue;
    for (let x = 0; x < w; x++) {
      const fx = x - sx;
      const x0 = Math.floor(fx), tx = fx - x0;
      if (x0 < 0 || x0 + 1 > w - 1 + (tx < 1e-6 ? 1 : 0)) continue;
      const x1 = Math.min(w - 1, x0 + 1), y1 = Math.min(h - 1, y0 + 1);
      const v00 = grid[y0 * w + x0]!, v10 = grid[y0 * w + x1]!, v01 = grid[y1 * w + x0]!, v11 = grid[y1 * w + x1]!;
      out[y * w + x] = (v00 * (1 - tx) + v10 * tx) * (1 - ty) + (v01 * (1 - tx) + v11 * tx) * ty;
    }
  }
  return out;
}

/** Rejilla de luminancia de un lienzo (solo navegador). 48×36 equilibra coste (< 1 ms) y resolución (≈ 2 %). */
export function lumaGridFrom(source: CanvasImageSource, w = 48, h = 36): LumaGrid | null {
  try {
    const c = document.createElement('canvas');
    c.width = w;
    c.height = h;
    const ctx = c.getContext('2d', {willReadFrequently: true});
    if (!ctx) return null;
    ctx.drawImage(source, 0, 0, w, h);
    const px = ctx.getImageData(0, 0, w, h).data;
    const data = new Float32Array(w * h);
    for (let i = 0; i < data.length; i++) data[i] = 0.299 * px[i * 4]! + 0.587 * px[i * 4 + 1]! + 0.114 * px[i * 4 + 2]!;
    return {w, h, data};
  } catch {
    return null;
  }
}
