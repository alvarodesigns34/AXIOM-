import {readFileSync, readdirSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {cpus} from 'node:os';
import {gaussiana, type Matriz} from './algebra.ts';
import {calibrar, coordenadas, magnitud, proyectar, type Marca, type Resultado} from './geometria.ts';
import {analizar, type Analisis, type Modelo, type Observacion, type Ruido} from './movimiento.ts';
import {analizarObservaciones, calibrarToques, presentarVelocidad, SEMIANCHO_RELATIVO_MAX, type Toques} from './ruido.ts';

const MODELOS = ['mru', 'mrua', 'proyectil', 'pendulo'] as const;
const G = 9.80665;
const pct = (valores: number[], p: number) => valores.length
  ? valores.slice().sort((a, b) => a - b)[Math.min(valores.length - 1, Math.floor(p * valores.length))] : null;
const media = (valores: number[]) => valores.reduce((s, x) => s + x, 0) / valores.length;

type ModeloSimulado = Modelo | 'caida_con_arrastre';
type Caso = {id: string; modelo: ModeloSimulado;
  camara: {plano_conocido: {ancho_m: number; alto_m: number; esquinas_px: [number, number][]} | null};
  ruido: {sigma_px: number; sigma_tiempo_s: number; sigma_esquinas_px: number};
  observaciones: {t_s: number; x_px: number; y_px: number}[];
  verdad: {trayectoria_m: {t_s: number; x_m: number; y_m: number}[]}};
type Estadistica = {n: number; dentro: number; error: number[]; z: number[]};

function ruido(pixel: number, tiempo: number): Ruido {
  return {pixel: magnitud(pixel, 'px'), tiempo: magnitud(tiempo, 's')};
}

function marcas(esquinas: readonly [number, number][], ancho: number, alto: number, s: number): Marca[] {
  return [[0, 0], [ancho, 0], [ancho, alto], [0, alto]].map(([x, y], i) => ({
    imagen: coordenadas(...esquinas[i]!, 'px'), plano: coordenadas(x!, y!, 'm'),
    sigma: magnitud(s, 'px'),
  }));
}

function inferir(pk: Caso['camara']['plano_conocido'], observaciones: Observacion[],
  oracle?: {pixel: number; tiempo: number; esquinas: number}, pm1c = false,
  repeticiones?: readonly Toques[]): Resultado<Analisis & {ruido?: Ruido}> {
  if (!pk) return analizarObservaciones(null, observaciones, {planoVertical: true});
  if (oracle) {
    const cal = calibrar(marcas(pk.esquinas_px, pk.ancho_m, pk.alto_m, oracle.esquinas));
    return cal.ok ? analizar(cal.valor, observaciones, ruido(oracle.pixel, oracle.tiempo), {planoVertical: true}) : cal;
  }
  const toques = repeticiones ?? marcas(pk.esquinas_px, pk.ancho_m, pk.alto_m, 0).map(({plano, imagen}) =>
    ({plano, imagenes: [imagen]}));
  const cal = calibrarToques(toques, {marcasContinuas: pm1c && repeticiones !== undefined});
  return cal.ok ? analizarObservaciones(cal.valor, observaciones,
    {planoVertical: true, seleccionAnidada: pm1c}) : cal;
}

function guardar(e: Estadistica, valor: number, sigma: number, intervalo: readonly number[], real: number) {
  e.n++;
  e.dentro += +(real >= intervalo[0]! && real <= intervalo[1]!);
  e.error.push(valor - real);
  if (sigma > 0) e.z.push((valor - real) / sigma);
}

function resumen(e: Estadistica) {
  if (!e.n) return {n: 0};
  const m = media(e.error), errorTipico = Math.sqrt(media(e.error.map(e => (e - m) ** 2)) / (e.n - 1));
  return {n: e.n, cobertura95: e.dentro / e.n, sesgo: m, z_sesgo: errorTipico ? m / errorTipico : null,
    error_abs_p90: pct(e.error.map(Math.abs), .9), z_mediano: pct(e.z, .5)};
}

const nueva = (): Estadistica => ({n: 0, dentro: 0, error: [], z: []});

const nuevaSeleccion = () => ({correcto: 0, incorrecto: 0, abstiene: 0, ambiguo: 0, mal_ajuste: 0});

function seleccionar(r: Analisis, modelo: string, c: ReturnType<typeof nuevaSeleccion>) {
  const s = r.seleccion;
  if (s.ok) {
    if (s.valor === modelo) c.correcto++;
    else c.incorrecto++;
  } else {
    c.abstiene++;
    if (s.motivo === 'aic_ambiguo') c.ambiguo++;
    if (s.motivo === 'mal_ajuste') c.mal_ajuste++;
  }
}

function sinteticos(n: number, sinOraculo: boolean, pm1c: boolean, repetidas = false) {
  const azar = gaussiana(20261204), azarMarcas = gaussiana(20261205);
  const duracion = 1.8, ancho = 2.4, alto = 1.8, err = ruido(.75, .0002), errEsq = .15;
  const tiempos = Array.from({length: 31}, (_, i) => duracion * i / 30 - duracion / 2);
  return Object.fromEntries(MODELOS.map(modelo => {
    const seleccion = nuevaSeleccion(), fallos = {n: 0};
    const estad = Object.fromEntries(({
      mru: ['x', 'y', 'vx', 'vy'], mrua: ['x', 'y', 'vx', 'vy', 'ax', 'ay'],
      proyectil: ['x', 'y', 'vx', 'vy'], pendulo: ['x', 'y', 'A', 'B', 'omega', 'gamma'],
    })[modelo].map(k => [k, nueva()]));
    const veloc = nueva(), visible = nueva(), errorVisible: number[] = [];
    for (let i = 0; i < n; i++) {
      const camara: Matriz = [[670, 17, 150], [20, -657, 900], [.035 + .008 * azar(), -.04 + .008 * azar(), 1]];
      const x = 1.12 + .04 * azar(), y = .69 + .04 * azar();
      const p: Record<string, number> = {x, y,
        vx: .43 + .05 * azar(), vy: .19 + .025 * azar(), ax: .67 + .07 * azar(), ay: -.36 + .05 * azar(),
        A: .066 + .003 * azar(), B: .018 + .003 * azar(), omega: 4.3 + .11 * azar(), gamma: .14 + .016 * azar()};
      if (modelo === 'proyectil') Object.assign(p, {y: 2, vx: .82 + .05 * azar(), vy: .19 + .05 * azar()});
      const esquinas = [[0, 0], [ancho, 0], [ancho, alto], [0, alto]].map(p => {
        const [u, v] = proyectar(camara, p);
        return [u + errEsq * azar(), v + errEsq * azar()] as [number, number];
      });
      const trayectoria = tiempos.map(t => {
        let q = [x + p.vx! * t, p.y! + p.vy! * t];
        if (modelo === 'mrua') q = [q[0]! + p.ax! * t * t / 2, q[1]! + p.ay! * t * t / 2];
        if (modelo === 'proyectil') q[1] = q[1]! - G * t * t / 2;
        if (modelo === 'pendulo') {
          const d = Math.exp(-p.gamma! * t) * (p.A! * Math.cos(p.omega! * t) + p.B! * Math.sin(p.omega! * t));
          q = [x + d, y + (p.omega! ** 2 + p.gamma! ** 2) * d ** 2 / (2 * G)];
        }
        return {t_s: t, x_m: q[0]!, y_m: q[1]!};
      });
      const observaciones = trayectoria.map(({t_s: t, x_m, y_m}, i): Observacion => {
        const [u, v] = proyectar(camara, [x_m, y_m]);
        // Marca común de tiempo en los extremos para comparar parámetros en el centro exacto.
        const jitter = i > 0 && i < tiempos.length - 1 ? err.tiempo * azar() : 0;
        return {t: magnitud(t + jitter, 's'), imagen: coordenadas(u + err.pixel * azar(), v + err.pixel * azar(), 'px')};
      });
      const toques = repetidas ? marcas(esquinas, ancho, alto, 0).map(({plano, imagen}) => {
        const [u, v] = proyectar(camara, plano);
        return {plano, imagenes: [imagen, ...Array.from({length: 3}, () =>
          coordenadas(u + errEsq * azarMarcas(), v + errEsq * azarMarcas(), 'px'))]};
      }) : undefined;
      const r = inferir({ancho_m: ancho, alto_m: alto, esquinas_px: esquinas}, observaciones,
        sinOraculo ? undefined : {pixel: err.pixel, tiempo: err.tiempo, esquinas: errEsq}, pm1c, toques);
      if (!r.ok) { fallos.n++; continue; }
      seleccionar(r.valor, modelo, seleccion);
      const real = velocidadVerdadera(trayectoria), v = r.valor.velocidadMedia;
      guardar(veloc, v.valor, v.sigma, v.ic95, real);
      if (presentarVelocidad(v, true).mostrar) {
        guardar(visible, v.valor, v.sigma, v.ic95, real);
        errorVisible.push(Math.abs(v.valor - real) / Math.max(real, .05));
      }
      const a = r.valor.ajustes.find(a => a.modelo === modelo);
      if (!a) { fallos.n++; continue; }
      for (const [k, e] of Object.entries(estad)) {
        const est = a.parametros[k]!;
        guardar(e, est.valor, est.sigma, est.ic95, p[k]!);
      }
    }
    const emitidas = seleccion.correcto + seleccion.incorrecto;
    return [modelo, {simulaciones: n, sin_ajuste_verdadero: fallos.n, seleccion: {...seleccion,
      tasa_correcta_total: seleccion.correcto / n, precision_emitida: emitidas ? seleccion.correcto / emitidas : null},
    parametros: Object.fromEntries(Object.entries(estad).map(([k, e]) => [k, resumen(e)])),
    velocidad_media: resumen(veloc), presentacion: {...resumen(visible), tasa_mostrada: visible.n / n,
      error_rel_p90: pct(errorVisible, .9)}}];
  }));
}

function velocidadVerdadera(v: Caso['verdad']['trayectoria_m']): number {
  const central = media(v.map(p => p.t_s));
  const den = v.reduce((s, p) => s + (p.t_s - central) ** 2, 0);
  return Math.hypot(...(['x_m', 'y_m'] as const).map(k => v.reduce((s, p) => s + p[k] * (p.t_s - central), 0) / den));
}

function ps1(sinOraculo: boolean, pm1c: boolean) {
  const directorio = new URL('../simulaciones/casos/', import.meta.url);
  const casos = readdirSync(directorio).sort().map(f =>
    JSON.parse(readFileSync(new URL(f, directorio), 'utf8')) as Caso);
  const salida = new Map<Caso['modelo'], {n: number; sin_escala: number; fuga_metrica: number; invalidas: number;
    seleccion: ReturnType<typeof nuevaSeleccion>; seleccion_casi_ideal: ReturnType<typeof nuevaSeleccion>;
    n_casi_ideal: number;
    velocidad: Estadistica; relativo: number[]; wls: Estadistica; visible: Estadistica; errorVisible: number[];
    pixel: number[]; tiempo: number[]}>();
  for (const c of casos) {
    const m = salida.get(c.modelo) ?? {n: 0, sin_escala: 0, fuga_metrica: 0, invalidas: 0,
      seleccion: nuevaSeleccion(), seleccion_casi_ideal: nuevaSeleccion(), n_casi_ideal: 0,
      velocidad: nueva(), relativo: [], wls: nueva(), visible: nueva(), errorVisible: [], pixel: [], tiempo: []};
    salida.set(c.modelo, m);
    m.n++;
    const pk = c.camara.plano_conocido;
    const obs = c.observaciones.map(o => ({t: magnitud(o.t_s, 's'), imagen: coordenadas(o.x_px, o.y_px, 'px')}));
    const r = inferir(pk, obs, sinOraculo || !pk ? undefined :
      {pixel: c.ruido.sigma_px, tiempo: c.ruido.sigma_tiempo_s, esquinas: c.ruido.sigma_esquinas_px}, pm1c);
    if (!pk) {
      m.sin_escala++;
      m.fuga_metrica += +r.ok;
      continue;
    }
    const casiIdeal = pm1c && c.ruido.sigma_px <= .7;
    if (casiIdeal) m.n_casi_ideal++;
    if (!r.ok) { m.invalidas++; continue; }
    seleccionar(r.valor, c.modelo, m.seleccion);
    if (casiIdeal) seleccionar(r.valor, c.modelo, m.seleccion_casi_ideal);
    const v = r.valor.velocidadMedia, real = velocidadVerdadera(c.verdad.trayectoria_m);
    if (r.valor.ruido) {
      m.pixel.push(r.valor.ruido.pixel);
      m.tiempo.push(r.valor.ruido.tiempo);
    }
    guardar(m.velocidad, v.valor, v.sigma, v.ic95, real);
    const relativo = Math.abs(v.valor - real) / Math.max(real, .05);
    m.relativo.push(relativo);
    if (presentarVelocidad(v, true).mostrar) {
      guardar(m.visible, v.valor, v.sigma, v.ic95, real);
      m.errorVisible.push(relativo);
    }
    const wls = r.valor.ajustes.find(a => a.modelo === 'mru')?.velocidad;
    if (wls) guardar(m.wls, wls.valor, wls.sigma, wls.ic95, real);
  }
  return Object.fromEntries(Array.from(salida, ([modelo, m]) => [modelo, {
    n: m.n, sin_escala: m.sin_escala, fuga_metrica: m.fuga_metrica, invalidas: m.invalidas, seleccion: m.seleccion,
    ...(pm1c ? {casi_ideal: {n: m.n_casi_ideal, seleccion: m.seleccion_casi_ideal}} : {}),
    velocidad_mru_ponderada: resumen(m.wls),
    ruido_estimado: {pixel_mediana: pct(m.pixel, .5), tiempo_mediana_ms: pct(m.tiempo.map(v => 1000 * v), .5)},
    presentacion: {...resumen(m.visible), tasa_mostrada_con_escala: m.visible.n / (m.n - m.sin_escala),
      poco_precisas: m.n - m.sin_escala - m.visible.n, error_rel_p90: pct(m.errorVisible, .9)},
    velocidad_media_comparable: {...resumen(m.velocidad), error_rel_mediano: pct(m.relativo, .5),
      error_rel_p90: pct(m.relativo, .9)},
  }]));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const cpu = process.cpuUsage(), reloj = performance.now();
  const pm1c = process.argv.includes('--pm1c');
  const sinOraculo = pm1c || process.argv.includes('--sin-oraculo');
  const repeticiones = Number(process.argv.slice(2).find(a => !['--sin-oraculo', '--pm1c'].includes(a)) ?? 1000);
  if (!Number.isSafeInteger(repeticiones) || repeticiones < 1) throw new RangeError('Repeticiones inválidas');
  const bancos = {propios: sinteticos(repeticiones, sinOraculo, pm1c), ps1: ps1(sinOraculo, pm1c),
    ...(pm1c ? {propios_marcas_repetidas: sinteticos(repeticiones, true, true, true)} : {})};
  const coste = process.cpuUsage(cpu);
  console.log(JSON.stringify({version: pm1c ? 3 : 2, sin_oraculo: sinOraculo, semiancho_relativo_max: SEMIANCHO_RELATIVO_MAX, semilla: 20261204, node: process.version, cpu: cpus()[0]?.model,
    cpu_s: (coste.user + coste.system) / 1e6, reloj_s: (performance.now() - reloj) / 1000,
    rss_max_kib: process.resourceUsage().maxRSS, ...bancos}, null, 2));
}
