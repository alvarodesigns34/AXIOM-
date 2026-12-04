#!/usr/bin/env node
// Tablero de coordinación de AXIOM 3.0: qué puede hacer cada carril ahora, qué espera y qué falta integrar.
// Lee coordinacion/hitos.json, coordinacion/presupuesto.json y git. No escribe nada.
//   node scripts/axiom3/tablero.mjs [--carril antigravity|codex|claude] [--sin-git]
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {gitDe} from './validar.mjs';

const leer = p => JSON.parse(readFileSync(p, 'utf8'));
const ABIERTOS = ['pendiente', 'en_curso', 'publicada', 'cambios_solicitados', 'auditada'];

/** Estado de cada hito: listo (dependencias integradas) o bloqueado (con lo que falta). */
export function clasificar(hitos, presupuesto) {
  const porId = new Map(hitos.map(h => [h.id, h]));
  return hitos.filter(h => ABIERTOS.includes(h.estado)).map(h => {
    const faltan = (h.depende_de ?? []).filter(d => porId.get(d)?.estado !== 'integrada');
    const faseAutorizada = !!presupuesto.fases?.[h.fase]?.autorizada;
    let situacion;
    if (h.estado === 'publicada') situacion = 'espera auditoría del integrador';
    else if (h.estado === 'auditada') situacion = 'espera integración';
    else if (h.estado === 'cambios_solicitados') situacion = 'corregir defectos bloqueantes';
    else if (!faseAutorizada) situacion = `fase ${h.fase} sin autorizar`;
    else if (faltan.length) situacion = `bloqueado por ${faltan.join(', ')}`;
    else situacion = 'listo para empezar';
    return {...h, faltan, situacion};
  });
}

/** Commits «Entrega <id>: …» de una rama de carril que no tienen equivalente en la integración. */
export function entregasSinIntegrar(git, rama, integracion = 'origin/axiom3/integracion') {
  const salida = git(['log', '--cherry-pick', '--right-only', '--no-merges', '--format=%H%x09%s', `${integracion}...${rama}`]);
  if (salida === null) return null;
  // cherry-pick -x con el parche ajustado no es equivalente por contenido: se reconoce por su línea de origen.
  const cuerpos = git(['log', '--format=%B', integracion]) ?? '';
  const recogidos = new Set([...cuerpos.matchAll(/cherry picked from commit ([0-9a-f]{40})/g)].map(m => m[1]));
  return salida.split('\n').filter(Boolean).map(l => {
    const [sha, asunto] = l.split('\t');
    const m = /^Entrega ([^\s:]+):/.exec(asunto);
    return m && !recogidos.has(sha) ? {sha, id: m[1], asunto} : null;
  }).filter(Boolean);
}

export function tablero(raiz, {carril = null, git = gitDe(raiz)} = {}) {
  const presupuesto = leer(join(raiz, 'coordinacion/presupuesto.json'));
  const doc = leer(join(raiz, 'coordinacion/hitos.json'));
  const carriles = leer(join(raiz, 'coordinacion/carriles.json')).carriles;
  const L = [];
  const fase = presupuesto.fase_actual;
  L.push(`# Tablero AXIOM 3.0 · fase actual ${fase}`, '');
  L.push('## Autorizaciones');
  for (const [id, f] of Object.entries(presupuesto.fases)) {
    const c = f.autorizacion_condicionada;
    const estado = f.autorizada ? 'autorizada' : c ? `condicionada (${c.estado}; requiere ${c.hitos_requeridos.join(' y ')} integrados)` : 'sin autorizar';
    const limites = f.max_cpu_horas_por_trabajo != null ? ` · ${f.max_cpu_horas_por_trabajo} h CPU y ${f.max_datos_gb} GB por trabajo, GPU ${f.gpu ? 'sí' : 'no'}` : '';
    L.push(`- ${id} ${f.nombre ?? ''}: ${estado}${limites}`);
  }
  L.push(`- Gasto autorizado: ${presupuesto.economico.usd_autorizados_axiom3} USD`, '');
  const abiertos = clasificar(doc.hitos, presupuesto);
  for (const id of Object.keys(carriles)) {
    if (carril && id !== carril) continue;
    L.push(`## ${id}`);
    const suyos = abiertos.filter(h => h.carril === id);
    if (!suyos.length) L.push('- Sin hitos abiertos.');
    for (const h of suyos) {
      L.push(`- **${h.id}** (${h.fase}, ${h.estado}): ${h.titulo} → ${h.situacion}`);
      for (const d of h.defectos_bloqueantes ?? []) L.push(`  - defecto: ${d}`);
      for (const c of h.criterios ?? []) L.push(`  - criterio: ${c}`);
      if (h.bloquea?.length) L.push(`  - bloquea: ${h.bloquea.join(', ')}`);
    }
    if (git) {
      const ent = entregasSinIntegrar(git, `origin/axiom3/${id}`);
      if (ent === null) L.push('- (no se pudo leer la rama del carril; haz git fetch)');
      else for (const e of ent) {
        const h = doc.hitos.find(x => x.id === e.id || (x.entregas ?? []).includes(e.id));
        const nota = !h ? 'id sin hito registrado' : h.estado === 'integrada' ? 'el hito ya figura integrado' : `hito ${h.estado}`;
        L.push(`- entrega sin integrar ${e.sha.slice(0, 7)} «${e.asunto}» (${nota})`);
      }
    }
    L.push('');
  }
  L.push('## Condiciones de parada');
  for (const c of doc.parada.condiciones) L.push(`- ${c}`);
  return L.join('\n');
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2);
  const i = args.indexOf('--carril');
  const raiz = fileURLToPath(new URL('../..', import.meta.url));
  console.log(tablero(raiz, {carril: i >= 0 ? args[i + 1] : null, git: args.includes('--sin-git') ? null : gitDe(raiz)}));
}
