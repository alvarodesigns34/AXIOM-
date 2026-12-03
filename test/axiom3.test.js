// Coordinación de AXIOM 3.0: contratos, taxonomía, registro y carriles (scripts/axiom3/validar.mjs).
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {validarTodo, validarEsquema, validarTaxonomia, comprobarCarril, carrilDeRama, COCO80} from '../scripts/axiom3/validar.mjs';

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
  assert.equal(comprobarCarril('axiom3/antigravity', [archivo('fabrica/entrenamiento/x.py')], carriles).length, 1);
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
  sinFirma.fases.F1.autorizada = true; sinFirma.fase_actual = 'F1';
  assert.match(validarPresupuesto(sinFirma).join('\n'), /F1 está autorizada sin autorizacion_propietario/);
  sinFirma.fases.F1.autorizacion_propietario = {fecha: '2026-12-04', referencia: 'Autorizo F1 con los límites del plan'};
  assert.deepEqual(validarPresupuesto(sinFirma), []);
});
