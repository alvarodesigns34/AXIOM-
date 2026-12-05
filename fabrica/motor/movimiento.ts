import {cholesky, derivada, inversa, punto, resolver, transpuesta, type Matriz} from './algebra.ts';
import {jacobianos, magnitud, type Calibracion, type Magnitud, type Punto, type Resultado, type Unidad} from './geometria.ts';

export type Modelo = 'reposo' | 'mru' | 'mrua' | 'proyectil' | 'pendulo';
export type Observacion = {t: Magnitud<'s'>; imagen: Punto<'px'>};
export type Ruido = {pixel: Magnitud<'px'>; tiempo: Magnitud<'s'>};
export type Intervalo<U extends Unidad = Unidad> = {
  valor: Magnitud<U>; sigma: Magnitud<U>; ic95: readonly [Magnitud<U>, Magnitud<U>]; unidad: U;
};
export type Ajuste = {
  modelo: Modelo; referencia: Magnitud<'s'>; parametros: Record<string, Intervalo>;
  covarianza: Matriz; ordenParametros: string[]; residuos: {t: Magnitud<'s'>; x: Magnitud<'m'>; y: Magnitud<'m'>}[];
  chi2: number; gradosLibertad: number; p: number; aic: number; velocidad?: Intervalo<'m/s'>;
};
export type Analisis = {ajustes: Ajuste[]; seleccion: Resultado<Modelo>; deltaAic: number | null;
  velocidadMedia: Intervalo<'m/s'>};

const G = 9.80665;
const Z95 = 1.959963984540054;
const XY = ['x', 'y'];
const base = [{nombre: 'x', unidad: 'm'}, {nombre: 'y', unidad: 'm'}] as const;
const velocidades = [{nombre: 'vx', unidad: 'm/s'}, {nombre: 'vy', unidad: 'm/s'}] as const;
const aceleraciones = [{nombre: 'ax', unidad: 'm/s²'}, {nombre: 'ay', unidad: 'm/s²'}] as const;
const oscilacion = [{nombre: 'A', unidad: 'm'}, {nombre: 'B', unidad: 'm'},
  {nombre: 'omega', unidad: 'rad/s'}, {nombre: 'gamma', unidad: '1/s'}] as const;

function intervalo<U extends Unidad>(x: number, varianza: number, unidad: U): Intervalo<U> {
  const s = Math.sqrt(Math.max(0, varianza));
  return {valor: magnitud(x, unidad), sigma: magnitud(s, unidad), unidad,
    ic95: [magnitud(x - Z95 * s, unidad), magnitud(x + Z95 * s, unidad)]};
}

function velocidadMedia(t: number[], j: ReturnType<typeof jacobianos>[], factor: Matriz[]): Intervalo<'m/s'> {
  const medio = t.reduce((s, v) => s + v, 0) / t.length, centro = t.map(v => v - medio);
  const varT = punto(centro, centro), c = centro.map(v => v / varT);
  const v = [0, 1].map(eje => punto(c, j.map(p => p.centro[eje]!)));
  const esquinas = [0, 1].map(eje => transpuesta(j.map(p => p.esquinas[eje]!)).map(f => punto(c, f)));
  const cov = (a: number, b: number) => punto(esquinas[a]!, esquinas[b]!)
    + factor.reduce((s, f, i) => s + c[i]! ** 2 * punto(f[a]!, f[b]!), 0);
  return intervaloRapidez(v[0]!, v[1]!, cov(0, 0), cov(0, 1), cov(1, 1));
}

function intervaloRapidez(x: number, y: number, a: number, b: number, d: number): Intervalo<'m/s'> {
  const rapidez = Math.hypot(x, y);
  // Cerca de cero la norma no se aproxima bien por una variable normal.
  const varMax = (a + d + Math.hypot(a - d, 2 * b)) / 2;
  const radio95 = Math.sqrt(5.991464547 * Math.max(0, varMax));
  if (rapidez <= radio95) {
    return {...intervalo(rapidez, varMax, 'm/s'),
      ic95: [magnitud(0, 'm/s'), magnitud(rapidez + radio95, 'm/s')]};
  }
  return intervalo(rapidez, (x * x * a + 2 * x * y * b + y * y * d) / rapidez ** 2, 'm/s');
}

/** Aplica la inversa de D + UUᵀ sin materializar la covarianza de todos los fotogramas. */
function pesos(bloques: number[][], u: Matriz) {
  const independiente = (z: number[]) => bloques.flatMap(([a, b, d], i) => [
    a! * z[2 * i]! + b! * z[2 * i + 1]!, b! * z[2 * i]! + d! * z[2 * i + 1]!,
  ]);
  const ut = transpuesta(u), dut = ut.map(independiente);
  const sistem = cholesky(ut.map((f, i) => dut.map((g, j) => punto(f, g) + +(i === j))));
  return (z: number[]) => {
    const dz = independiente(z);
    const correccion = resolver(sistem, ut.map(f => punto(f, dz)));
    return dz.map((v, i) => v - dut.reduce((s, f, j) => s + f[i]! * correccion[j]!, 0));
  };
}
type Peso = ReturnType<typeof pesos>;

function normal(j: Matriz, r: number[], peso: Peso) {
  const jt = transpuesta(j), wr = peso(r), wj = jt.map(peso);
  return {a: jt.map(f => wj.map(g => punto(f, g))), b: jt.map(f => punto(f, wr))};
}

function lineal(modelo: Exclude<Modelo, 'pendulo'>, t: number[], z: number[], peso: Peso) {
  const orden = modelo === 'reposo' ? 0 : modelo === 'mrua' ? 2 : 1;
  const j = t.flatMap(v => XY.map((_, i) => [1, v, v * v / 2].slice(0, orden + 1)
    .flatMap(a => i === 0 ? [a, 0] : [0, a])));
  const corregido = z.map((v, i) => v + (modelo === 'proyectil' && i % 2 ? .5 * G * t[i >> 1]! ** 2 : 0));
  const {a, b} = normal(j, corregido, peso), l = cholesky(a), p = resolver(l, b);
  return {p, cov: inversa(l), r: corregido.map((v, i) => v - punto(j[i]!, p))};
}

/** Aproximación de ángulo pequeño, amortiguada. omega es la frecuencia angular amortiguada. */
function predecirPendulo(p: number[], t: number[]): number[] {
  const [x, y, a, b, w, gamma] = p;
  const curva = (w! ** 2 + gamma! ** 2) / (2 * G);
  return t.flatMap(u => {
    const d = Math.exp(-gamma! * u) * (a! * Math.cos(w! * u) + b! * Math.sin(w! * u));
    return [x! + d, y! + curva * d * d];
  });
}

function inicialPendulo(t: number[], z: number[]) {
  // Se busca una frecuencia de arranque con un ajuste armónico de la coordenada horizontal.
  const x = t.map((_, i) => z[2 * i]!);
  const mediaY = t.reduce((s, _, i) => s + z[2 * i + 1]!, 0) / t.length;
  const ancho = t.at(-1)! - t[0]!;
  const paso = Math.min(.38, Math.PI / (7 * ancho));
  let mejor = {error: Infinity, p: [] as number[]};
  const omegaMax = Math.min(20, Math.PI / Math.max(...t.slice(1).map((u, j) => u - t[j]!)));
  for (let w = 1; w <= omegaMax; w += paso) {
    const f = t.map(u => [1, Math.cos(w * u), Math.sin(w * u)]);
    const n = normal(f, x, x => x);
    const [c, a, b] = resolver(cholesky(n.a), n.b);
    const error = x.reduce((s, v, i) => s + (v - punto(f[i]!, [c!, a!, b!])) ** 2, 0);
    if (error < mejor.error) mejor = {error, p: [c!, mediaY, a!, b!, w, .03]};
  }
  if (!mejor.p.length) throw new RangeError('Frecuencia sin resolver');
  return mejor.p;
}

function pendulo(t: number[], z: number[], peso: Peso) {
  const f = (p: number[]) => predecirPendulo(p, t);
  const residual = (p: number[]) => f(p).map((v, i) => z[i]! - v);
  const chi = (r: number[]) => punto(r, peso(r));
  let p = inicialPendulo(t, z), r = residual(p), error = chi(r), lambda = 1e-3;
  let converge = false;
  for (let vuelta = 0; vuelta < 32; vuelta++) {
    const {a, b} = normal(derivada(f, p), r, peso);
    const amortiguada = a.map((fila, i) => fila.map((v, j) => i === j ? v * (1 + lambda) : v));
    const delta = resolver(cholesky(amortiguada), b);
    if (Math.hypot(...delta) < 1e-8 * (1 + Math.hypot(...p))) {
      converge = true;
      break;
    }
    const q = p.map((v, i) => v + delta[i]!);
    if (q[4]! < 1 || q[4]! > 20 || Math.abs(q[5]!) > 3) {
      lambda *= 8;
      continue;
    }
    const s = residual(q), nuevo = chi(s);
    if (nuevo < error) {
      p = q; r = s;
      converge = (error - nuevo) < 1e-9 * (1 + error);
      error = nuevo;
      lambda = Math.max(1e-8, lambda / 4);
      if (converge) break;
    } else lambda *= 8;
  }
  if (!converge) throw new RangeError('Péndulo sin convergencia');
  // La aproximación usa |theta| pequeño y la frecuencia debe ser identificable.
  const longitud = G / (p[4]! ** 2 + p[5]! ** 2);
  const posiciones = f(p);
  if (t.some((_, i) => Math.abs(posiciones[2 * i]! - p[0]!) / longitud > .35)) {
    throw new RangeError('Ángulo fuera de la aproximación');
  }
  const {a} = normal(derivada(f, p), r, peso);
  const cov = inversa(cholesky(a));
  if (Math.sqrt(cov[4]![4]!) > .5 * p[4]!) throw new RangeError('Frecuencia sin resolver');
  return {p, cov, r};
}

/** Cola de chi-cuadrado por gamma incompleta, con serie o fracción continua. */
function colaChi2(chi2: number, gl: number): number {
  const a = gl / 2, x = chi2 / 2;
  if (x <= 0) return 1;
  // gl es entero. Γ(n/2) se obtiene con recurrencia desde Γ(1) o Γ(1/2).
  let logGamma = gl % 2 ? Math.log(Math.PI) / 2 : 0;
  for (let k = gl % 2 ? .5 : 1; k < a; k++) logGamma += Math.log(k);
  const factor = Math.exp(a * Math.log(x) - x - logGamma);
  if (x < a + 1) {
    let v = 1 / a, suma = v;
    for (let k = 1; k <= 300; k++) {
      v *= x / (a + k);
      suma += v;
      if (Math.abs(v) < 1e-14 * suma) break;
    }
    return Math.max(0, 1 - factor * suma);
  }
  let b = x + 1 - a, c = 1e300, d = 1 / b, h = d;
  for (let k = 1; k <= 300; k++) {
    const an = -k * (k - a);
    b += 2;
    d = 1 / (an * d + b || 1e-300);
    c = b + an / c || 1e-300;
    const paso = d * c;
    h *= paso;
    if (Math.abs(paso - 1) < 1e-14) break;
  }
  return Math.min(1, Math.max(0, factor * h));
}

function detallar(modelo: Modelo, t: number[], tiempo: Observacion[], z: number[], peso: Peso,
  referencia: Magnitud<'s'>): Ajuste {
  const a = modelo === 'pendulo' ? pendulo(t, z, peso) : lineal(modelo, t, z, peso);
  const campos = modelo === 'reposo' ? base : modelo === 'pendulo' ? [...base, ...oscilacion]
    : modelo === 'mrua' ? [...base, ...velocidades, ...aceleraciones] : [...base, ...velocidades];
  const gl = z.length - a.p.length, chi2 = Math.max(0, punto(a.r, peso(a.r)));
  const resultado: Ajuste = {modelo, referencia, ordenParametros: campos.map(c => c.nombre),
    parametros: Object.fromEntries(campos.map((c, i) => [c.nombre, intervalo(a.p[i]!, a.cov[i]![i]!, c.unidad)])),
    covarianza: a.cov, chi2, gradosLibertad: gl, p: colaChi2(chi2, gl), aic: chi2 + 2 * a.p.length,
    residuos: tiempo.map((o, i) => ({t: o.t, x: magnitud(a.r[2 * i]!, 'm'), y: magnitud(a.r[2 * i + 1]!, 'm')}))};
  if (modelo !== 'reposo' && modelo !== 'pendulo') {
    resultado.velocidad = intervaloRapidez(a.p[2]!, a.p[3]!, a.cov[2]![2]!, a.cov[2]![3]!, a.cov[3]![3]!);
  }
  return resultado;
}

function ponderar(j: ReturnType<typeof jacobianos>[], t: number[], ruido: Ruido) {
  const n = j.length;
  const factor = j.map(({imagen}, i) => {
    // Una velocidad compartida evita alterar la verosimilitud relativa de los modelos.
    const k = Math.min(n - 1, i + 3), h = Math.max(0, i - 3);
    const local = [0, 1].map(eje => (j[k]!.centro[eje]! - j[h]!.centro[eje]!) / (t[k]! - t[h]!) * ruido.tiempo);
    return imagen.map((f, eje) => [...f.map(v => v * ruido.pixel), local[eje]!]);
  });
  const bloques = factor.map(([x, y]) => {
    const a = punto(x!, x!), b = punto(x!, y!), d = punto(y!, y!), det = a * d - b * b;
    if (!(det > 0) || !Number.isFinite(det)) throw new RangeError('Ruido métrico singular');
    return [d / det, -b / det, a / det];
  });
  return {factor, peso: pesos(bloques, j.flatMap(q => q.esquinas))};
}

/** Encuentra la escala de píxel que da χ²/gl = 1 para los residuos del ajuste inicial. */
export function escalarRuidoPixel(cal: Calibracion, observaciones: Observacion[],
  ruido: Ruido, ajuste: Ajuste, suelo: Magnitud<'px'>): Magnitud<'px'> {
  const t = observaciones.map(o => o.t - ajuste.referencia);
  const j = observaciones.map(o => jacobianos(cal, o.imagen));
  const residuo = ajuste.residuos.flatMap(r => [r.x, r.y]);
  const exceso = (px: number) => punto(residuo,
    ponderar(j, t, {...ruido, pixel: magnitud(px, 'px')}).peso(residuo)) - ajuste.gradosLibertad;
  if (exceso(suelo) <= 0) return suelo;
  let a = Number(suelo), b = Math.max(2 * a, ruido.pixel);
  for (let i = 0; i < 24 && exceso(b) > 0; i++) b *= 2;
  for (let i = 0; i < 16; i++) {
    const mitad = (a + b) / 2;
    if (exceso(mitad) > 0) a = mitad;
    else b = mitad;
  }
  return magnitud(b, 'px');
}

const submodelos: Partial<Record<Modelo, readonly Modelo[]>> = {
  mru: ['reposo'], mrua: ['reposo', 'mru', 'proyectil'],
};

function contrastarAnidados(ajustes: Ajuste[]) {
  return ajustes.filter(complejo => !ajustes.some(simple => (
    submodelos[complejo.modelo]?.includes(simple.modelo) && simple.p >= .01
    && simple.chi2 - complejo.chi2 <= (simple.gradosLibertad - complejo.gradosLibertad === 4
      ? 9.487729037 : 5.991464547)
  )));
}

export function analizar(cal: Calibracion | null, observaciones: Observacion[], ruido: Ruido,
  opciones: {planoVertical?: boolean; seleccionAnidada?: boolean} = {}): Resultado<Analisis> {
  if (!cal) return {ok: false, motivo: 'sin_escala'};
  if (observaciones.length < 8 || !(ruido.pixel > 0) || !(ruido.tiempo >= 0)
    || ![ruido.pixel, ruido.tiempo].every(Number.isFinite)
    || observaciones.some((o, i) => ![o.t, ...o.imagen].every(Number.isFinite)
       || (i > 0 && o.t <= observaciones[i - 1]!.t))) return {ok: false, motivo: 'observaciones_o_ruido_invalidos'};
  try {
    const referencia = magnitud((observaciones[0]!.t + observaciones[observaciones.length - 1]!.t) / 2, 's');
    const t = observaciones.map(o => o.t - referencia);
    const j = observaciones.map(o => jacobianos(cal, o.imagen));
    const z = j.flatMap(q => q.centro);
    const {factor, peso} = ponderar(j, t, ruido);
    const modelos: Modelo[] = opciones.planoVertical
      ? ['reposo', 'mru', 'mrua', 'proyectil', 'pendulo'] : ['reposo', 'mru', 'mrua'];
    const ajustes = modelos.flatMap(modelo => {
      try { return [detallar(modelo, t, observaciones, z, peso, referencia)]; }
      catch (e) { if (modelo !== 'pendulo' || !(e instanceof RangeError)) throw e; return []; }
    }).sort((a, b) => a.aic - b.aic);
    const [mejor, segundo] = opciones.seleccionAnidada ? contrastarAnidados(ajustes) : ajustes;
    const deltaAic = segundo ? segundo.aic - mejor!.aic : null;
    const seleccion: Resultado<Modelo> = mejor!.p < .01 ? {ok: false, motivo: 'mal_ajuste'}
      : deltaAic !== null && deltaAic < 2 ? {ok: false, motivo: 'aic_ambiguo'} : {ok: true, valor: mejor!.modelo};
    return {ok: true, valor: {ajustes, seleccion, deltaAic, velocidadMedia: velocidadMedia(t, j, factor)}};
  } catch (e) {
    if (!(e instanceof RangeError)) throw e;
    return {ok: false, motivo: 'ajuste_no_identificable'};
  }
}
