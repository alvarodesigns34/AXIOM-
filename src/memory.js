import {validateExamples, model} from './learning.js';

const database = new Promise((resolve, reject) => {
  const request = indexedDB.open('axiom-memory', 1);
  request.onupgradeneeded = () => request.result.createObjectStore('knowledge');
  request.onsuccess = () => resolve(request.result);
  request.onerror = () => reject(request.error);
});
export async function read() {
  const db = await database;
  return new Promise((resolve, reject) => {
    const request = db.transaction('knowledge').objectStore('knowledge').get(model);
    request.onsuccess = () => resolve(request.result ?? []);
    request.onerror = () => reject(request.error);
  });
}
export async function update(transform) {
  const db = await database;
  return new Promise((resolve, reject) => {
    const tx = db.transaction('knowledge', 'readwrite');
    const store = tx.objectStore('knowledge');
    const request = store.get(model);
    let next;
    let failure;
    request.onsuccess = () => {
      try {
        next = transform(request.result ?? []);
        validateExamples(next);
        store.put(next, model);
      } catch (error) {
        failure = error;
        tx.abort();
      }
    };
    tx.oncomplete = () => resolve(next);
    tx.onabort = () => reject(failure ?? tx.error ?? Error('No se pudo guardar la memoria.'));
  });
}
