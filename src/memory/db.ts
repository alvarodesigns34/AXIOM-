// Persistencia local (IndexedDB). La memoria vive en el dispositivo; la nube solo la replica.
import type {Concept, Evaluation, Example, ExperienceRecord, Fact, KnowledgeVersion, PolicyEvent} from '../core/types.ts';
import type {DataSourceRecord, HypothesisRecord, LearningCycleRecord, SessionRecord, WatchRule} from '../intelligence/types.ts';

export const syncedStores = [
  'concepts', 'examples', 'facts', 'evaluations', 'versions', 'experiences', 'policies',
  'sessions', 'rules', 'hypotheses', 'sources', 'learnings',
] as const;
export type SyncedStore = typeof syncedStores[number];
export const collectionOf: Record<SyncedStore, string> = {
  concepts: 'concept', examples: 'example', facts: 'fact', evaluations: 'evaluation', versions: 'version', experiences: 'experience', policies: 'policy',
  sessions: 'session', rules: 'rule', hypotheses: 'hypothesis', sources: 'source', learnings: 'learning',
};
export const storeOfCollection = Object.fromEntries(Object.entries(collectionOf).map(([store, collection]) => [collection, store])) as Record<string, SyncedStore>;

export interface RecordMap {
  concepts: Concept;
  examples: Example;
  facts: Fact;
  evaluations: Evaluation;
  versions: KnowledgeVersion;
  experiences: ExperienceRecord;
  policies: PolicyEvent;
  sessions: SessionRecord;
  rules: WatchRule;
  hypotheses: HypothesisRecord;
  sources: DataSourceRecord;
  learnings: LearningCycleRecord;
}

export interface OutboxEntry {
  id: string; // id del registro
  collection: string;
  data: unknown | null;
  base: number;
  operation: string;
  queuedAt: number;
}

export interface JournalEntry {
  id?: number;
  at: number;
  kind: 'recognition' | 'assistant' | 'teach' | 'correction' | 'evaluation' | 'sync' | 'error';
  conceptId?: string | null;
  score?: number;
  detail?: Record<string, unknown>;
}

const name = 'axiom';
const version = 3;
let opening: Promise<IDBDatabase> | undefined;

export function open(): Promise<IDBDatabase> {
  opening ??= new Promise((resolve, reject) => {
    const request = indexedDB.open(name, version);
    request.onupgradeneeded = () => {
      // Versión 3 añade sesiones, reglas, hipótesis, fuentes y ciclos de aprendizaje. Las tiendas existentes no se tocan.
      const db = request.result;
      for (const store of syncedStores) if (!db.objectStoreNames.contains(store)) db.createObjectStore(store, {keyPath: 'id'});
      if (!db.objectStoreNames.contains('meta')) db.createObjectStore('meta');
      if (!db.objectStoreNames.contains('outbox')) db.createObjectStore('outbox', {keyPath: 'id'});
      if (!db.objectStoreNames.contains('journal')) db.createObjectStore('journal', {keyPath: 'id', autoIncrement: true}).createIndex('at', 'at');
    };
    request.onsuccess = () => {
      request.result.onversionchange = () => request.result.close();
      resolve(request.result);
    };
    request.onerror = () => reject(request.error);
    request.onblocked = () => reject(new Error('Cierra otras pestañas de AXIOM para actualizar la memoria.'));
  });
  return opening;
}

type StoreName = SyncedStore | 'meta' | 'outbox' | 'journal';

/** Transacción con resultado: se resuelve al completarse y aborta si la función lanza. */
export async function transact<T>(stores: StoreName[], mode: IDBTransactionMode,
  body: (tx: IDBTransaction) => Promise<T> | T): Promise<T> {
  const db = await open();
  return new Promise<T>((resolve, reject) => {
    const tx = db.transaction(stores, mode);
    let result: T;
    let failure: unknown;
    tx.oncomplete = () => resolve(result);
    tx.onabort = () => reject(failure ?? tx.error ?? new Error('No se pudo completar la operación.'));
    Promise.resolve().then(() => body(tx)).then(value => { result = value; }, error => {
      failure = error;
      try { tx.abort(); } catch { /* ya terminada */ }
    });
  });
}

export function req<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

export async function all<K extends SyncedStore>(store: K): Promise<RecordMap[K][]> {
  return transact([store], 'readonly', tx => req(tx.objectStore(store).getAll() as IDBRequest<RecordMap[K][]>));
}

export async function getMeta<T>(key: string): Promise<T | undefined> {
  return transact(['meta'], 'readonly', tx => req(tx.objectStore('meta').get(key) as IDBRequest<T | undefined>));
}

export async function setMeta(key: string, value: unknown): Promise<void> {
  await transact(['meta'], 'readwrite', tx => req(tx.objectStore('meta').put(value, key)));
}

export interface SyncState {
  owner: string;
  cursor: number;
  revisions: Record<string, number>;
  conflicts: {id: string; collection: string; local: unknown; remote: unknown; at: number}[];
}

/**
 * Escribe registros sincronizables y, si la sincronización está activa, los encola en la misma transacción.
 * Una entrada pendiente para el mismo registro se sustituye conservando su revisión base.
 */
export async function put<K extends SyncedStore>(store: K, records: RecordMap[K][]): Promise<void> {
  if (!records.length) return;
  await transact([store, 'outbox', 'meta'], 'readwrite', async tx => {
    const sync = await req(tx.objectStore('meta').get('sync') as IDBRequest<SyncState | undefined>);
    for (const record of records) {
      tx.objectStore(store).put(record);
      // Los registros marcados localOnly (p. ej. versiones demasiado grandes) nunca salen del dispositivo.
      if (sync && !(record as {localOnly?: boolean}).localOnly) await enqueue(tx, sync, collectionOf[store], record.id, record);
    }
  });
}

export async function enqueue(tx: IDBTransaction, sync: SyncState, collection: string, id: string, data: unknown) {
  const outbox = tx.objectStore('outbox');
  const previous = await req(outbox.get(id) as IDBRequest<OutboxEntry | undefined>);
  outbox.put({id, collection, data: data === null ? null : stripLocal(data), base: previous?.base ?? sync.revisions[id] ?? 0,
    operation: crypto.randomUUID(), queuedAt: Date.now()} satisfies OutboxEntry);
}

/** Campos que nunca salen del dispositivo (y minimización estricta para sesiones en modo agregado). */
export function stripLocal(data: unknown) {
  if (!data || typeof data !== 'object') return data;
  const {localOnly: _ignored, ...rest} = data as Record<string, unknown>;
  // Si es una sesión sincronizable: nunca sube miniaturas de eventos y en modo agregado garantiza 0 trayectorias individuales.
  if (Array.isArray(rest['events']) && Array.isArray(rest['trajectories'])) {
    const isAgg = rest['privacyMode'] === 'aggregate';
    const cleanEvents = (rest['events'] as Record<string, unknown>[]).map(ev => {
      const {thumb: _t, box: _b, ...evRest} = ev;
      return isAgg ? evRest : (ev['box'] !== undefined ? {...evRest, box: ev['box']} : evRest);
    });
    return {
      ...rest,
      events: cleanEvents,
      trajectories: isAgg ? [] : rest['trajectories'],
    };
  }
  return rest;
}

export async function journal(entry: Omit<JournalEntry, 'id' | 'at'> & {at?: number}) {
  await transact(['journal'], 'readwrite', tx => req(tx.objectStore('journal').add({at: Date.now(), ...entry}))).catch(() => {});
}

export async function readJournal(since = 0): Promise<JournalEntry[]> {
  return transact(['journal'], 'readonly', tx =>
    req(tx.objectStore('journal').index('at').getAll(IDBKeyRange.lowerBound(since)) as IDBRequest<JournalEntry[]>));
}

/** Copia completa y portable de la memoria y sesiones (para transferir entre iPhone e iPad con o sin nube). */
export async function exportAll() {
  const data: Record<string, unknown> = {format: 'axiom-memory', schema: 2, exportedAt: new Date().toISOString()};
  for (const store of syncedStores) data[store] = await all(store);
  data['journal'] = await readJournal(Date.now() - 1000 * 60 * 60 * 24 * 120);
  data['syncConflicts'] = (await getMeta<SyncState>('sync'))?.conflicts ?? [];
  return data;
}

/** Importa una copia portable (JSON exportado desde iPhone o iPad) fusionando por id sin borrar la memoria existente. */
export async function importAll(payload: unknown): Promise<{imported: number; stores: Record<string, number>}> {
  if (!payload || typeof payload !== 'object') throw new Error('Archivo de copia inválido.');
  const obj = payload as Record<string, unknown>;
  if (obj['format'] !== 'axiom-memory') throw new Error('El archivo no tiene formato axiom-memory.');
  const counts: Record<string, number> = {};
  let total = 0;
  for (const store of syncedStores) {
    const raw = obj[store];
    if (!Array.isArray(raw) || raw.length === 0) continue;
    const valid = raw.filter(item => item && typeof item === 'object' && typeof (item as {id?: unknown}).id === 'string') as RecordMap[typeof store][];
    if (!valid.length) continue;
    await put(store, valid);
    counts[store] = valid.length;
    total += valid.length;
  }
  return {imported: total, stores: counts};
}

export async function storageEstimate() {
  try {
    const estimate = await navigator.storage?.estimate?.();
    const persisted = await navigator.storage?.persisted?.();
    return {usage: estimate?.usage ?? null, quota: estimate?.quota ?? null, persisted: persisted ?? null};
  } catch {
    return {usage: null, quota: null, persisted: null};
  }
}
