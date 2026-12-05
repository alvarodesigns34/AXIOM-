import {calibrar, coordenadas, magnitud, type Calibracion, type Magnitud, type Punto, type Resultado} from './geometria.ts';
import {analizar, escalarRuidoPixel, type Analisis, type Intervalo, type Observacion, type Ruido} from './movimiento.ts';

const SUELO = magnitud(.5, 'px');
export const SEMIANCHO_RELATIVO_MAX = .25;
const FACTOR_MAD = 1.482602218505602;

export type Toques = {plano: Punto<'m'>; imagenes: readonly Punto<'px'>[]};
export type Presentacion =
  | {mostrar: true; medida: Intervalo<'m/s'>}
  | {mostrar: false; motivo: 'sin_escala' | 'poco_precisa'; mensaje: 'falta escala' | 'medida poco precisa'};

export function presentarVelocidad(medida: Intervalo<'m/s'> | null, hayEscala: boolean): Presentacion {
  if (!hayEscala) return {mostrar: false, motivo: 'sin_escala', mensaje: 'falta escala'};
  if (medida) {
    const {valor, ic95: [inferior, superior]} = medida;
    const semiancho = Math.max(valor - inferior, superior - valor);
    if ([valor, inferior, superior].every(Number.isFinite) && valor > 0 && inferior >= 0
      && inferior <= valor && valor <= superior && semiancho <= SEMIANCHO_RELATIVO_MAX * valor) {
      return {mostrar: true, medida};
    }
  }
  return {mostrar: false, motivo: 'poco_precisa', mensaje: 'medida poco precisa'};
}

function mediana(xs: readonly number[]) {
  const orden = xs.slice().sort((x, y) => x - y), i = (orden.length - 1) / 2;
  return (orden[Math.floor(i)]! + orden[Math.ceil(i)]!) / 2;
}

export function calibrarToques(toques: readonly Toques[] | null,
  opciones: {marcasContinuas?: boolean} = {}): Resultado<Calibracion> {
  if (toques === null) return calibrar(null);
  if (toques.some(t => !t.imagenes.length || t.imagenes.some(p => !p.every(Number.isFinite)))) {
    return {ok: false, motivo: 'referencias_invalidas'};
  }
  const medidas = toques.map(({plano, imagenes}) => {
    const n = imagenes.length;
    const media = coordenadas(
      imagenes.reduce((s, p) => s + p[0], 0) / n, imagenes.reduce((s, p) => s + p[1], 0) / n, 'px',
    );
    const suma = imagenes.reduce((s, p) => s + (p[0] - media[0]) ** 2 + (p[1] - media[1]) ** 2, 0);
    return {plano, media, n, suma};
  });
  const gl = 2 * medidas.reduce((s, m) => s + m.n - 1, 0);
  const dispersion = gl ? Math.sqrt(medidas.reduce((s, m) => s + m.suma, 0) / gl) : 0;
  const repetidas = opciones.marcasContinuas && dispersion > 0 && medidas.every(m => m.n >= 2);
  // Aproximación de t(0,975, gl) / z(0,975) para la varianza estimada de las marcas.
  const z2 = 1.959963984540054 ** 2;
  const factorT = repetidas ? 1 + (z2 + 1) / (4 * gl) + (5 * z2 ** 2 + 16 * z2 + 3) / (96 * gl ** 2)
    + (3 * z2 ** 3 + 19 * z2 ** 2 + 17 * z2 - 15) / (384 * gl ** 3) : 1;
  return calibrar(medidas.map(({plano, media, n}) => {
    const sigma = dispersion / Math.sqrt(n);
    return {imagen: media, plano,
      sigma: magnitud(repetidas ? factorT * sigma : n === 1 ? 2.5 : Math.max(SUELO, sigma), 'px')};
  }));
}

function ruidoTiempo(deltas: number[], fps?: number) {
  // Se toleran saltos cuando el periodo recuperado está cerca de la cadencia dominante.
  let periodo = fps === undefined ? mediana(deltas) : 1 / fps;
  for (let i = 0; i < 2; i++) {
    periodo = mediana(deltas.map(dt => dt / Math.max(1, Math.round(dt / periodo))));
  }
  const residuos = deltas.map(dt => dt - Math.max(1, Math.round(dt / periodo)) * periodo);
  const centro = mediana(residuos);
  return FACTOR_MAD * mediana(residuos.map(v => Math.abs(v - centro))) / Math.SQRT2;
}

function ruidoPixel(observaciones: Observacion[]) {
  const residuos = [];
  for (let i = 3; i < observaciones.length; i++) {
    const ventana = observaciones.slice(i - 3, i + 1);
    const t0 = ventana[0]!.t, dt = ventana[3]!.t - t0;
    const t = ventana.map(o => (o.t - t0) / dt);
    // Diferencia dividida de orden 3. Cancela cualquier cuadrática en los tiempos observados.
    const pesos = t.map((x, k) => 1 / t.reduce((p, y, j) => j === k ? p : p * (x - y), 1));
    const norma = Math.hypot(...pesos);
    for (const eje of [0, 1] as const) {
      residuos.push(Math.abs(ventana.reduce((s, q, j) => s + pesos[j]! * q.imagen[eje], 0) / norma));
    }
  }
  return Math.max(SUELO, FACTOR_MAD * mediana(residuos));
}

export function estimarRuido(observaciones: Observacion[], fps?: number): Resultado<Ruido> {
  if (observaciones.length < 8 || observaciones.some(o => ![o.t, ...o.imagen].every(Number.isFinite))
      || (fps !== undefined && (!Number.isFinite(fps) || fps <= 0))) {
    return {ok: false, motivo: 'observaciones_o_tiempos_invalidos'};
  }
  const deltas = observaciones.slice(1).map((o, i) => o.t - observaciones[i]!.t);
  if (deltas.some(dt => !(dt > 0) || !Number.isFinite(dt))) return {ok: false, motivo: 'observaciones_o_tiempos_invalidos'};
  const pixel = ruidoPixel(observaciones), tiempo = ruidoTiempo(deltas, fps);
  if (!Number.isFinite(pixel) || !Number.isFinite(tiempo)) return {ok: false, motivo: 'ruido_no_estimable'};
  return {ok: true, valor: {pixel: magnitud(pixel, 'px'), tiempo: magnitud(tiempo, 's')}};
}

export type AnalisisObservado = Analisis & {ruido: Ruido; presentacion: Presentacion};

export function analizarObservaciones(cal: Calibracion | null, observaciones: Observacion[],
  opciones: {planoVertical?: boolean; fps?: number; seleccionAnidada?: boolean} = {}): Resultado<AnalisisObservado> {
  if (!cal) return {ok: false, motivo: 'sin_escala'};
  const inicial = estimarRuido(observaciones, opciones.fps);
  if (!inicial.ok) return inicial;
  const primero = analizar(cal, observaciones, inicial.valor, {planoVertical: opciones.planoVertical});
  if (!primero.ok) return primero;
  const mejor = primero.valor.ajustes[0]!;
  try {
    const pixel = escalarRuidoPixel(cal, observaciones, inicial.valor, mejor, SUELO);
    const ruido = {...inicial.valor, pixel};
    const final = analizar(cal, observaciones, ruido, opciones);
    if (!final.ok) return final;
    return {ok: true, valor: {...final.valor, ruido, presentacion: presentarVelocidad(final.valor.velocidadMedia, true)}};
  } catch (e) {
    if (!(e instanceof RangeError)) throw e;
    return {ok: false, motivo: 'ruido_no_estimable'};
  }
}
