import * as ort from '/ort/ort.wasm.min.mjs';
import {loadHead, suggest} from '/prior.mjs';

ort.env.wasm.numThreads = 1;
ort.env.wasm.proxy = false;
ort.env.wasm.wasmPaths = '/ort/';

const lado = 224;
const media = [0.485, 0.456, 0.406];
const desviacion = [0.229, 0.224, 0.225];
const superficie = new OffscreenCanvas(lado, lado);
const contexto = superficie.getContext('2d', {willReadFrequently: true});
contexto.imageSmoothingQuality = 'high';

function objetos() {
  const colores = ['#cd5036', '#39b59b', '#4188bc', '#efb947', '#646a82', '#cf78ac'];
  return colores.map((color, indice) => {
    const lienzo = new OffscreenCanvas(179 + 13 * indice, 147 + 7 * indice);
    const ctx = lienzo.getContext('2d');
    ctx.fillStyle = indice % 2 ? '#f0d9b6' : '#c8c0b9';
    ctx.fillRect(0, 0, lienzo.width, lienzo.height);
    ctx.fillStyle = '#aaa194';
    ctx.fillRect(0, 112, lienzo.width, lienzo.height - 112);
    ctx.fillStyle = color;
    ctx.strokeStyle = color;
    ctx.lineWidth = 9;
    if (indice % 3 === 0) {
      ctx.strokeRect(111, 63, 26, 34);
      ctx.fillRect(45, 50, 77, 69);
      ctx.fillStyle = '#eee3d7';
      ctx.fillRect(53, 56, 61, 8);
    } else if (indice % 3 === 1) {
      ctx.beginPath();
      ctx.arc(104, 85, 37, 0, 2 * Math.PI);
      ctx.fill();
      ctx.strokeStyle = '#ddd0b6';
      ctx.beginPath();
      ctx.ellipse(104, 85, 15, 34, 0.7, 0, 2 * Math.PI);
      ctx.stroke();
    } else {
      ctx.fillRect(80, 52, 43, 76);
      ctx.fillStyle = '#cdc2b8';
      ctx.fillRect(80, 48, 43, 8);
      ctx.fillRect(80, 120, 43, 6);
    }
    return lienzo;
  });
}

function tensor(imagen) {
  contexto.drawImage(imagen, 0, 0, lado, lado);
  const rgba = contexto.getImageData(0, 0, lado, lado).data;
  const area = lado * lado;
  const datos = new Float32Array(3 * area);
  for (let i = 0; i < area; i++) {
    for (let c = 0; c < 3; c++) datos[c * area + i] = (rgba[i * 4 + c] / 255 - media[c]) / desviacion[c];
  }
  return new ort.Tensor('float32', datos, [1, 3, lado, lado]);
}

function coseno(a, b) {
  if (a.length !== b.length) throw new Error('Los CLS tienen dimensiones distintas');
  let ab = 0;
  let aa = 0;
  let bb = 0;
  for (let i = 0; i < a.length; i++) {
    ab += a[i] * b[i];
    aa += a[i] * a[i];
    bb += b[i] * b[i];
  }
  if (aa === 0 || bb === 0) throw new Error('CLS de norma cero');
  return Math.max(-1, Math.min(1, ab / Math.sqrt(aa * bb)));
}

function percentil(valores, p) {
  const ordenados = valores.toSorted((a, b) => a - b);
  const posicion = (ordenados.length - 1) * p;
  const izquierda = Math.floor(posicion);
  return ordenados[izquierda] + (ordenados[Math.ceil(posicion)] - ordenados[izquierda]) * (posicion - izquierda);
}

async function inferir(sesion, imagen) {
  const entrada = tensor(imagen);
  let resultado;
  try {
    resultado = await sesion.extractor.run({pixel_values: entrada});
    const salida = resultado.last_hidden_state;
    const [lote, tokens, dimension] = salida.dims;
    if (salida.dims.length !== 3 || lote !== 1 || tokens !== 257 || ![384, 768].includes(dimension)) {
      throw new Error('La salida debe tener 257 tokens y 384 o 768 componentes en lote 1');
    }
    const cls = salida.data.slice(0, dimension);
    if (!cls.every(Number.isFinite)) throw new Error('CLS no finito');
    const inicio = performance.now();
    const decision = sesion.cabeza
      ? await clasificar(sesion, cls)
      : sesion.cabeza_json ? suggest(sesion.cabeza_json, cls) : null;
    return {cls, decision, cabeza_ms: decision ? performance.now() - inicio : null};
  } finally {
    entrada.dispose();
    for (const salida of Object.values(resultado ?? {})) salida.dispose();
  }
}

async function clasificar(sesion, cls) {
  const entrada = new ort.Tensor('float32', cls, [1, 384]);
  let salidas;
  try {
    salidas = await sesion.cabeza.run({cls: entrada});
    const valores = salidas.similitudes.data;
    const {clases, umbral_coseno: umbral} = sesion.politica;
    if (valores.length !== clases.length || !valores.every(Number.isFinite)) {
      throw new Error('La cabeza no devuelve una similitud finita por cada clase');
    }
    const indice = valores.indexOf(Math.max(...valores));
    const [a, b] = sesion.politica.confianza_top1_sigmoide ?? [0, 0];
    const z = Math.max(-40, Math.min(40, a + b * valores[indice]));
    return {
      classId: umbral !== null && valores[indice] >= umbral ? clases[indice] : null,
      best: clases[indice], score: valores[indice], confidence: 1 / (1 + Math.exp(-z)),
    };
  } finally {
    entrada.dispose();
    for (const salida of Object.values(salidas ?? {})) salida.dispose();
  }
}

function percentiles(muestras) {
  return {p50_ms: percentil(muestras, .5), p90_ms: percentil(muestras, .9), p95_ms: percentil(muestras, .95)};
}

function maxComponente(a, b) {
  let max = 0;
  for (let i = 0; i < a.length; i++) max = Math.max(max, Math.abs(a[i] - b[i]));
  return max;
}

async function ejecutarLote(extractor, imagenes, n) {
  const grupo = Array.from({length: n}, (_, i) => imagenes[i % imagenes.length]);
  const datos = new Float32Array(n * 3 * lado * lado);
  grupo.forEach((imagen, i) => {
    const muestra = tensor(imagen);
    datos.set(muestra.data, i * 3 * lado * lado);
    muestra.dispose();
  });
  const entrada = new ort.Tensor('float32', datos, [n, 3, lado, lado]);
  const inicio = performance.now();
  let resultados;
  try {
    resultados = await extractor.run({pixel_values: entrada});
    const salida = resultados.last_hidden_state;
    if (salida.dims.join(',') !== `${n},257,384`) throw new Error('La salida no conserva el lote');
    const primerCLS = salida.data.slice(0, 384);
    if (!primerCLS.every(Number.isFinite)) throw new Error('CLS no finito');
    return {ms: performance.now() - inicio, cls: primerCLS};
  } finally {
    entrada.dispose();
    for (const salida of Object.values(resultados ?? {})) salida.dispose();
  }
}

async function comprobarLotes(extractor, imagenes, lotes, cabeza) {
  if (!lotes.length) return null;
  const resultados = new Map(Array.from(new Set([1, ...lotes]), n => [n, []]));
  for (let i = 0; i < imagenes.length; i++) {
    const vistas = imagenes.slice(i).concat(imagenes.slice(0, i));
    for (const n of resultados.keys()) resultados.get(n).push(await ejecutarLote(extractor, vistas, n));
  }
  const base = resultados.get(1);
  return Object.fromEntries([...resultados].map(([n, mediciones]) => {
    const similitudes = mediciones.map(({cls}, i) => coseno(cls, base[i].cls));
    return [n, {
      muestra: mediciones.length, ...percentiles(mediciones.map(v => v.ms)),
      coseno_minimo: Math.min(...similitudes), coseno_mediano: percentil(similitudes, .5),
      error_componente_max: Math.max(...mediciones.map(({cls}, i) => maxComponente(cls, base[i].cls))),
      cambios_decision: cabeza ? mediciones.filter(
        ({cls}, i) => suggest(cabeza, cls).classId !== suggest(cabeza, base[i].cls).classId,
      ).length : null,
    }];
  }));
}

async function capturarR8(extractor, imagenes) {
  const partes = [];
  const codificar = datos => new Uint8Array(datos.buffer, datos.byteOffset, datos.byteLength).toBase64();
  for (const [i, imagen] of imagenes.slice(0, 2).entries()) {
    const entrada = tensor(imagen);
    let resultado;
    try {
      resultado = await extractor.run({pixel_values: entrada});
      const cls = resultado.last_hidden_state.data.slice(0, 384);
      partes.push({id: `dibujo-${i}`, entrada: codificar(entrada.data), cls: codificar(cls)});
    } finally {
      entrada.dispose();
      for (const tensor of Object.values(resultado ?? {})) tensor.dispose();
    }
  }
  return {formato: 'base64-float32-le', lote: 1, muestras: partes};
}

window.medir = async ({variantes, repeticiones, calentamientos, lotes = [], capturar = false}) => {
  const imagenes = objetos();
  const sesiones = new Map();
  const crear = ruta => ort.InferenceSession.create(ruta, {executionProviders: ['wasm'], graphOptimizationLevel: 'all'});
  try {
    for (const variante of variantes) {
      const reutilizado = sesiones.has(variante.extractor);
      const inicioExtractor = performance.now();
      if (!reutilizado) sesiones.set(variante.extractor, await crear(variante.extractor));
      variante.inicializacion = {extractor_ms: reutilizado ? null : performance.now() - inicioExtractor,
        extractor_reutilizado: reutilizado, cabeza_ms: null};
      variante.extractor = sesiones.get(variante.extractor);
      const inicioCabeza = performance.now();
      if (variante.cabeza) {
        const urlCabeza = variante.cabeza;
        variante.cabeza = await crear(urlCabeza);
        sesiones.set(urlCabeza, variante.cabeza);
        const respuesta = await fetch(variante.politica);
        if (!respuesta.ok) throw new Error('No se pudo cargar la política T1');
        variante.politica = await respuesta.json();
      }
      if (variante.cabeza_json) {
        const respuesta = await fetch(variante.cabeza_json);
        if (!respuesta.ok) throw new Error('No se pudo cargar la cabeza JSON');
        variante.cabeza_json = await loadHead(await respuesta.json(), {espacio: variante.espacio});
      }
      if (variante.cabeza || variante.cabeza_json) variante.inicializacion.cabeza_ms = performance.now() - inicioCabeza;
      variante.tiempos_cabeza = [];
      variante.decisiones = [];
      variante.tiempos = [];
      variante.cls = [];
    }
    for (let i = 0; i < repeticiones + calentamientos; i++) {
      // Rota el orden para que todos los modelos compartan carga y calentamiento.
      for (let j = 0; j < variantes.length; j++) {
        const variante = variantes[(i + j) % variantes.length];
        const inicio = performance.now();
        const {cls, decision, cabeza_ms} = await inferir(variante, imagenes[i % imagenes.length]);
        const ms = performance.now() - inicio;
        if (i >= calentamientos) {
          variante.tiempos.push(ms);
          variante.cls.push(cls);
          variante.decisiones.push(decision);
          if (cabeza_ms !== null) variante.tiempos_cabeza.push(cabeza_ms);
        }
      }
    }
    const referencia = variantes[0];
    const p90 = percentil(referencia.tiempos, 0.9);
    const metricas = Object.fromEntries(variantes.map(({id, tiempos, cls, tiempos_cabeza, inicializacion, decisiones}) => {
      const repeticiones = cls.slice(imagenes.length);
      const diferencia = repeticiones.length
        ? Math.max(...repeticiones.map((x, i) => maxComponente(x, cls[i % imagenes.length]))) : null;
      const cambios = repeticiones.length && decisiones[0]
        ? decisiones.slice(imagenes.length).filter((d, i) => d.classId !== decisiones[i % imagenes.length].classId).length
        : null;
      const cosenos = cls[0].length === referencia.cls[0].length
        ? cls.map((vector, i) => coseno(vector, referencia.cls[i])) : null;
      return [id, {
        ...percentiles(tiempos), inicializacion, estabilidad: {error_componente_max: diferencia, cambios_decision: cambios},
        cabeza: tiempos_cabeza.length ? {...percentiles(tiempos_cabeza), muestras_ms: tiempos_cabeza} : null,
        incremento_pareado: id === referencia.id ? null : percentiles(tiempos.map((ms, i) => ms - referencia.tiempos[i])),
        p90_relativo: percentil(tiempos, 0.9) / p90,
        coseno_mediano: cosenos && percentil(cosenos, 0.5), coseno_minimo: cosenos && Math.min(...cosenos),
        tiempos_ms: tiempos,
      }];
    }));
    const exportados = variantes.filter(({id}) => id.startsWith('extractor-'));
    const coseno_fp32_q8_minimo = exportados.length === 2 && exportados[0].cls[0].length === exportados[1].cls[0].length
      ? Math.min(...exportados[0].cls.map((cls, i) => coseno(cls, exportados[1].cls[i])))
      : null;
    const json = variantes.find(v => v.cabeza_json);
    const onnx = variantes.find(v => v.cabeza);
    const equivalencia_cabezas = json && onnx ? {
      n: onnx.decisiones.length,
      cambios_clase: onnx.decisiones.filter((d, i) => d.classId !== json.decisiones[i].classId).length,
      cambios_top1: onnx.decisiones.filter((d, i) => d.best !== json.decisiones[i].best).length,
      error_puntuacion_max: Math.max(...onnx.decisiones.map((d, i) => Math.abs(d.score - json.decisiones[i].score))),
      error_confianza_max: Math.max(...onnx.decisiones.map((d, i) => Math.abs(d.confidence - json.decisiones[i].confidence))),
    } : null;
    const sensibilidad_lotes = await comprobarLotes(referencia.extractor, imagenes, lotes, json?.cabeza_json);
    const captura_r8 = capturar ? await capturarR8(referencia.extractor, imagenes) : null;
    return {metricas, coseno_fp32_q8_minimo, equivalencia_cabezas, sensibilidad_lotes, ...(captura_r8 ? {captura_r8} : {})};
  } finally {
    await Promise.all([...sesiones.values()].map(sesion => sesion.release()));
  }
};
