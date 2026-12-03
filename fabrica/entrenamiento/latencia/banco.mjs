import * as ort from '/ort/ort.wasm.min.mjs';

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
    if (salida.dims.join(',') !== '1,257,384') throw new Error('La salida debe ser [1, 257, 384]');
    const cls = salida.data.slice(0, 384);
    if (!cls.every(Number.isFinite)) throw new Error('CLS no finito');
    if (sesion.cabeza) await clasificar(sesion, cls);
    return cls;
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
    return umbral !== null && valores[indice] >= umbral ? clases[indice] : null;
  } finally {
    entrada.dispose();
    for (const salida of Object.values(salidas ?? {})) salida.dispose();
  }
}

window.medir = async ({variantes, repeticiones, calentamientos}) => {
  const imagenes = objetos();
  const sesiones = new Map();
  const crear = ruta => ort.InferenceSession.create(ruta, {executionProviders: ['wasm'], graphOptimizationLevel: 'all'});
  try {
    for (const variante of variantes) {
      if (!sesiones.has(variante.extractor)) sesiones.set(variante.extractor, await crear(variante.extractor));
      variante.extractor = sesiones.get(variante.extractor);
      if (variante.cabeza) {
        const urlCabeza = variante.cabeza;
        variante.cabeza = await crear(urlCabeza);
        sesiones.set(urlCabeza, variante.cabeza);
        const respuesta = await fetch(variante.politica);
        if (!respuesta.ok) throw new Error('No se pudo cargar la política T1');
        variante.politica = await respuesta.json();
      }
      variante.tiempos = [];
      variante.cls = [];
    }
    for (let i = 0; i < repeticiones + calentamientos; i++) {
      // Rota el orden para que todos los modelos compartan carga y calentamiento.
      for (let j = 0; j < variantes.length; j++) {
        const variante = variantes[(i + j) % variantes.length];
        const inicio = performance.now();
        const cls = await inferir(variante, imagenes[i % imagenes.length]);
        const ms = performance.now() - inicio;
        if (i >= calentamientos) {
          variante.tiempos.push(ms);
          variante.cls.push(cls);
        }
      }
    }
    const referencia = variantes[0];
    const p90 = percentil(referencia.tiempos, 0.9);
    const metricas = Object.fromEntries(variantes.map(({id, tiempos, cls}) => {
      const cosenos = cls.map((vector, i) => coseno(vector, referencia.cls[i]));
      return [id, {
        p50_ms: percentil(tiempos, 0.5), p90_ms: percentil(tiempos, 0.9),
        p90_relativo: percentil(tiempos, 0.9) / p90,
        coseno_mediano: percentil(cosenos, 0.5), coseno_minimo: Math.min(...cosenos),
        tiempos_ms: tiempos,
      }];
    }));
    const exportados = variantes.filter(({id}) => id.startsWith('extractor-'));
    const coseno_fp32_q8_minimo = exportados.length === 2
      ? Math.min(...exportados[0].cls.map((cls, i) => coseno(cls, exportados[1].cls[i])))
      : null;
    return {metricas, coseno_fp32_q8_minimo};
  } finally {
    await Promise.all([...sesiones.values()].map(sesion => sesion.release()));
  }
};
