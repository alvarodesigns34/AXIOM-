#!/usr/bin/env node
// Validación de la coordinación de AXIOM 3.0, sin dependencias.
//   node scripts/axiom3/validar.mjs                                → contratos, taxonomía, presupuesto y registro
//   node scripts/axiom3/validar.mjs --carril <rama> --base <ref>   → además, que la rama solo cambia sus rutas
// Sale con código 1 si hay errores.
import {readFileSync, readdirSync, statSync, existsSync} from 'node:fs';
import {join, relative, sep} from 'node:path';
import {execFileSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';

export const COCO80 = ['person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck', 'boat', 'traffic light',
  'fire hydrant', 'stop sign', 'parking meter', 'bench', 'bird', 'cat', 'dog', 'horse', 'sheep', 'cow', 'elephant', 'bear', 'zebra',
  'giraffe', 'backpack', 'umbrella', 'handbag', 'tie', 'suitcase', 'frisbee', 'skis', 'snowboard', 'sports ball', 'kite',
  'baseball bat', 'baseball glove', 'skateboard', 'surfboard', 'tennis racket', 'bottle', 'wine glass', 'cup', 'fork', 'knife',
  'spoon', 'bowl', 'banana', 'apple', 'sandwich', 'orange', 'broccoli', 'carrot', 'hot dog', 'pizza', 'donut', 'cake', 'chair',
  'couch', 'potted plant', 'bed', 'dining table', 'toilet', 'tv', 'laptop', 'mouse', 'remote', 'keyboard', 'cell phone',
  'microwave', 'oven', 'toaster', 'sink', 'refrigerator', 'book', 'clock', 'vase', 'scissors', 'teddy bear', 'hair drier',
  'toothbrush'];

// Clases que nunca pueden ser activas, aunque alguien las añada a la taxonomía.
const PROHIBIDAS_EN = ['person', 'face', 'license plate', 'identity document', 'payment card', 'weapon'];

/** Subconjunto de JSON Schema 2020-12 suficiente para los contratos de coordinacion/contratos. */
export function validarEsquema(valor, esquema, raiz = esquema, ruta = '$') {
  const errores = [];
  if (esquema.$ref) {
    const nombre = esquema.$ref.replace('#/$defs/', '');
    return validarEsquema(valor, raiz.$defs[nombre], raiz, ruta);
  }
  const tipoDe = v => v === null ? 'null' : Array.isArray(v) ? 'array' : Number.isInteger(v) ? 'integer' : typeof v;
  if (esquema.type) {
    const tipos = [].concat(esquema.type), t = tipoDe(valor);
    if (!tipos.some(x => x === t || (x === 'number' && t === 'integer'))) return [`${ruta}: se esperaba ${tipos.join('|')} y es ${t}`];
  }
  if (esquema.enum && !esquema.enum.some(e => e === valor)) errores.push(`${ruta}: ${JSON.stringify(valor)} no está en ${JSON.stringify(esquema.enum)}`);
  if ('const' in esquema && esquema.const !== valor) errores.push(`${ruta}: debe ser ${JSON.stringify(esquema.const)}`);
  if (typeof valor === 'string') {
    if (esquema.minLength !== undefined && valor.length < esquema.minLength) errores.push(`${ruta}: demasiado corto`);
    if (esquema.pattern && !new RegExp(esquema.pattern, 'u').test(valor)) errores.push(`${ruta}: «${valor}» no cumple ${esquema.pattern}`);
  }
  if (typeof valor === 'number') {
    if (esquema.minimum !== undefined && valor < esquema.minimum) errores.push(`${ruta}: menor que ${esquema.minimum}`);
    if (esquema.maximum !== undefined && valor > esquema.maximum) errores.push(`${ruta}: mayor que ${esquema.maximum}`);
  }
  if (Array.isArray(valor)) {
    if (esquema.minItems !== undefined && valor.length < esquema.minItems) errores.push(`${ruta}: menos de ${esquema.minItems} elementos`);
    if (esquema.maxItems !== undefined && valor.length > esquema.maxItems) errores.push(`${ruta}: más de ${esquema.maxItems} elementos`);
    if (esquema.items) valor.forEach((v, i) => errores.push(...validarEsquema(v, esquema.items, raiz, `${ruta}[${i}]`)));
  }
  if (tipoDe(valor) === 'object') {
    for (const k of esquema.required ?? []) if (!(k in valor)) errores.push(`${ruta}: falta «${k}»`);
    for (const [k, v] of Object.entries(valor)) {
      if (esquema.properties?.[k]) errores.push(...validarEsquema(v, esquema.properties[k], raiz, `${ruta}.${k}`));
      else if (esquema.additionalProperties === false) errores.push(`${ruta}: propiedad no permitida «${k}»`);
      else if (typeof esquema.additionalProperties === 'object') errores.push(...validarEsquema(v, esquema.additionalProperties, raiz, `${ruta}.${k}`));
    }
  }
  return errores;
}

const leer = p => JSON.parse(readFileSync(p, 'utf8'));
// Un conjunto con entrenamiento «condicionado» solo vale si la ficha remite a una recepción integrada que lo certifica.
const condicionesVerificadas = (raiz, ruta) => {
  if (typeof ruta !== 'string' || !ruta.startsWith('coordinacion/solicitudes/') || !existsSync(join(raiz, ruta))) return false;
  try { return leer(join(raiz, ruta)).openimages_entrenamiento_condicionado_verificado === true; } catch { return false; }
};
const esquemas = raiz => Object.fromEntries(readdirSync(join(raiz, 'coordinacion/contratos')).filter(f => f.endsWith('.schema.json'))
  .map(f => [f.replace('.schema.json', ''), leer(join(raiz, 'coordinacion/contratos', f))]));

/** Comprobaciones semánticas de la taxonomía (además del esquema). */
export function validarTaxonomia(tax) {
  const errores = [];
  const grupos = new Set(tax.grupos.map(g => g.id));
  const ids = new Map();
  for (const c of [...tax.clases, ...tax.excluidas]) ids.set(c.id, (ids.get(c.id) ?? 0) + 1);
  for (const [id, n] of ids) if (n > 1) errores.push(`taxonomía: id repetido «${id}»`);
  for (const c of tax.clases) {
    if (!grupos.has(c.grupo)) errores.push(`taxonomía: «${c.id}» usa el grupo inexistente «${c.grupo}»`);
    if (c.fuentes.coco && !COCO80.includes(c.fuentes.coco)) errores.push(`taxonomía: «${c.id}» apunta a la clase COCO inexistente «${c.fuentes.coco}»`);
    for (const p of [c.en, ...c.prompts_en]) if (PROHIBIDAS_EN.includes(p.toLowerCase())) errores.push(`taxonomía: «${c.id}» usa el término prohibido «${p}»`);
  }
  for (const p of PROHIBIDAS_EN) if (!tax.excluidas.some(x => x.en.toLowerCase() === p)) errores.push(`taxonomía: «${p}» debe figurar en excluidas`);
  const coco = [...tax.clases.map(c => c.fuentes.coco), ...tax.excluidas.map(x => x.coco)].filter(Boolean);
  for (const nombre of COCO80) {
    const n = coco.filter(x => x === nombre).length;
    if (n !== 1) errores.push(`taxonomía: la clase COCO «${nombre}» debe tener exactamente un destino (tiene ${n})`);
  }
  return errores;
}

const PREFIJOS = {'base-': ['claude', 'produccion'], 'antigravity-': ['antigravity'], 'codex-': ['codex'], 'claude-': ['claude']};

/** Valida todas las fichas del registro y sus referencias cruzadas. */
export function validarRegistro(raiz) {
  const errores = [], es = esquemas(raiz), dir = join(raiz, 'coordinacion/registro');
  const cargar = (sub, esquema) => {
    const d = join(dir, sub);
    if (!existsSync(d)) return [];
    return readdirSync(d).filter(f => f.endsWith('.json')).map(f => {
      const ruta = `coordinacion/registro/${sub}/${f}`;
      let datos;
      try { datos = leer(join(d, f)); } catch (e) { errores.push(`${ruta}: JSON inválido (${e.message})`); return null; }
      errores.push(...validarEsquema(datos, es[esquema]).map(m => `${ruta}: ${m}`));
      const prefijo = Object.keys(PREFIJOS).find(p => f.startsWith(p));
      if (!prefijo) errores.push(`${ruta}: el nombre debe empezar por ${Object.keys(PREFIJOS).join(', ')}`);
      else if (datos.carril && !PREFIJOS[prefijo].includes(datos.carril)) errores.push(`${ruta}: el carril «${datos.carril}» no corresponde al prefijo «${prefijo}»`);
      if (sub === 'decisiones' && !f.startsWith('base-') && !f.startsWith('claude-')) errores.push(`${ruta}: solo el carril claude escribe decisiones`);
      return {ruta, datos};
    }).filter(Boolean);
  };
  const modelos = cargar('modelos', 'modelo'), datos = cargar('datos', 'conjunto');
  const resultados = cargar('resultados', 'resultado'), decisiones = cargar('decisiones', 'decision');
  const clave = m => `${m.datos.id}@${m.datos.version}`;
  const unico = (lista, f, que) => {
    const vistos = new Set();
    for (const x of lista) { const k = f(x); if (vistos.has(k)) errores.push(`${x.ruta}: ${que} repetido «${k}»`); vistos.add(k); }
    return vistos;
  };
  const claves = unico(modelos, clave, 'modelo'), conjuntos = unico(datos, x => x.datos.id, 'conjunto');
  const ids = unico(resultados, x => x.datos.id, 'resultado');
  unico(decisiones, x => x.datos.id, 'decisión');
  const porId = new Map(datos.map(x => [x.datos.id, x.datos]));
  for (const m of modelos) {
    for (const r of m.datos.resultados ?? []) if (!ids.has(r)) errores.push(`${m.ruta}: el resultado «${r}» no existe`);
    for (const d of m.datos.licencias?.datos ?? []) {
      if (!conjuntos.has(d)) { errores.push(`${m.ruta}: el conjunto «${d}» no está registrado`); continue; }
      const c = porId.get(d);
      if (['candidato', 'produccion'].includes(m.datos.estado) && (!c.licencia.verificada || !(c.usos.entrenamiento === 'permitido'
          || (c.usos.entrenamiento === 'condicionado' && condicionesVerificadas(raiz, m.datos.licencias.recepcion)))))
        errores.push(`${m.ruta}: usa «${d}», cuya licencia no está verificada o no permite entrenar`);
    }
    if (m.datos.estado === 'candidato' && !m.datos.licencias?.pesos?.verificada) errores.push(`${m.ruta}: un candidato necesita la licencia de los pesos verificada`);
    if (m.datos.estado === 'candidato' && !(m.datos.artefactos?.length)) errores.push(`${m.ruta}: un candidato necesita artefactos con sha256`);
    for (const a of m.datos.artefactos ?? []) {
      // Los artefactos presentes en el repositorio (los de producción) deben coincidir byte a byte con su ficha.
      if (!a.ruta || !existsSync(join(raiz, a.ruta))) continue;
      const bytes = readFileSync(join(raiz, a.ruta));
      if (bytes.length !== a.bytes) errores.push(`${m.ruta}: ${a.ruta} mide ${bytes.length} bytes, no ${a.bytes}`);
      else if (createHash('sha256').update(bytes).digest('hex') !== a.sha256) errores.push(`${m.ruta}: el SHA-256 de ${a.ruta} no coincide`);
    }
    if (m.datos.estado === 'produccion' && m.datos.carril !== 'produccion') errores.push(`${m.ruta}: solo el integrador marca un modelo como de producción`);
  }
  for (const r of resultados) {
    if (r.datos.modelo && !claves.has(r.datos.modelo)) errores.push(`${r.ruta}: el modelo «${r.datos.modelo}» no está registrado`);
    if (r.datos.referencia && !claves.has(r.datos.referencia)) errores.push(`${r.ruta}: la referencia «${r.datos.referencia}» no está registrada`);
    if (r.datos.sellado && r.datos.carril !== 'claude') errores.push(`${r.ruta}: solo el evaluador publica resultados sellados`);
    for (const c of r.datos.conjuntos ?? []) if (!conjuntos.has(c)) errores.push(`${r.ruta}: el conjunto «${c}» no está registrado`);
  }
  for (const d of decisiones) {
    if (!claves.has(d.datos.modelo)) errores.push(`${d.ruta}: el modelo «${d.datos.modelo}» no está registrado`);
    for (const r of d.datos.resultados ?? []) if (!ids.has(r)) errores.push(`${d.ruta}: el resultado «${r}» no existe`);
    if (d.datos.decision === 'proponer_produccion' && !d.datos.autorizacion_propietario.necesaria) errores.push(`${d.ruta}: pasar a producción siempre necesita autorización del propietario`);
  }
  return errores;
}

/** Listas selladas, registro de consultas y recetas de la fábrica. */
export function validarEvaluacion(raiz) {
  const errores = [], es = esquemas(raiz);
  const dirSellado = join(raiz, 'fabrica/evaluacion/sellado');
  if (existsSync(dirSellado)) for (const f of readdirSync(dirSellado).filter(f => f.endsWith('.jsonl'))) {
    readFileSync(join(dirSellado, f), 'utf8').split('\n').forEach((l, n) => {
      if (!l.trim()) return;
      const ruta = `fabrica/evaluacion/sellado/${f}:${n + 1}`;
      let d; try { d = JSON.parse(l); } catch { errores.push(`${ruta}: JSON inválido`); return; }
      errores.push(...validarEsquema(d, es.sellado).map(m => `${ruta}: ${m}`));
      if (!('id' in d) && !('prefijo' in d)) errores.push(`${ruta}: necesita id o prefijo`);
    });
  }
  const consultas = join(raiz, 'fabrica/evaluacion/consultas.jsonl');
  if (existsSync(consultas)) {
    const presupuesto = leer(join(raiz, 'coordinacion/presupuesto.json'));
    const lineas = readFileSync(consultas, 'utf8').split('\n').filter(l => l.trim()).map(l => JSON.parse(l));
    const vistos = new Set(), porFase = {};
    for (const c of lineas) {
      const clave = `${c.modelo}|${c.protocolo}`;
      if (vistos.has(clave)) errores.push(`consultas.jsonl: ${c.modelo} consultó ${c.protocolo} más de una vez`);
      vistos.add(clave); porFase[c.fase] = (porFase[c.fase] ?? 0) + 1;
      const r = join(raiz, 'coordinacion/registro/resultados', `${c.resultado}.json`);
      if (!existsSync(r)) errores.push(`consultas.jsonl: el resultado «${c.resultado}» no existe`);
      else if (!leer(r).sellado) errores.push(`consultas.jsonl: «${c.resultado}» no es un resultado sellado`);
    }
    for (const [fase, n] of Object.entries(porFase)) if (n > presupuesto.conjunto_final.evaluaciones_por_fase) errores.push(`consultas.jsonl: ${n} consultas selladas en ${fase}`);
  }
  // Toda decisión que integra o propone producción debe estar respaldada por sus criterios.
  const dirDec = join(raiz, 'coordinacion/registro/decisiones');
  if (existsSync(dirDec)) for (const f of readdirSync(dirDec).filter(f => f.endsWith('.json'))) {
    const d = leer(join(dirDec, f)), c = Object.fromEntries(d.criterios.map(x => [x.criterio, x.cumple]));
    const g19 = ['G1', 'G2', 'G3', 'G4', 'G5', 'G6', 'G7', 'G8', 'G9'];
    if (['integrar_en_pruebas', 'proponer_produccion'].includes(d.decision) && !g19.every(g => c[g] === true))
      errores.push(`coordinacion/registro/decisiones/${f}: «${d.decision}» exige G1–G9 cumplidos`);
    if (d.decision === 'proponer_produccion' && (c.G10 !== true || d.autorizacion_propietario.concedida !== true))
      errores.push(`coordinacion/registro/decisiones/${f}: producción sin autorización del propietario`);
  }
  // Recetas de la fábrica.
  const recetas = [];
  const buscar = d => { for (const e of readdirSync(d, {withFileTypes: true})) {
    if (e.isDirectory() && !['local', 'salida', 'node_modules', '__pycache__'].includes(e.name)) buscar(join(d, e.name));
    else if (e.name === 'receta.json') recetas.push(join(d, e.name));
  } };
  if (existsSync(join(raiz, 'fabrica'))) buscar(join(raiz, 'fabrica'));
  const conjuntos = new Set(existsSync(join(raiz, 'coordinacion/registro/datos')) ? readdirSync(join(raiz, 'coordinacion/registro/datos')).filter(f => f.endsWith('.json')).map(f => leer(join(raiz, 'coordinacion/registro/datos', f)).id) : []);
  for (const r of recetas) {
    const ruta = relative(raiz, r).split(sep).join('/');
    let d; try { d = leer(r); } catch (e) { errores.push(`${ruta}: JSON inválido`); continue; }
    errores.push(...validarEsquema(d, es.receta).map(m => `${ruta}: ${m}`));
    for (const c of d.datos ?? []) if (!conjuntos.has(c)) errores.push(`${ruta}: el conjunto «${c}» no está registrado`);
    const req = join(r, '..', d.requisitos ?? '');
    if (!d.requisitos || !existsSync(req)) errores.push(`${ruta}: falta ${d.requisitos}`);
    else for (const l of readFileSync(req, 'utf8').split('\n').map(x => x.split('#')[0].trim()).filter(Boolean))
      if (!l.startsWith('-') && !/==/.test(l)) errores.push(`${ruta}: «${l}» en ${d.requisitos} no fija versión (==)`);
  }
  // Cabezas T1 para la app: contrato y clases activas de la taxonomía.
  const clasesTax = new Set(leer(join(raiz, 'coordinacion/taxonomia/objetos.json')).clases.map(c => c.id));
  const cabezas = [];
  const fixture = join(raiz, 'test/fixtures/cabeza-paridad.json');
  if (existsSync(fixture)) leer(fixture).cabezas.forEach((c, i) => cabezas.push([`test/fixtures/cabeza-paridad.json#${i}`, c]));
  const dirCab = join(raiz, 'public/models/cabezas');
  if (existsSync(dirCab)) for (const f of readdirSync(dirCab).filter(f => f.endsWith('.json'))) cabezas.push([`public/models/cabezas/${f}`, leer(join(dirCab, f))]);
  for (const [ruta, c] of cabezas) {
    // Vocabulario abierto (axiom3-cabeza-2): contrato propio, conceptos fuera de la taxonomía cerrada.
    if (c.formato === 'axiom3-cabeza-2') {
      errores.push(...validarEsquema(c, es['cabeza-vocab']).map(m => `${ruta}: ${m}`));
      if (c.pesos?.forma?.[0] !== c.conceptos?.length) errores.push(`${ruta}: la forma de los pesos no coincide con los conceptos`);
      continue;
    }
    errores.push(...validarEsquema(c, es.cabeza).map(m => `${ruta}: ${m}`));
    for (const id of c.clases ?? []) if (!clasesTax.has(id)) errores.push(`${ruta}: la clase «${id}» no está en la taxonomía`);
    if (c.tipo === 'lineal' && !c.sesgo) errores.push(`${ruta}: una cabeza lineal necesita sesgo`);
  }
  return errores;
}

export function validarPresupuesto(p) {
  const errores = [];
  if (p.economico?.usd_autorizados_axiom3 !== 0 && !p.economico?.autorizacion_propietario)
    errores.push('presupuesto: un gasto distinto de 0 USD necesita economico.autorizacion_propietario con la referencia de la autorización');
  const mi = p.economico?.mistral ?? {};
  // La fábrica solo usa Mistral con autorización expresa del propietario y dentro del tope global.
  if (mi.uso_permitido_fabrica_usd !== 0) {
    const a = mi.autorizacion_fabrica;
    if (!a || !/^\d{4}-\d{2}-\d{2}$/.test(a.fecha ?? '') || !(a.referencia ?? '').trim())
      errores.push('presupuesto: la fábrica no puede usar créditos de Mistral sin autorizacion_fabrica {fecha, referencia}');
    if (!(mi.uso_permitido_fabrica_usd <= (mi.tope_usd_produccion ?? 0)))
      errores.push('presupuesto: el uso de la fábrica no puede superar el tope global de Mistral');
  }
  if (!p.fases?.[p.fase_actual]?.autorizada) errores.push(`presupuesto: la fase actual ${p.fase_actual} no está autorizada`);
  // Solo el propietario autoriza fases: toda fase distinta de F0 marcada como autorizada debe citar su autorización.
  for (const [id, f] of Object.entries(p.fases ?? {})) {
    if (id === 'F0' || !f.autorizada) continue;
    const a = f.autorizacion_propietario;
    if (!a || !/^\d{4}-\d{2}-\d{2}$/.test(a.fecha ?? '') || !(a.referencia ?? '').trim())
      errores.push(`presupuesto: ${id} está autorizada sin autorizacion_propietario {fecha, referencia}`);
  }
  return errores;
}

export const ESTADOS_HITO = ['pendiente', 'en_curso', 'publicada', 'cambios_solicitados', 'auditada', 'integrada', 'descartada'];
const ORDEN_FASE = f => Number(String(f).replace(/^F/, ''));

/**
 * Coherencia del registro de hitos (coordinacion/hitos.json) con el presupuesto, los carriles y git.
 * git: función opcional (args) => salida o null si git no está disponible o el objeto no existe.
 */
export function validarHitos(doc, presupuesto, carriles, {git = null, existe = () => true, contratos = null} = {}) {
  const errores = [], avisos = [];
  const hitos = doc?.hitos ?? [];
  const porId = new Map();
  for (const h of hitos) {
    const donde = `hitos: ${h.id ?? '(sin id)'}`;
    if (!h.id || !h.carril || !h.fase || !h.titulo) { errores.push(`${donde}: faltan id, carril, fase o título`); continue; }
    if (porId.has(h.id)) errores.push(`${donde}: id repetido`);
    porId.set(h.id, h);
    if (!carriles.carriles[h.carril]) errores.push(`${donde}: carril desconocido «${h.carril}»`);
    if (!presupuesto.fases?.[h.fase]) errores.push(`${donde}: fase desconocida «${h.fase}»`);
    if (!ESTADOS_HITO.includes(h.estado)) errores.push(`${donde}: estado desconocido «${h.estado}»`);
    for (const k of ['depende_de', 'defectos_bloqueantes', 'criterios', 'bloquea', 'contratos', 'entregas'])
      if (h[k] != null && !(Array.isArray(h[k]) && h[k].every(x => typeof x === 'string'))) errores.push(`${donde}: «${k}» debe ser una lista de textos`);
    if (!['integrada', 'descartada'].includes(h.estado) && !h.criterios?.length) errores.push(`${donde}: un hito abierto necesita criterios de aceptación`);
    const pub = [].concat(h.commits?.publicado ?? []), integ = [].concat(h.commits?.integrado ?? []);
    const defectos = h.defectos_bloqueantes ?? [];
    if (['publicada', 'cambios_solicitados', 'auditada', 'integrada'].includes(h.estado) && h.tipo !== 'hito' && !pub.length)
      errores.push(`${donde}: «${h.estado}» exige commits.publicado`);
    if (['cambios_solicitados', 'auditada', 'integrada'].includes(h.estado)) {
      if (!h.auditoria) errores.push(`${donde}: «${h.estado}» exige la referencia de su auditoría`);
      else if (!existe(h.auditoria)) errores.push(`${donde}: no existe la auditoría ${h.auditoria}`);
    }
    if (h.estado === 'cambios_solicitados' && !defectos.length) errores.push(`${donde}: cambios_solicitados sin defectos_bloqueantes`);
    if (['auditada', 'integrada'].includes(h.estado) && defectos.length) errores.push(`${donde}: «${h.estado}» con defectos bloqueantes abiertos`);
    if (h.estado === 'integrada' && h.tipo !== 'hito' && !integ.length) errores.push(`${donde}: integrada sin commits.integrado`);
    for (const c of [...pub, ...integ]) if (!/^[0-9a-f]{40}$/.test(c)) errores.push(`${donde}: commit «${c}» no es un SHA-1 completo`);
    if (git) {
      for (const c of integ) {
        if (git(['cat-file', '-e', `${c}^{commit}`]) === null) errores.push(`${donde}: el commit integrado ${c.slice(0, 7)} no existe`);
        else if (git(['merge-base', '--is-ancestor', c, 'HEAD']) === null) errores.push(`${donde}: el commit integrado ${c.slice(0, 7)} no está en la historia de HEAD`);
      }
      for (const c of pub) if (git(['cat-file', '-e', `${c}^{commit}`]) === null) avisos.push(`${donde}: el commit publicado ${c.slice(0, 7)} no está en este clon`);
    }
    // Trabajo de una fase no autorizada: solo se puede planificar.
    const fase = presupuesto.fases?.[h.fase];
    if (fase && !fase.autorizada && !['pendiente', 'descartada'].includes(h.estado))
      errores.push(`${donde}: la fase ${h.fase} no está autorizada y el hito está «${h.estado}»`);
    for (const id of h.contratos ?? []) if (contratos && !contratos.has(id)) errores.push(`${donde}: usa el contrato «${id}», que no es la versión vigente`);
  }
  for (const h of hitos) {
    for (const d of h.depende_de ?? []) {
      const dep = porId.get(d);
      if (!dep) { errores.push(`hitos: ${h.id} depende de «${d}», que no existe`); continue; }
      if (ORDEN_FASE(dep.fase) > ORDEN_FASE(h.fase)) errores.push(`hitos: ${h.id} (${h.fase}) depende de ${d} (${dep.fase}), de una fase posterior`);
      if (h.estado === 'integrada' && dep.estado !== 'integrada') errores.push(`hitos: ${h.id} está integrada pero su dependencia ${d} está «${dep.estado}»`);
    }
  }
  // Ciclos en las dependencias.
  const visita = new Map();
  const dfs = id => {
    if (visita.get(id) === 1) return true;
    if (visita.get(id) === 2) return false;
    visita.set(id, 1);
    const ciclo = (porId.get(id)?.depende_de ?? []).some(d => porId.has(d) && dfs(d));
    visita.set(id, 2);
    return ciclo;
  };
  for (const id of porId.keys()) if (dfs(id)) { errores.push(`hitos: hay un ciclo de dependencias que pasa por ${id}`); break; }
  // Autorizaciones: una fase autorizada exige el cierre de la anterior; una autorización condicionada, sus condiciones.
  for (const [id, f] of Object.entries(presupuesto.fases ?? {})) {
    const cond = f.autorizacion_condicionada;
    if (cond) for (const c of cond.hitos_requeridos ?? []) if (!porId.has(c)) errores.push(`presupuesto: ${id} condicionada a «${c}», que no es un hito`);
    if (id === 'F0' || !f.autorizada) continue;
    const cierre = porId.get(`F${ORDEN_FASE(id) - 1}-cierre`);
    if (cierre && cierre.estado !== 'integrada') errores.push(`presupuesto: ${id} está autorizada pero ${cierre.id} está «${cierre.estado}»`);
    for (const c of cond?.hitos_requeridos ?? []) {
      const h = porId.get(c);
      if (h && h.estado !== 'integrada') errores.push(`presupuesto: ${id} está activada pero su condición ${c} está «${h.estado}»`);
    }
  }
  if (presupuesto.fase_actual && ORDEN_FASE(presupuesto.fase_actual) > 0) {
    const cierre = porId.get(`F${ORDEN_FASE(presupuesto.fase_actual) - 1}-cierre`);
    if (cierre && cierre.estado !== 'integrada') errores.push(`presupuesto: fase_actual ${presupuesto.fase_actual} sin ${cierre.id} integrado`);
  }
  return {errores, avisos};
}

/** Versiones vigentes de los contratos ($id) y referencias $schema obsoletas en el registro. */
export function validarContratos(raiz) {
  const errores = [], vigentes = new Set();
  const dirC = join(raiz, 'coordinacion/contratos');
  for (const f of readdirSync(dirC).filter(f => f.endsWith('.schema.json'))) {
    const id = leer(join(dirC, f)).$id;
    if (!id) errores.push(`contratos: ${f} sin $id`);
    else vigentes.add(id);
  }
  const dir = join(raiz, 'coordinacion/registro');
  for (const sub of existsSync(dir) ? readdirSync(dir) : []) {
    const d = join(dir, sub);
    if (!statSync(d).isDirectory()) continue;
    for (const f of readdirSync(d).filter(f => f.endsWith('.json'))) {
      const s = leer(join(d, f)).$schema;
      if (s && !existsSync(join(d, s))) errores.push(`coordinacion/registro/${sub}/${f}: $schema «${s}» no existe`);
    }
  }
  return {errores, vigentes};
}

/** Glob mínimo: «*» final o prefijo literal. */
const encaja = (rama, patron) => patron.endsWith('*') ? rama.startsWith(patron.slice(0, -1)) : rama === patron;

export function carrilDeRama(rama, carriles) {
  if (rama === carriles.integracion.rama || rama === carriles.produccion.rama) return null;
  for (const [id, c] of Object.entries(carriles.carriles)) if (c.ramas.some(p => encaja(rama, p))) return id;
  return undefined;
}

const SECRETOS = [
  [/sk-[A-Za-z0-9_-]{20,}/, 'clave con formato sk-…'],
  [/AKIA[0-9A-Z]{16}/, 'clave de acceso de AWS'],
  [/-----BEGIN [A-Z ]*PRIVATE KEY-----/, 'clave privada'],
  [/eyJ[A-Za-z0-9_-]{20,}\.eyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{10,}/, 'JWT'],
  [/gh[pousr]_[A-Za-z0-9]{30,}/, 'token de GitHub'],
  [/hf_[A-Za-z0-9]{30,}/, 'token de Hugging Face'],
  [/AIza[0-9A-Za-z_-]{35}/, 'clave de API de Google']
];

/**
 * Comprueba que una rama de carril solo toca sus rutas, sin binarios grandes ni secretos.
 * archivos: [{ruta, bytes, texto?}] con las rutas cambiadas respecto a la base.
 */
export function comprobarCarril(rama, archivos, carriles) {
  const id = carrilDeRama(rama, carriles);
  if (id === null) return [];
  if (id === undefined) return [`La rama «${rama}» no pertenece a ningún carril de coordinacion/carriles.json.`];
  const c = carriles.carriles[id], errores = [], lim = carriles.limites_archivo;
  for (const a of archivos) {
    const r = a.ruta;
    const permitida = c.rutas.includes('*') || c.rutas.some(p => r.startsWith(p));
    const excepcion = (c.excepciones ?? []).some(p => r.startsWith(p));
    const vetada = (!excepcion && (c.prohibidas ?? []).some(p => r.startsWith(p))) || (id !== 'claude' && carriles.siempre_prohibido_en_carriles.some(p => r.startsWith(p)));
    if (!permitida || vetada) errores.push(`${r}: fuera de las rutas del carril ${id}`);
    const fixture = /^fabrica\/[^/]+\/fixtures\//.test(r);
    if (a.bytes > (fixture ? 1_000_000 : lim.max_bytes)) errores.push(`${r}: ${a.bytes} bytes supera el límite`);
    if (!fixture && r.startsWith('fabrica/') && lim.extensiones_binarias_prohibidas.some(e => r.toLowerCase().endsWith(e)))
      errores.push(`${r}: los artefactos binarios no van en git (regístralos por sha256)`);
    if (a.texto) for (const [re, que] of SECRETOS) if (re.test(a.texto)) errores.push(`${r}: parece contener un secreto (${que})`);
  }
  return errores;
}

export function validarTodo(raiz) {
  const es = esquemas(raiz);
  const tax = leer(join(raiz, 'coordinacion/taxonomia/objetos.json'));
  const presupuesto = leer(join(raiz, 'coordinacion/presupuesto.json'));
  const carriles = leer(join(raiz, 'coordinacion/carriles.json'));
  const contratos = validarContratos(raiz);
  const errores = [
    ...validarEsquema(tax, es.taxonomia).map(m => `taxonomía: ${m}`),
    ...validarTaxonomia(tax),
    ...validarPresupuesto(presupuesto),
    ...validarRegistro(raiz),
    ...validarEvaluacion(raiz),
    ...contratos.errores
  ];
  for (const [id, c] of Object.entries(carriles.carriles)) if (!c.ramas?.length || !c.rutas?.length) errores.push(`carriles: «${id}» sin ramas o rutas`);
  const rutaHitos = join(raiz, 'coordinacion/hitos.json');
  if (existsSync(rutaHitos)) {
    const git = gitDe(raiz);
    const h = validarHitos(leer(rutaHitos), presupuesto, carriles,
      {git, existe: r => existsSync(join(raiz, r)), contratos: contratos.vigentes});
    errores.push(...h.errores);
    validarTodo.avisos = [...h.avisos, ...(git ? [] : ['sin historia completa de git: no se comprobaron los commits de los hitos'])];
  } else errores.push('coordinacion/hitos.json no existe');
  return errores;
}

/** git sin lanzar excepciones: devuelve la salida o null (fallo, objeto ausente o git no disponible). */
export function gitDe(raiz) {
  try {
    execFileSync('git', ['rev-parse', 'HEAD'], {cwd: raiz, stdio: 'pipe'});
    // En un clon superficial faltan commits antiguos: no se puede afirmar nada sobre la historia.
    if (execFileSync('git', ['rev-parse', '--is-shallow-repository'], {cwd: raiz, encoding: 'utf8', stdio: 'pipe'}).trim() === 'true') return null;
  } catch { return null; }
  return args => { try { return execFileSync('git', args, {cwd: raiz, encoding: 'utf8', stdio: 'pipe'}).trim(); } catch { return null; } };
}

function cambiados(raiz, base) {
  const git = (...a) => execFileSync('git', a, {cwd: raiz, encoding: 'utf8'}).trim();
  const desde = git('merge-base', base, 'HEAD');
  return git('diff', '--name-only', '--diff-filter=ACMR', desde, 'HEAD').split('\n').filter(Boolean).map(ruta => {
    const abs = join(raiz, ruta);
    if (!existsSync(abs)) return {ruta, bytes: 0};
    const bytes = statSync(abs).size, buf = bytes < 2_000_000 ? readFileSync(abs) : null;
    const texto = buf && !buf.subarray(0, 8000).includes(0) ? buf.toString('utf8') : undefined;
    return {ruta: ruta.split(sep).join('/'), bytes, texto};
  });
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const raiz = join(fileURLToPath(new URL('.', import.meta.url)), '../..');
  const arg = n => { const i = process.argv.indexOf(n); return i > 0 ? process.argv[i + 1] : undefined; };
  const errores = validarTodo(raiz);
  const rama = arg('--carril');
  if (rama) errores.push(...comprobarCarril(rama, cambiados(raiz, arg('--base') ?? 'origin/axiom3/integracion'), leer(join(raiz, 'coordinacion/carriles.json'))));
  for (const a of validarTodo.avisos ?? []) console.warn(`  aviso: ${a}`);
  if (errores.length) {
    console.error(`✗ ${errores.length} problema(s):\n` + errores.map(e => '  - ' + e).join('\n'));
    process.exit(1);
  }
  console.log(`✓ Coordinación de AXIOM 3.0 válida${rama ? ` (carril de ${rama})` : ''}. ${relative(process.cwd(), raiz) || '.'}`);
}
