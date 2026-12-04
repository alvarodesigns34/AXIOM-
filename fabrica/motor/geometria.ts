import {ceros, derivada, gaussiana, menorAutovector, producto, punto, transpuesta, type Matriz} from './algebra.ts';

export type Unidad = 'px' | 'm' | 's' | 'm/s' | 'm/s²' | 'rad/s' | '1/s';
declare const marca: unique symbol;
export type Magnitud<U extends Unidad> = number & {readonly [marca]: U};
export const magnitud = <U extends Unidad>(valor: number, _unidad: U): Magnitud<U> => {
  if (!Number.isFinite(valor)) throw new RangeError('Magnitud no finita');
  return valor as Magnitud<U>;
};
export type Punto<U extends Unidad> = readonly [Magnitud<U>, Magnitud<U>];
export const coordenadas = <U extends Unidad>(x: number, y: number, u: U): Punto<U> =>
  [magnitud(x, u), magnitud(y, u)];
export type Resultado<T> = {ok: true; valor: T} | {ok: false; motivo: string};
export type Marca = {imagen: Punto<'px'>; plano: Punto<'m'>; sigma: Magnitud<'px'>};

export interface Calibracion {
  readonly imagenAPlano: Matriz;
  readonly covarianza: Matriz;
  readonly factor: Matriz;
  readonly errorReproyeccion: Magnitud<'px'>;
  readonly marcas: readonly Marca[];
  readonly pivote: number;
}

function normalizar(puntos: readonly (readonly number[])[]) {
  const centro = [0, 1].map(j => puntos.reduce((s, p) => s + p[j]!, 0) / puntos.length);
  const media = puntos.reduce((s, p) => s + Math.hypot(p[0]! - centro[0]!, p[1]! - centro[1]!), 0) / puntos.length;
  if (!(media > 0)) throw new RangeError('Puntos de calibración coincidentes');
  const k = Math.SQRT2 / media;
  return {xy: puntos.map(p => p.map((a, i) => k * (a - centro[i]!))),
    t: [[k, 0, -k * centro[0]!], [0, k, -k * centro[1]!], [0, 0, 1]],
    inv: [[1 / k, 0, centro[0]!], [0, 1 / k, centro[1]!], [0, 0, 1]]};
}

function dlt(origen: readonly (readonly number[])[], destino: readonly (readonly number[])[]): Matriz {
  const a = normalizar(origen), b = normalizar(destino);
  const sistema = a.xy.flatMap(([x, y], i) => {
    const [u, v] = b.xy[i]!;
    return [[x!, y!, 1, 0, 0, 0, -u! * x!, -u! * y!, -u!],
      [0, 0, 0, x!, y!, 1, -v! * x!, -v! * y!, -v!]];
  });
  const h = menorAutovector(producto(transpuesta(sistema), sistema));
  return producto(b.inv, producto([h.slice(0, 3), h.slice(3, 6), h.slice(6)], a.t));
}

function invertir(h: Matriz): Matriz {
  const [[a,b,c],[d,e,f],[g,i,j]] = h as [[number,number,number],[number,number,number],[number,number,number]];
  const inv = [[e*j-f*i,c*i-b*j,b*f-c*e],[f*g-d*j,a*j-c*g,c*d-a*f],[d*i-e*g,b*g-a*i,a*e-b*d]];
  if (Math.abs(punto(h[0]!, [inv[0]![0]!, inv[1]![0]!, inv[2]![0]!])) < 1e-20) {
    throw new RangeError('Homografía no invertible');
  }
  return inv; // El factor de escala se cancela al deshomogeneizar.
}

export function proyectar(h: Matriz, xy: readonly number[]): [number, number] {
  const p = [xy[0]!, xy[1]!, 1], z = punto(h[2]!, p);
  if (Math.abs(z) <= 1e-12 * Math.hypot(...h[2]!) * Math.hypot(...p)) {
    throw new RangeError('Punto en el horizonte proyectivo');
  }
  return [punto(h[0]!, p) / z, punto(h[1]!, p) / z];
}

function fijar(h: Matriz, pivote: number) {
  const f = h.flat();
  return f.map(v => v / f[pivote]!);
}

function matriz(h: number[]): Matriz {
  return [h.slice(0, 3), h.slice(3, 6), h.slice(6)];
}

export function calibrar(marcas: readonly Marca[] | null): Resultado<Calibracion> {
  if (!marcas) return {ok: false, motivo: 'sin_escala'};
  if (marcas.length < 4 || marcas.some(m => !(m.sigma >= 0) || ![...m.imagen, ...m.plano, m.sigma].every(Number.isFinite))) {
    return {ok: false, motivo: 'referencias_invalidas'};
  }
  try {
    const plano = marcas.map(m => m.plano), imagen = marcas.map(m => m.imagen);
    const directo = dlt(plano, imagen), inverso = invertir(directo);
    const pivote = inverso.flat().reduce((p, v, i, f) => Math.abs(v) > Math.abs(f[p]!) ? i : p, 0);
    const h = fijar(inverso, pivote);
    const sigmas = marcas.flatMap(m => [m.sigma, m.sigma]);
    const j = sigmas.some(v => v > 0) ? derivada(v => {
      const pt = marcas.map((_, i) => v.slice(i * 2, i * 2 + 2));
      return fijar(invertir(dlt(plano, pt)), pivote);
    }, imagen.flat()) : ceros(9, sigmas.length);
    const factor = j.map(f => f.map((v, i) => v * sigmas[i]!));
    const covarianza = producto(factor, transpuesta(factor));
    const suma = plano.reduce((a, p, k) => {
      const q = proyectar(directo, p);
      return a + (q[0] - imagen[k]![0]) ** 2 + (q[1] - imagen[k]![1]) ** 2;
    }, 0);
    return {ok: true, valor: {imagenAPlano: matriz(h), factor, covarianza, marcas, pivote,
      errorReproyeccion: magnitud(Math.sqrt(suma / plano.length), 'px')}};
  } catch (e) {
    if (!(e instanceof RangeError)) throw e;
    return {ok: false, motivo: 'geometria_degenerada'};
  }
}

export function rectificar(cal: Calibracion | null, xy: Punto<'px'>): Resultado<Punto<'m'>> {
  if (!cal) return {ok: false, motivo: 'sin_escala'};
  try {
    return {ok: true, valor: coordenadas(...proyectar(cal.imagenAPlano, xy), 'm')};
  } catch (e) {
    if (!(e instanceof RangeError)) throw e;
    return {ok: false, motivo: 'horizonte_proyectivo'};
  }
}

export function jacobianos(cal: Calibracion, xy: Punto<'px'>) {
  const h = cal.imagenAPlano, p = [xy[0], xy[1], 1];
  const [x, y] = proyectar(h, p), z = punto(h[2]!, p);
  const imagen = [x, y].map((v, i) => [0, 1].map(j => (h[i]![j]! - v * h[2]![j]!) / z));
  const q = p.map(v => v / z);
  const parametros = [[...q, 0, 0, 0, ...q.map(v => -x * v)], [0, 0, 0, ...q, ...q.map(v => -y * v)]];
  return {imagen, esquinas: producto(parametros, cal.factor), centro: [x, y]};
}

export function incertidumbreLineal(cal: Calibracion, xy: Punto<'px'>, sigma: Magnitud<'px'>): Matriz {
  if (!(sigma >= 0)) throw new RangeError('Ruido de píxel inválido');
  const j = jacobianos(cal, xy);
  const factor = j.imagen.map((f, i) => [...f.map(v => v * sigma), ...j.esquinas[i]!]);
  return producto(factor, transpuesta(factor));
}

export function incertidumbreMonteCarlo(cal: Calibracion, xy: Punto<'px'>, sigma: Magnitud<'px'>,
  repeticiones = 1000, semilla = 17): {covarianza: Matriz; validas: number; solicitadas: number} {
  if (!Number.isInteger(repeticiones) || repeticiones < 2 || !(sigma >= 0)) throw new RangeError('Muestreo inválido');
  const azar = gaussiana(semilla);
  const media = [0, 0], suma = ceros(2, 2);
  let validas = 0;
  for (let k = 0; k < repeticiones; k++) {
    const marcas = cal.marcas.map(m => ({...m, imagen: coordenadas(
      m.imagen[0] + m.sigma * azar(), m.imagen[1] + m.sigma * azar(), 'px')}));
    try {
      const h = invertir(dlt(marcas.map(m => m.plano), marcas.map(m => m.imagen)));
      const v = proyectar(h, [xy[0] + sigma * azar(), xy[1] + sigma * azar()]);
      validas++;
      const delta = v.map((x, i) => x - media[i]!);
      for (let i = 0; i < 2; i++) media[i] = media[i]! + delta[i]! / validas;
      for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
        suma[i]![j] = suma[i]![j]! + delta[i]! * (v[j]! - media[j]!);
      }
    } catch (e) {
      if (!(e instanceof RangeError)) throw e;
    }
  }
  if (validas < 2) throw new RangeError('Monte Carlo sin calibraciones válidas');
  return {covarianza: suma.map(f => f.map(x => x / (validas - 1))), validas, solicitadas: repeticiones};
}
