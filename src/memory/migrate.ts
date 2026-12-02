// Migración desde AXIOM 0.3 (base «axiom-memory» v2 y copias de seguridad schema 2) y restauración de copias 1.0.
// Los vectores antiguos (MobileNet) se conservan, pero el motor nuevo usa los recortes guardados para regenerarlos.
import type {Concept, Example, Fact, RelationKind} from '../core/types.ts';
import {encode} from '../learning/vec.ts';
import {getMeta, setMeta, put, syncedStores, collectionOf, type SyncedStore} from './db.ts';
import {validateRemote} from '../cloud/validate.ts';
import {load, snapshot} from './knowledge.ts';

const legacyModel = 'mobilenet-v3-small-f32-1';
const legacyRelations: Record<string, RelationKind> = {
  'es un tipo de': 'es_un', 'se usa para': 'se_usa_para', 'se parece a': 'se_confunde_con', 'tiene la propiedad': 'relacionado_con'
};

interface LegacyExample {id: string; label: string; session: string; split?: string; negative?: boolean; vector: number[]; kind?: 'category' | 'instance'; image?: string; createdAt?: number}
interface LegacyFact {subject: string; relation: string; object: string}

const safeId = (prefix: string, raw: string) => prefix + ':' + (raw.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 100) || crypto.randomUUID());
/** Identificador estable a partir de un texto: importar dos veces la misma copia no duplica nada. */
function stableHash(text: string) {
  let a = 2166136261, b = 5381;
  for (let i = 0; i < text.length; i++) { const c = text.charCodeAt(i); a = Math.imul(a ^ c, 16777619); b = Math.imul(b, 33) ^ c; }
  return (a >>> 0).toString(36) + (b >>> 0).toString(36);
}
const jpegData = (v: unknown) => typeof v === 'string' && v.length <= 60000 && /^data:image\/jpeg;base64,[A-Za-z0-9+/]+=*$/.test(v);

/** Convierte datos 0.3 a registros 1.0. Puro: se prueba sin navegador. */
export function convertLegacy(examples: LegacyExample[], facts: LegacyFact[] = [], at = Date.now()) {
  const concepts = new Map<string, Concept>();
  const conceptFor = (label: string, kind: 'category' | 'instance' = 'category') => {
    const name = label.normalize('NFC').replace(/\s+/g, ' ').trim().slice(0, 60);
    const key = name.toLocaleLowerCase('es');
    let concept = concepts.get(key);
    if (!concept) {
      concept = {id: 'c:legacy-' + stableHash(key), name, kind, createdAt: at, updatedAt: at};
      concepts.set(key, concept);
    }
    if (kind === 'instance') concept.kind = 'instance';
    return concept;
  };
  const out: Example[] = [];
  const seen = new Set<string>();
  for (const e of examples) {
    if (!e || typeof e.label !== 'string' || !e.label.trim() || !Array.isArray(e.vector) || !e.vector.every(Number.isFinite)) continue;
    const id = safeId('e', 'legacy-' + String(e.id));
    if (seen.has(id)) continue;
    seen.add(id);
    const concept = conceptFor(e.label, e.kind === 'instance' ? 'instance' : 'category');
    out.push({id, conceptId: concept.id, group: String(e.session || 'legacy').slice(0, 120), source: 'migration',
      createdAt: Number.isSafeInteger(e.createdAt) ? e.createdAt! : at, vectors: {[legacyModel]: encode(e.vector)},
      ...(e.negative ? {negative: true} : {}), ...(jpegData(e.image) ? {thumb: e.image} : {})});
  }
  const outFacts: Fact[] = [];
  for (const f of facts) {
    if (!f || typeof f.subject !== 'string' || typeof f.object !== 'string' || !f.subject.trim() || !f.object.trim()) continue;
    const relation = legacyRelations[f.relation];
    if (!relation) continue;
    const object = (f.relation === 'tiene la propiedad' ? 'propiedad: ' : '') + f.object.trim();
    outFacts.push({id: 'f:legacy-' + stableHash(f.subject.trim().toLocaleLowerCase('es') + '|' + relation + '|' + object), subject: conceptFor(f.subject).id, relation,
      object: object.slice(0, 120), status: 'confirmed', source: 'migration', createdAt: at, updatedAt: at});
  }
  return {concepts: [...concepts.values()], examples: out, facts: outFacts};
}

async function readLegacyDatabase(): Promise<{examples: LegacyExample[]; facts: LegacyFact[]} | null> {
  // Abrir una base inexistente la crearía vacía: solo se abre si el navegador confirma que existe.
  const list = await indexedDB.databases?.().catch(() => undefined);
  if (!list?.some(d => d.name === 'axiom-memory')) return null;
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const request = indexedDB.open('axiom-memory');
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
  try {
    if (!db.objectStoreNames.contains('knowledge')) return null;
    const stores = db.objectStoreNames.contains('metadata') ? ['knowledge', 'metadata'] : ['knowledge'];
    const tx = db.transaction(stores, 'readonly');
    const get = <T>(store: string, key: string) => new Promise<T | undefined>((resolve, reject) => {
      const r = tx.objectStore(store).get(key); r.onsuccess = () => resolve(r.result as T); r.onerror = () => reject(r.error);
    });
    const examples = (await get<LegacyExample[]>('knowledge', legacyModel)) ?? [];
    const facts = stores.includes('metadata') ? (await get<LegacyFact[]>('metadata', 'facts')) ?? [] : [];
    return {examples, facts};
  } finally {
    db.close();
  }
}

async function writeConverted(data: ReturnType<typeof convertLegacy>) {
  await put('concepts', data.concepts);
  await put('examples', data.examples);
  await put('facts', data.facts);
  await load();
}

/** Migración automática en el primer arranque de 1.0. La base 0.3 no se borra (copia de seguridad implícita). */
export async function migrateFromV03(): Promise<{examples: number; concepts: number; withThumb: number} | null> {
  if (await getMeta('migrated-v03')) return null;
  const legacy = await readLegacyDatabase().catch(() => null);
  if (!legacy || !legacy.examples.length) { await setMeta('migrated-v03', {at: Date.now(), examples: 0}); return null; }
  const data = convertLegacy(legacy.examples, legacy.facts);
  await writeConverted(data);
  await setMeta('migrated-v03', {at: Date.now(), examples: data.examples.length});
  return {examples: data.examples.length, concepts: data.concepts.length, withThumb: data.examples.filter(e => e.thumb).length};
}

/** Importa una copia de seguridad: formato 1.0 (axiom-memory) o 0.3 (schema 2). Crea antes un punto de restauración. */
export async function importBackup(json: unknown) {
  if (!json || typeof json !== 'object') throw new Error('El archivo no es una copia de AXIOM.');
  const data = json as Record<string, unknown>;
  await snapshot('Antes de importar una copia');
  if (data['format'] === 'axiom-memory' && data['schema'] === 1) {
    let accepted = 0, rejected = 0;
    for (const store of syncedStores) {
      const records = Array.isArray(data[store]) ? data[store] as {id: string}[] : [];
      const valid = records.filter(r => validateRemote(collectionOf[store as SyncedStore], r?.id, r));
      rejected += records.length - valid.length;
      accepted += valid.length;
      await put(store, valid as never[]);
    }
    await load();
    return {accepted, rejected};
  }
  if (data['schema'] === 2 && Array.isArray(data['examples'])) {
    const converted = convertLegacy(data['examples'] as LegacyExample[], (data['facts'] as LegacyFact[]) ?? []);
    await writeConverted(converted);
    return {accepted: converted.examples.length + converted.facts.length, rejected: (data['examples'] as unknown[]).length - converted.examples.length};
  }
  throw new Error('Formato de copia no reconocido.');
}
