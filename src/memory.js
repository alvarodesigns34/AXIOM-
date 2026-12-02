import {validateExamples, model} from './learning.js';

const database = new Promise((resolve, reject) => {
  const request = indexedDB.open('axiom-memory', 2);
  request.onupgradeneeded = () => {
    if (!request.result.objectStoreNames.contains('knowledge')) request.result.createObjectStore('knowledge');
    request.result.createObjectStore('metadata');
  };
  request.onsuccess = () => {
    request.result.onversionchange = () => request.result.close();
    resolve(request.result);
  };
  request.onerror = () => reject(request.error);
  request.onblocked = () => reject(Error('Cierra otras pestañas de AXIOM para actualizar la memoria.'));
});

async function transact(names,mode,apply) {
  const db = await database;
  return new Promise((resolve,reject) => {
    const tx = db.transaction(names,mode);
    let output;
    let failure;
    function protect(fn) {
      return () => {
        try { output = fn(); }
        catch (error) { failure = error; tx.abort(); }
      };
    }
    tx.oncomplete = () => resolve(output);
    tx.onabort = () => reject(failure ?? tx.error ?? Error('No se pudo completar la escritura.'));
    apply(tx,protect);
  });
}

export function read() {
  return transact(['knowledge'],'readonly',(tx,protect) => {
    const request = tx.objectStore('knowledge').get(model);
    request.onsuccess = protect(() => request.result ?? []);
  });
}

export function metadata(key,transform) {
  return transact(['metadata'],transform ? 'readwrite' : 'readonly',(tx,protect) => {
    const store = tx.objectStore('metadata');
    const request = store.get(key);
    request.onsuccess = protect(() => {
      if (!transform) return request.result;
      const next = transform(request.result);
      store.put(next,key);
      return next;
    });
  });
}

function syncTransaction(apply) {
  return transact(['knowledge','metadata'],'readwrite',(tx,protect) => {
    const records = tx.objectStore('knowledge');
    const meta = tx.objectStore('metadata');
    const current = records.get(model);
    const sync = meta.get('sync');
    sync.onsuccess = protect(() => {
      const currentItems = current.result ?? [];
      const next = apply(currentItems,sync.result);
      validateExamples(next.items);
      if (next.items !== currentItems) records.put(next.items,model);
      if (next.state) meta.put(next.state,'sync');
      for (const [key,value] of Object.entries(next.extra??{})) meta.put(value,key);
      return next;
    });
  });
}

function enqueue(state,id,data) {
  const previous = state.queue.find(entry => entry.id === id);
  state.queue = state.queue.filter(entry => entry.id !== id);
  const base = previous?.base ?? (state.revisions['record:'+id] ?? 0);
  state.queue.push({id,data,base,operation:crypto.randomUUID()});
}

function sameRecord(a,b) {
  if (!a || !b) return a===b;
  return Object.keys(a).length===Object.keys(b).length &&
    Object.keys(a).every(key=>JSON.stringify(a[key])===JSON.stringify(b[key]));
}

function syncShape(item) {
  if (!item) return null;
  const {image,...record} = item;
  return record;
}

async function changeExamples(transform,extra) {
  const {items} = await syncTransaction((current,state) => {
    const next = transform(current);
    if (state) {
      const previous = new Map(current.map(item => [item.id,item]));
      for (const item of next) {
        if (!sameRecord(syncShape(item),syncShape(previous.get(item.id)))) {
          enqueue(state,item.id,syncShape(item));
        }
        previous.delete(item.id);
      }
      for (const id of previous.keys()) enqueue(state,id,null);
    }
    return {items:next,state,extra};
  });
  return items;
}

export function update(transform) {
  return changeExamples(transform);
}

export function restoreSnapshot(examples,extra={}) {
  return changeExamples(()=>examples,extra);
}

export function exportSnapshot() {
  return transact(['knowledge','metadata'],'readonly',(tx,protect)=>{
    const list=tx.objectStore('knowledge').get(model);
    const meta=tx.objectStore('metadata');
    const facts=meta.get('facts');
    const evaluations=meta.get('evaluations');
    evaluations.onsuccess=protect(()=>({
      examples:list.result??[],facts:facts.result??[],evaluations:evaluations.result??[]
    }));
  });
}

export function enableSync(owner) {
  return syncTransaction((items,state) => {
    if (state && state.owner !== owner) throw Error('Esta memoria está vinculada a otra cuenta.');
    if (state) return {items,state};
    state = {owner,cursor:0,revisions:{},queue:[],conflicts:[]};
    for (const item of items) enqueue(state,item.id,syncShape(item));
    return {items,state};
  });
}

export function applySync(owner,records,sent=[]) {
  return syncTransaction((items,state) => {
    if (state?.owner !== owner) throw Error('Cuenta de sincronización distinta.');
    const sentIds = new Set(sent.map(item => item.operation));
    state.queue = state.queue.filter(item => !sentIds.has(item.operation));
    const updated = new Map(items.map(item => [item.id,item]));
    for (const record of records) {
      if (!Number.isSafeInteger(record.revision) || record.revision <= state.cursor) continue;
      state.cursor = record.revision;
      const id = record.id;
      if (record.data !== null) {
        if (record.data.id !== id || record.data.image) throw Error('Datos remotos incompatibles.');
        validateExamples([record.data]);
      }
      state.revisions['record:'+id] = record.revision;
      const queued = state.queue.find(item => item.id === id);
      const accepted = sent.find(item => item.id === id);
      if (queued && accepted && sameRecord(accepted.data,record.data)) {
        queued.base = record.revision;
        continue;
      }
      if (queued && queued.base !== record.revision) {
        state.conflicts = [...state.conflicts.slice(-49),{id,local:queued.data,remote:record.data,at:Date.now()}];
        state.queue = state.queue.filter(item => item.operation !== queued.operation);
      }
      if (record.data) {
        const image = updated.get(id)?.image;
        updated.set(id,image ? {...record.data,image} : record.data);
      } else {
        updated.delete(id);
      }
    }
    return {items:[...updated.values()],state};
  });
}
