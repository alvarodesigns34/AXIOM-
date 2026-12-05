import {test} from 'node:test';
import assert from 'node:assert/strict';
import {gaussiana} from './algebra.ts';
import {coordenadas, magnitud, type Resultado} from './geometria.ts';
import {analizarObservaciones, calibrarToques, estimarRuido, presentarVelocidad, type Toques} from './ruido.ts';
import type {Intervalo, Observacion} from './movimiento.ts';

function valor<T>(resultado: Resultado<T>): T {
  if (!resultado.ok) assert.fail(resultado.motivo);
  return resultado.valor;
}

const marcas: Toques[] = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([x, y]) => ({
  plano: coordenadas(x!, y!, 'm'),
  imagenes: [coordenadas(50 + 600 * x!, 650 - 600 * y!, 'px')],
}));

function serie(pixel: number, jitter: number, conHuecos = false): Observacion[] {
  const x = gaussiana(319), y = gaussiana(714), t = gaussiana(438);
  return Array.from({length: 250}, (_, i) => {
    const segundo = i / 60;
    return {t: magnitud(segundo + jitter * t(), 's'), imagen: coordenadas(
      100 + 80 * segundo + 2 * segundo ** 2 + pixel * x(),
      480 - 20 * segundo + pixel * y(), 'px')};
  }).filter((_, i) => !conHuecos || i % 7 !== 1);
}

test('la dispersión observada distingue trayectorias limpias de detecciones ruidosas', () => {
  const limpia = valor(estimarRuido(serie(0, 0)));
  const baja = valor(estimarRuido(serie(1.4, 0)));
  const alta = valor(estimarRuido(serie(4.2, 0)));
  assert.equal(limpia.pixel, .5);
  assert.ok(baja.pixel > 1 && baja.pixel < 1.8);
  assert.ok(alta.pixel > baja.pixel * 2.9 && alta.pixel < baja.pixel * 3.1);
  const conAjuste = valor(analizarObservaciones(valor(calibrarToques(marcas)), serie(4.2, 0)));
  assert.ok(conAjuste.ruido.pixel > 3.7 && conAjuste.ruido.pixel < 4.7);
  assert.ok(conAjuste.ajustes.length > 1);
});

test('la dispersión temporal recupera el jitter local con saltos y distingue la cadencia regular', () => {
  const regular = valor(estimarRuido(serie(1, 0, true), 60));
  const irregular = valor(estimarRuido(serie(1, .001, true), 60));
  assert.ok(regular.tiempo < 1e-10);
  assert.ok(irregular.tiempo > .0007 && irregular.tiempo < .0013);
  assert.equal(estimarRuido(serie(1, 0).reverse()).ok, false);
  assert.equal(estimarRuido(serie(1, 0), 0).ok, false);
});

test('los toques únicos usan 2,5 px y las repeticiones estiman la dispersión de la media', () => {
  const unica = valor(calibrarToques(marcas));
  assert.ok(unica.marcas.every(m => m.sigma === 2.5));
  const repeticiones = marcas.map(m => {
    const [xy] = m.imagenes;
    return {...m, imagenes: [-3, 0, 3].map(d => coordenadas(xy![0] + d, xy![1] - d, 'px'))};
  });
  const medida = valor(calibrarToques(repeticiones));
  assert.ok(medida.marcas.every(m => Math.abs(m.sigma - Math.sqrt(3)) < 1e-12));
  assert.equal(calibrarToques([]).ok, false);
  assert.deepEqual(analizarObservaciones(null, serie(1, 0)), {ok: false, motivo: 'sin_escala'});
});

function intervalo(x: number, a: number, b: number): Intervalo<'m/s'> {
  return {valor: magnitud(x, 'm/s'), sigma: magnitud(.2, 'm/s'), unidad: 'm/s',
    ic95: [magnitud(a, 'm/s'), magnitud(b, 'm/s')]};
}

test('la regla publicada comprueba ambos extremos y omite la cifra si falta escala o precisión', () => {
  assert.deepEqual(presentarVelocidad(intervalo(4, 3, 5), true), {mostrar: true, medida: intervalo(4, 3, 5)});
  const pocoPrecisa = {mostrar: false, motivo: 'poco_precisa', mensaje: 'medida poco precisa'};
  assert.deepEqual(presentarVelocidad(intervalo(4, 3.3, 5.01), true), pocoPrecisa);
  assert.deepEqual(presentarVelocidad(intervalo(0, 0, .1), true), pocoPrecisa);
  assert.deepEqual(presentarVelocidad(null, true), pocoPrecisa);
  assert.deepEqual(presentarVelocidad(intervalo(4, 3, 5), false),
    {mostrar: false, motivo: 'sin_escala', mensaje: 'falta escala'});
});

test('P-M1c identifica dispersión subpíxel con repeticiones continuas y conserva la marca única', () => {
  const repetidas = marcas.map(m => {
    const [xy] = m.imagenes;
    return {...m, imagenes: [-.2, 0, .2].map(d => coordenadas(xy![0] + d, xy![1] - d, 'px'))};
  });
  const experimental = valor(calibrarToques(repetidas, {marcasContinuas: true}));
  assert.ok(experimental.marcas.every(m => m.sigma > .2 / Math.sqrt(3) && m.sigma < .13));
  assert.ok(valor(calibrarToques(repetidas)).marcas.every(m => m.sigma === .5));
  assert.ok(valor(calibrarToques(marcas, {marcasContinuas: true})).marcas.every(m => m.sigma === 2.5));
  const coincidentes = marcas.map(m => ({...m, imagenes: [m.imagenes[0]!, m.imagenes[0]!]}));
  assert.ok(valor(calibrarToques(coincidentes, {marcasContinuas: true})).marcas.every(m => m.sigma === .5));
});
