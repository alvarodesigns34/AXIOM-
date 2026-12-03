import {createHash} from 'node:crypto';
import {createReadStream} from 'node:fs';
import {readFile, readdir, realpath, stat} from 'node:fs/promises';
import {createServer} from 'node:http';
import {availableParallelism, cpus, platform, release} from 'node:os';
import {dirname, isAbsolute, relative, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';

import {chromium} from 'playwright';

const raiz = fileURLToPath(new URL('../../../', import.meta.url));
const carpeta = dirname(fileURLToPath(import.meta.url));
const salida = resolve(raiz, 'fabrica/entrenamiento/salida');
const distribucion = resolve(raiz, 'node_modules/onnxruntime-web/dist');
const versionRequerida = '1.31.1';

async function archivo(ruta) {
  const huella = createHash('sha256');
  for await (const bloque of createReadStream(ruta)) huella.update(bloque);
  return {bytes: (await stat(ruta)).size, sha256: huella.digest('hex')};
}

async function candidato(ruta) {
  const real = await realpath(ruta);
  const dentro = relative(salida, real);
  if (!dentro || dentro.startsWith('..') || isAbsolute(dentro)) {
    throw new Error('Los artefactos experimentales deben estar dentro de fabrica/entrenamiento/salida/');
  }
  return real;
}

function abrirServidor(rutas) {
  const servidor = createServer((peticion, respuesta) => {
    const ruta = rutas.get(peticion.url);
    if (peticion.method !== 'GET' || !ruta) {
      respuesta.writeHead(404).end();
      return;
    }
    const [archivo, tipo] = ruta;
    respuesta.setHeader('content-type', tipo);
    const flujo = createReadStream(archivo);
    flujo.on('error', () => respuesta.destroy());
    flujo.pipe(respuesta);
  });
  return new Promise((resolver, rechazar) => {
    servidor.once('error', rechazar);
    servidor.listen(0, '127.0.0.1', () => resolver(servidor));
  });
}

async function medir() {
  const {values: opciones} = parseArgs({options: {
    extractor: {type: 'string', multiple: true},
    cabeza: {type: 'string'},
    politica: {type: 'string'},
    chromium: {type: 'string'},
    repeticiones: {type: 'string', default: '12'},
    calentamientos: {type: 'string', default: '3'},
    paridad: {type: 'boolean', default: false},
  }});
  const repeticiones = Number(opciones.repeticiones);
  const calentamientos = Number(opciones.calentamientos);
  if (!Number.isInteger(repeticiones) || repeticiones < 8 || repeticiones > 60 ||
      !Number.isInteger(calentamientos) || calentamientos < 1 || calentamientos > 8) {
    throw new Error('Usa de 8 a 60 repeticiones y de 1 a 8 calentamientos');
  }
  const extractores = opciones.extractor ?? [];
  if (extractores.length > 2 || Boolean(opciones.cabeza) !== Boolean(opciones.politica) ||
      (!extractores.length && !opciones.cabeza) || (opciones.paridad && extractores.length !== 2)) {
    throw new Error('Indica hasta dos --extractor o una pareja --cabeza y --politica. --paridad exige fp32 y q8, en ese orden');
  }

  const ficha = JSON.parse(await readFile(resolve(raiz, 'coordinacion/registro/modelos/base-dinov2s-q8.json')));
  const referencia = resolve(raiz, ficha.artefactos[0].ruta);
  const firma = await archivo(referencia);
  if (firma.sha256 !== ficha.artefactos[0].sha256 || firma.bytes !== ficha.artefactos[0].bytes) {
    throw new Error('El extractor de referencia no coincide con su ficha');
  }
  const paquete = JSON.parse(await readFile(resolve(distribucion, '../package.json')));
  if (paquete.version !== versionRequerida) throw new Error(`Se requiere ONNX Runtime Web ${versionRequerida}`);

  const rutas = new Map([
    ['/', [resolve(carpeta, 'banco.html'), 'text/html; charset=utf-8']],
    ['/banco.mjs', [resolve(carpeta, 'banco.mjs'), 'text/javascript; charset=utf-8']],
    ['/referencia.onnx', [referencia, 'application/octet-stream']],
  ]);
  for (const nombre of await readdir(distribucion)) {
    if (nombre.endsWith('.mjs') || nombre.endsWith('.wasm')) {
      rutas.set(`/ort/${nombre}`, [
        resolve(distribucion, nombre), nombre.endsWith('.wasm') ? 'application/wasm' : 'text/javascript',
      ]);
    }
  }

  const variantes = [{id: 'referencia', extractor: '/referencia.onnx', artefacto: firma}];
  for (const [indice, ruta] of extractores.entries()) {
    const local = await candidato(ruta);
    const url = `/extractor-${indice + 1}.onnx`;
    rutas.set(url, [local, 'application/octet-stream']);
    variantes.push({id: `extractor-${indice + 1}`, extractor: url, artefacto: await archivo(local)});
  }
  if (opciones.cabeza) {
    const cabeza = await candidato(opciones.cabeza);
    const politica = await candidato(opciones.politica);
    const firmaCabeza = await archivo(cabeza);
    const configuracion = JSON.parse(await readFile(politica, 'utf8'));
    if (configuracion.espacio !== ficha.interfaz.espacio ||
        configuracion.artefacto_onnx_sha256 !== firmaCabeza.sha256 ||
        !Array.isArray(configuracion.clases) || configuracion.clases.length < 2 ||
        (configuracion.umbral_coseno !== null && !Number.isFinite(configuracion.umbral_coseno))) {
      throw new Error('La política T1 no coincide con la cabeza o el espacio de producción');
    }
    rutas.set('/cabeza.onnx', [cabeza, 'application/octet-stream']);
    rutas.set('/politica.json', [politica, 'application/json']);
    variantes.push({
      id: 'referencia-con-cabeza', extractor: '/referencia.onnx', cabeza: '/cabeza.onnx',
      politica: '/politica.json', artefacto: firmaCabeza, politica_firma: await archivo(politica),
    });
  }

  let navegador;
  const servidor = await abrirServidor(rutas);
  try {
    navegador = await chromium.launch({executablePath: opciones.chromium, headless: true});
    const pagina = await navegador.newPage();
    await pagina.goto(`http://127.0.0.1:${servidor.address().port}/`);
    await pagina.waitForFunction(() => typeof window.medir === 'function');
    const medicion = await pagina.evaluate(
      (parametros) => window.medir(parametros), {variantes, repeticiones, calentamientos},
    );
    const resumen = {
      sellado: false, entradas: 'Seis dibujos procedurales de objetos, sin personas',
      chromium: navegador.version(), ort_web: paquete.version, wasm_hilos: 1,
      equipo: {plataforma: platform(), version: release(), cpu: cpus()[0]?.model, cpus_disponibles: availableParallelism()},
      repeticiones, calentamientos, variantes, ...medicion,
    };
    if (opciones.paridad) {
      const comprobaciones = [
        ['fp32-produccion', 0.90, medicion.metricas['extractor-1'].coseno_minimo],
        ['q8-produccion', 0.85, medicion.metricas['extractor-2'].coseno_minimo],
        ['fp32-q8', 0.95, medicion.coseno_fp32_q8_minimo],
      ];
      resumen.paridad = comprobaciones.map(([comparacion, umbral, observado]) => ({
        comparacion, umbral, observado, cumple: observado >= umbral,
      }));
    }
    console.log(JSON.stringify(resumen, null, 2));
    const fallos = resumen.paridad?.filter(({cumple}) => !cumple) ?? [];
    if (fallos.length) {
      throw new Error(`La paridad de desarrollo de los CLS falló en ${fallos.map(fallo => fallo.comparacion).join(', ')}`);
    }
  } finally {
    try {
      await navegador?.close();
    } finally {
      servidor.closeAllConnections();
      await new Promise((resolver) => servidor.close(resolver));
    }
  }
}

await medir();
