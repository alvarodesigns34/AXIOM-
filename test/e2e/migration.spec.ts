// Publicar 2.0 sobre la 0.3 de GitHub Pages no puede perder conocimiento: se crea la base real de la 0.3
// («axiom-memory» v2, tienda «knowledge» por modelo y «metadata»), se abre la app y se comprueba que los conceptos
// aparecen y que la base antigua sigue intacta (copia de seguridad implícita).
import {test, expect} from '@playwright/test';
import {photo} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('migra la memoria de AXIOM 0.3 sin tocar la base original', async ({page}) => {
  await page.goto('./TERCEROS.md');
  const legacy = {
    examples: [
      {id: 'a1', label: 'Taza azul', session: 's1', kind: 'instance', vector: Array.from({length: 1024}, (_, i) => Math.sin(i)), createdAt: 1700000000000},
      {id: 'a2', label: 'Taza azul', session: 's2', kind: 'instance', vector: Array.from({length: 1024}, (_, i) => Math.cos(i)), createdAt: 1700000001000},
      {id: 'b1', label: 'Grapadora', session: 's1', vector: Array.from({length: 1024}, (_, i) => (i % 7) / 7), createdAt: 1700000002000},
    ],
    facts: [{subject: 'Grapadora', relation: 'se usa para', object: 'unir hojas'}]
  };
  await page.evaluate(async data => {
    await new Promise<void>((resolve, reject) => {
      const r = indexedDB.open('axiom-memory', 2);
      r.onupgradeneeded = () => { r.result.createObjectStore('knowledge'); r.result.createObjectStore('metadata'); };
      r.onerror = () => reject(r.error);
      r.onsuccess = () => {
        const tx = r.result.transaction(['knowledge', 'metadata'], 'readwrite');
        tx.objectStore('knowledge').put(data.examples, 'mobilenet-v3-small-f32-1');
        tx.objectStore('metadata').put(data.facts, 'facts');
        tx.oncomplete = () => { r.result.close(); resolve(); };
        tx.onerror = () => reject(tx.error);
      };
    });
  }, legacy);

  await page.goto('./');
  await expect(page.getByText(/2 conceptos en tu memoria/)).toBeVisible({timeout: 20_000});
  await photo(page, 'core50/s3-o41.png');
  await page.getByRole('button', {name: 'Memoria'}).click();
  const memory = page.getByRole('dialog', {name: 'Memoria'});
  await expect(memory.getByText('Taza azul')).toBeVisible({timeout: 20_000});
  await expect(memory.getByText('Grapadora')).toBeVisible();

  // La base 0.3 sigue ahí, con los mismos datos.
  const after = await page.evaluate(() => new Promise<{examples: number; facts: number}>((resolve, reject) => {
    const r = indexedDB.open('axiom-memory');
    r.onerror = () => reject(r.error);
    r.onsuccess = () => {
      const tx = r.result.transaction(['knowledge', 'metadata'], 'readonly');
      const k = tx.objectStore('knowledge').get('mobilenet-v3-small-f32-1');
      const f = tx.objectStore('metadata').get('facts');
      tx.oncomplete = () => { resolve({examples: (k.result ?? []).length, facts: (f.result ?? []).length}); r.result.close(); };
    };
  }));
  expect(after).toEqual({examples: 3, facts: 1});

  // Recargar no duplica nada (la migración es única e idempotente).
  await page.reload();
  await expect(page.getByText(/2 conceptos en tu memoria/)).toBeVisible({timeout: 20_000});
  await photo(page, 'core50/s3-o41.png');
  await page.getByRole('button', {name: 'Memoria'}).click();
  await expect(page.getByRole('dialog', {name: 'Memoria'}).getByText('Taza azul')).toHaveCount(1);
});

test.describe('service worker', () => {
  test.use({serviceWorkers: 'allow'});
  test('al actualizar desde la 0.3 libera sus cachés antiguas y conserva la memoria', async ({page}) => {
    await page.goto('./TERCEROS.md');
    const legacy = await page.evaluate(async () => {
      const key = 'axiom:' + new URL('./', location.href).href + ':v03';
      await (await caches.open(key)).put('./modelo-antiguo', new Response('x'.repeat(1000)));
      return key;
    });
    await page.goto('./');
    await page.evaluate(() => navigator.serviceWorker.ready);
    await expect.poll(() => page.evaluate(() => caches.keys()), {timeout: 30_000}).not.toContain(legacy);
  });
});
