import {test} from 'node:test';
import assert from 'node:assert/strict';
import {calibrar, coordenadas, incertidumbreLineal, incertidumbreMonteCarlo, magnitud, proyectar, rectificar,
  type Marca, type Resultado} from './geometria.ts';
import {analizar, type Observacion} from './movimiento.ts';

const h = [[650, 16, 92], [17, -620, 830], [.09, -.045, 1]];
const puntos: [number, number][] = [[0, 0], [1.4, 0], [1.4, 1.1], [0, 1.1], [.2, .4], [.9, .8]];
const marca = (p: [number, number], sigma = 0): Marca => ({
  plano: coordenadas(...p, 'm'), imagen: coordenadas(...proyectar(h, p), 'px'), sigma: magnitud(sigma, 'px'),
});
function valor<T>(r: Resultado<T>): T {
  if (!r.ok) assert.fail(r.motivo);
  return r.valor;
}
const cerca = (a: number, b: number, tolerancia = 1e-8) =>
  assert.ok(Math.abs(a - b) <= tolerancia, `${a} frente a ${b}`);

test('DLT con cuatro o más marcas recupera el plano y cuantifica el error de reproyección', () => {
  for (const n of [4, 6]) {
    const cal = valor(calibrar(puntos.slice(0, n).map(p => marca(p))));
    cerca(cal.errorReproyeccion, 0);
    const p = valor(rectificar(cal, coordenadas(...proyectar(h, [.7, .8]), 'px')));
    cerca(p[0], .7); cerca(p[1], .8);
    assert.ok(cal.covarianza.flat().every(v => v === 0));
  }
  const ruidosas = puntos.map(p => marca(p, 1));
  ruidosas[0] = {...ruidosas[0]!, imagen: coordenadas(93, 829, 'px')};
  assert.ok(valor(calibrar(ruidosas)).errorReproyeccion > 0);
});

test('la incertidumbre lineal concuerda con la simulación separada de puntos y esquinas', () => {
  const cal = valor(calibrar(puntos.map(p => marca(p, 1))));
  const q = coordenadas(...proyectar(h, [1.0, .7]), 'px'), sigma = magnitud(.7, 'px');
  const lineal = incertidumbreLineal(cal, q, sigma);
  const mc = incertidumbreMonteCarlo(cal, q, sigma, 1800, 29);
  assert.equal(mc.validas, 1800);
  for (const i of [0, 1]) {
    cerca(lineal[i]![i]! / mc.covarianza[i]![i]!, 1, .10);
    cerca(mc.covarianza[0]![1]!, mc.covarianza[1]![0]!, 1e-12);
  }
  assert.equal(cal.covarianza.length, 9);
  assert.ok(cal.covarianza.some((f, i) => f[i]! > 0));
});

test('rechaza geometría degenerada y se abstiene siempre si falta escala', () => {
  assert.deepEqual(calibrar(null), {ok: false, motivo: 'sin_escala'});
  assert.deepEqual(rectificar(null, coordenadas(80, 90, 'px')), {ok: false, motivo: 'sin_escala'});
  assert.deepEqual(analizar(null, [], ruido), {ok: false, motivo: 'sin_escala'});
  assert.equal(calibrar(Array<Marca>(6).fill(marca([0, 0]))).ok, false);
  assert.equal(calibrar([0, 1, 2, 3].map(x => marca([x, x]))).ok, false);
});

const ruido = {pixel: magnitud(.5, 'px'), tiempo: magnitud(0, 's')};
const cal = () => valor(calibrar(puntos.map(p => marca(p))));
function observaciones(f: (t: number) => [number, number]): Observacion[] {
  return Array.from({length: 37}, (_, i) => {
    const t = i / 18 - 1;
    return {t: magnitud(t, 's'), imagen: coordenadas(...proyectar(h, f(t)), 'px')};
  });
}

test('MRU y MRUA recuperan parámetros centrados, unidades y residuos', () => {
  const mru = valor(analizar(cal(), observaciones(t => [.6 + .4 * t, .6 - .3 * t]), ruido));
  assert.equal(valor(mru.seleccion), 'mru');
  const vz = mru.ajustes[0]!.velocidad!;
  cerca(vz.valor, .5);
  assert.equal(vz.unidad, 'm/s');
  assert.ok(vz.ic95[0] < .5 && vz.ic95[1] > .5);
  const mrua = valor(analizar(cal(), observaciones(t => [.6 + .4 * t + .3 * t * t, .6 - .3 * t]), ruido));
  assert.equal(valor(mrua.seleccion), 'mrua');
  const a = mrua.ajustes[0]!;
  cerca(a.parametros.ax!.valor, .6);
  assert.deepEqual(a.ordenParametros, ['x', 'y', 'vx', 'vy', 'ax', 'ay']);
  assert.ok(a.residuos.every(r => Math.hypot(r.x, r.y) < 1e-8));
  assert.ok(a.p > .99 && a.gradosLibertad === 68);
});

test('la gravedad vertical y el péndulo se comparan solo en un plano vertical conocido', () => {
  const curva = observaciones(t => [.7 + .25 * t, 3 + .3 * t - 9.80665 / 2 * t * t]);
  assert.equal(valor(valor(analizar(cal(), curva, ruido)).seleccion), 'mrua');
  assert.equal(valor(valor(analizar(cal(), curva, ruido, {planoVertical: true})).seleccion), 'proyectil');
  const datos = observaciones(t => {
    const d = .07 * Math.cos(4.2 * t) * Math.exp(-.12 * t);
    return [.65 + d, .45 + d * d * (4.2 ** 2 + .12 ** 2) / (2 * 9.80665)];
  });
  const a = valor(analizar(cal(), datos, ruido, {planoVertical: true}));
  assert.equal(valor(a.seleccion), 'pendulo');
  cerca(a.ajustes[0]!.parametros.omega!.valor, 4.2, 1e-6);
});

test('AIC se abstiene en el caso ambiguo y el motor valida el orden temporal', () => {
  const fija = cal();
  const modelar = (a: number) => observaciones(t => [.6 + .35 * t + a * t * t / 2, .55]);
  const fuerte = valor(analizar(fija, modelar(.2), ruido));
  const sinA = fuerte.ajustes.find(a => a.modelo === 'mru')!;
  const conA = fuerte.ajustes.find(a => a.modelo === 'mrua')!;
  const amplitud = .2 * Math.sqrt(4 / (sinA.chi2 - conA.chi2));
  const ambiguo = valor(analizar(fija, modelar(amplitud), ruido));
  assert.deepEqual(ambiguo.seleccion, {ok: false, motivo: 'aic_ambiguo'});
  assert.ok(ambiguo.deltaAic! < 2);
  const experimental = {seleccionAnidada: true};
  const parsimonioso = valor(analizar(fija, modelar(amplitud), ruido, experimental));
  assert.equal(valor(parsimonioso.seleccion), 'mru');
  const claro = valor(analizar(fija, modelar(amplitud * 2), ruido, experimental));
  assert.equal(valor(claro.seleccion), 'mrua');
  assert.equal(analizar(fija, modelar(.2).reverse(), ruido).ok, false);
});

test('la incertidumbre de la rapidez en reposo conserva un intervalo físico no nulo', () => {
  const a = valor(analizar(cal(), observaciones(() => [.55, .55]), ruido));
  assert.equal(valor(a.seleccion), 'reposo');
  assert.equal(a.velocidadMedia.ic95[0], 0);
  assert.ok(a.velocidadMedia.ic95[1] > 0);
});
