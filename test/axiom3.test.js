// Coordinación de AXIOM 3.0: contratos, taxonomía, registro y carriles (scripts/axiom3/validar.mjs).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {validarTodo, validarEsquema, validarTaxonomia, comprobarCarril, carrilDeRama, COCO80, validarHitos} from '../scripts/axiom3/validar.mjs';
import {clasificar, entregasSinIntegrar} from '../scripts/axiom3/tablero.mjs';

const raiz = fileURLToPath(new URL('..', import.meta.url));
const leer = p => JSON.parse(readFileSync(new URL('../' + p, import.meta.url), 'utf8'));
const carriles = leer('coordinacion/carriles.json');
const tax = leer('coordinacion/taxonomia/objetos.json');

test('el repositorio cumple todos los contratos de coordinación', () => {
  assert.deepEqual(validarTodo(raiz), []);
});

test('la lista COCO del validador coincide con las etiquetas del detector de la app', () => {
  const fuente = readFileSync(new URL('../src/perception/labels.ts', import.meta.url), 'utf8');
  const claves = [...fuente.matchAll(/(?:'([a-z ]+)'|\b([a-z]+)): '/g)].map(m => m[1] ?? m[2]);
  assert.equal(COCO80.length, 80);
  assert.deepEqual([...claves].sort(), COCO80.filter(c => c !== 'person').sort());
});

test('la taxonomía no admite personas ni clases COCO sin destino', () => {
  const mala = structuredClone(tax);
  mala.clases.push({id: 'humano', grupo: 'hogar', es: 'persona', en: 'person', prompts_en: ['person'], fuentes: {coco: 'person'}});
  const errores = validarTaxonomia(mala).join('\n');
  assert.match(errores, /término prohibido «person»/);
  assert.match(errores, /«person» debe tener exactamente un destino \(tiene 2\)/);
  const incompleta = structuredClone(tax);
  incompleta.clases = incompleta.clases.filter(c => c.id !== 'taza');
  assert.match(validarTaxonomia(incompleta).join('\n'), /«cup» debe tener exactamente un destino \(tiene 0\)/);
});

test('el validador de esquemas detecta tipos, patrones y propiedades sobrantes', () => {
  const esquema = leer('coordinacion/contratos/modelo.schema.json');
  const errores = validarEsquema({id: 'X mal', version: '1', carril: 'otro', extra: 1}, esquema);
  assert.ok(errores.some(e => e.includes('no cumple')));
  assert.ok(errores.some(e => e.includes('no está en')));
  assert.ok(errores.some(e => e.includes('propiedad no permitida «extra»')));
  assert.ok(errores.some(e => e.includes('falta «licencias»')));
});

test('cada rama pertenece a su carril', () => {
  assert.equal(carrilDeRama('axiom3/codex', carriles), 'codex');
  assert.equal(carrilDeRama('axiom3/codex-destilacion', carriles), 'codex');
  assert.equal(carrilDeRama('axiom3/antigravity', carriles), 'antigravity');
  assert.equal(carrilDeRama('claude/kind-cannon-elaurr', carriles), 'claude');
  assert.equal(carrilDeRama('axiom3/integracion', carriles), null);
  assert.equal(carrilDeRama('main', carriles), null);
  assert.equal(carrilDeRama('axiom3/otro', carriles), undefined);
});

test('un carril no puede tocar la app, la producción ni las rutas de otro', () => {
  const archivo = (ruta, bytes = 100, texto = 'ok') => ({ruta, bytes, texto});
  assert.deepEqual(comprobarCarril('axiom3/codex', [archivo('fabrica/entrenamiento/receta.py'), archivo('coordinacion/registro/modelos/codex-x.json'), archivo('coordinacion/estado/codex.md')], carriles), []);
  const errores = comprobarCarril('axiom3/codex', [archivo('src/main.tsx'), archivo('supabase/functions/axiom/index.ts'), archivo('fabrica/datos/x.py'),
    archivo('coordinacion/registro/resultados/codex-r.json'), archivo('.github/workflows/axiom.yml')], carriles);
  assert.equal(errores.length, 5);
  assert.equal(comprobarCarril('axiom3/antigravity', [archivo('fabrica/evaluacion/x.py')], carriles).length, 1);
  assert.equal(comprobarCarril('axiom3/claude', [archivo('fabrica/datos/x.py')], carriles).length, 1);
  assert.deepEqual(comprobarCarril('axiom3/claude', [archivo('src/main.tsx'), archivo('fabrica/evaluacion/x.py')], carriles), []);
});

test('sin binarios grandes ni secretos en las ramas de carril', () => {
  const e1 = comprobarCarril('axiom3/codex', [{ruta: 'fabrica/entrenamiento/modelo.onnx', bytes: 10}], carriles);
  assert.match(e1.join(), /artefactos binarios/);
  const e2 = comprobarCarril('axiom3/antigravity', [{ruta: 'fabrica/datos/x.jsonl', bytes: 30_000_000}], carriles);
  assert.match(e2.join(), /supera el límite/);
  const e3 = comprobarCarril('axiom3/antigravity', [{ruta: 'fabrica/datos/config.py', bytes: 10, texto: 'token = "hf_' + 'a'.repeat(34) + '"'}], carriles);
  assert.match(e3.join(), /secreto/);
  assert.deepEqual(comprobarCarril('axiom3/antigravity', [{ruta: 'fabrica/datos/fixtures/mini.npy', bytes: 5000}], carriles), []);
});

test('ninguna fase posterior a F0 se autoriza sin la autorización del propietario', async () => {
  const {validarPresupuesto} = await import('../scripts/axiom3/validar.mjs');
  const base = JSON.parse(readFileSync(new URL('../coordinacion/presupuesto.json', import.meta.url), 'utf8'));
  assert.deepEqual(validarPresupuesto(base), []);
  const sinFirma = structuredClone(base);
  sinFirma.fases.F3.autorizada = true; sinFirma.fase_actual = 'F3';
  assert.match(validarPresupuesto(sinFirma).join('\n'), /F3 está autorizada sin autorizacion_propietario/);
  sinFirma.fases.F3.autorizacion_propietario = {fecha: '2026-12-04', referencia: 'Autorizo F3 con los límites del plan'};
  assert.deepEqual(validarPresupuesto(sinFirma), []);
});

// Registro de hitos (coordinacion/hitos.json): publicada, auditada e integrada se distinguen y se comprueban.
const presupuesto = leer('coordinacion/presupuesto.json');
const hitosDoc = leer('coordinacion/hitos.json');
const H = (id, extra = {}) => ({id, carril: 'antigravity', fase: 'F0', tipo: 'entrega', titulo: id, estado: 'pendiente',
  depende_de: [], criterios: ['x'], defectos_bloqueantes: [], commits: {}, ...extra});
const SHA = 'a'.repeat(40), SHA2 = 'b'.repeat(40);
const errHitos = (hitos, p = presupuesto, opc = {}) => validarHitos({hitos}, p, carriles, opc).errores.join('\n');

test('el registro de hitos real es coherente con el presupuesto', () => {
  assert.deepEqual(validarHitos(hitosDoc, presupuesto, carriles).errores, []);
  assert.deepEqual(presupuesto.fases.F1.autorizacion_condicionada.hitos_requeridos, ['A3.2', 'F0-cierre']);
});

test('cada estado exige su evidencia: commit publicado, auditoría, defectos y commit integrado', () => {
  assert.match(errHitos([H('a', {estado: 'publicada'})]), /exige commits.publicado/);
  assert.match(errHitos([H('a', {estado: 'auditada', commits: {publicado: [SHA]}})]), /exige la referencia de su auditoría/);
  assert.match(errHitos([H('a', {estado: 'auditada', auditoria: 'no.md', commits: {publicado: [SHA]}})], presupuesto, {existe: () => false}), /no existe la auditoría/);
  assert.match(errHitos([H('a', {estado: 'cambios_solicitados', auditoria: 'x', commits: {publicado: [SHA]}})]), /sin defectos_bloqueantes/);
  assert.match(errHitos([H('a', {estado: 'integrada', auditoria: 'x', defectos_bloqueantes: ['d'], commits: {publicado: [SHA], integrado: [SHA2]}})]), /defectos bloqueantes abiertos/);
  assert.match(errHitos([H('a', {estado: 'integrada', auditoria: 'x', commits: {publicado: [SHA]}})]), /integrada sin commits.integrado/);
  assert.match(errHitos([H('a', {estado: 'publicada', commits: {publicado: ['abc1234']}})]), /no es un SHA-1 completo/);
  assert.match(errHitos([H('a', {estado: 'en_curso', criterios: []})]), /necesita criterios de aceptación/);
  assert.match(errHitos([H('a', {estado: 'inventado'})]), /estado desconocido/);
});

test('un commit integrado debe estar en la historia de HEAD', () => {
  const git = args => args[0] === 'cat-file' ? '' : null;   // existe, pero no es antecesor
  const h = H('a', {estado: 'integrada', auditoria: 'x', commits: {publicado: [SHA], integrado: [SHA2]}});
  assert.match(errHitos([h], presupuesto, {git}), /no está en la historia de HEAD/);
  assert.doesNotMatch(errHitos([h], presupuesto, {git: () => ''}), /historia de HEAD|no existe/);
});

test('dependencias: inexistentes, de fase posterior, sin integrar o en ciclo', () => {
  assert.match(errHitos([H('a', {depende_de: ['fantasma']})]), /que no existe/);
  assert.match(errHitos([H('a', {depende_de: ['b']}), H('b', {fase: 'F1'})]), /de una fase posterior/);
  const integ = {estado: 'integrada', auditoria: 'x', commits: {publicado: [SHA], integrado: [SHA2]}};
  assert.match(errHitos([H('a', {...integ, depende_de: ['b']}), H('b')]), /su dependencia b está «pendiente»/);
  assert.match(errHitos([H('a', {depende_de: ['b']}), H('b', {depende_de: ['a']})]), /ciclo de dependencias/);
});

test('el trabajo de una fase sin autorizar solo puede estar pendiente', () => {
  assert.match(errHitos([H('a', {fase: 'F3', estado: 'en_curso'})]), /la fase F3 no está autorizada/);
});

test('la autorización condicionada de F1 no se puede activar antes de integrar A3.2 y cerrar F0', () => {
  const activada = structuredClone(presupuesto);
  activada.fases.F1.autorizada = true;
  activada.fases.F1.autorizacion_propietario = {fecha: '2026-12-04', referencia: 'r'};
  activada.fase_actual = 'F1';
  const abiertos = structuredClone(hitosDoc);   // estado anterior al cierre de F0, independiente del registro real
  for (const h of abiertos.hitos) if (['A3.2', 'F0-cierre'].includes(h.id)) {
    Object.assign(h, {estado: 'pendiente', commits: {}, defectos_bloqueantes: []}); delete h.auditoria;
  }
  const e = validarHitos(abiertos, activada, carriles).errores.join('\n');
  assert.match(e, /F1 está autorizada pero F0-cierre está «pendiente»/);
  assert.match(e, /su condición A3.2 está «pendiente»/);
  assert.match(e, /fase_actual F1 sin F0-cierre integrado/);
  // Con las condiciones cumplidas, la activación es coherente.
  const cumplidas = structuredClone(hitosDoc);
  for (const h of cumplidas.hitos) if (h.fase === 'F0' && h.estado !== 'integrada') {
    Object.assign(h, {estado: 'integrada', auditoria: 'coordinacion/estado/claude.md', defectos_bloqueantes: [], commits: {publicado: [SHA], integrado: [SHA2]}});
  }
  assert.deepEqual(validarHitos(cumplidas, activada, carriles).errores, []);
});

test('un contrato obsoleto en un hito se detecta', () => {
  const e = validarHitos({hitos: [H('a', {contratos: ['axiom3/modelo-v0']})]}, presupuesto, carriles, {contratos: new Set(['axiom3/modelo-v1'])}).errores;
  assert.match(e.join('\n'), /no es la versión vigente/);
});

test('el tablero clasifica lo listo, lo bloqueado y lo que espera auditoría', () => {
  const c = clasificar([H('a'), H('b', {depende_de: ['a']}), H('c', {estado: 'publicada'}), H('d', {fase: 'F3'})], presupuesto);
  const s = Object.fromEntries(c.map(h => [h.id, h.situacion]));
  assert.equal(s.a, 'listo para empezar');
  assert.equal(s.b, 'bloqueado por a');
  assert.equal(s.c, 'espera auditoría del integrador');
  assert.equal(s.d, 'fase F3 sin autorizar');
});

test('el tablero ignora las entregas ya recogidas por cherry-pick -x', () => {
  const git = args => args[0] === 'log' && args.includes('--cherry-pick')
    ? `${SHA}\tEntrega A9: algo\n${SHA2}\tEntrega A8: otra\n${'c'.repeat(40)}\tMerge sin entrega`
    : `Integra\n\n(cherry picked from commit ${SHA2})`;
  assert.deepEqual(entregasSinIntegrar(git, 'rama').map(e => e.id), ['A9']);
  assert.equal(entregasSinIntegrar(() => null, 'rama'), null);
});

test('carril claude: excepción acotada a fabrica/entrenamiento/t6/', async () => {
  const {comprobarCarril} = await import('../scripts/axiom3/validar.mjs');
  const carriles = JSON.parse((await import('node:fs')).readFileSync(new URL('../coordinacion/carriles.json', import.meta.url), 'utf8'));
  assert.deepEqual(comprobarCarril('claude/x', [{ruta: 'fabrica/entrenamiento/t6/profesor.py', bytes: 10}], carriles), []);
  assert.equal(comprobarCarril('claude/x', [{ruta: 'fabrica/entrenamiento/t5/humo.py', bytes: 10}], carriles).length, 1);
  assert.equal(comprobarCarril('claude/x', [{ruta: 'public/models/x.onnx.part0', bytes: 23_000_000}], carriles).length, 1);
});
