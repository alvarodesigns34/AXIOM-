// Modelos experimentales (AXIOM 3.0 · F2-T3): no se descarga al arrancar; al activarlo en Ajustes descarga
// la cabeza T3 y su extractor dedicado dinov2s-t3-q8.onnx con verificación de integridad, analiza una foto
// sin tocar la memoria del usuario y se libera al desactivarlo.
import {test, expect} from '@playwright/test';
import {photo, settledTag} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('Modelos experimentales T3 se carga bajo demanda, analiza con el extractor dedicado y no escribe en memoria', async ({page}) => {
  test.setTimeout(120_000);
  const requests: string[] = [];
  const errors: string[] = [];
  page.on('request', req => requests.push(req.url()));
  page.on('pageerror', err => errors.push(err.message));

  await page.goto('./');
  await photo(page, 'core50/s1-o41.png');

  // Con el ajuste desactivado nunca se descarga ni la cabeza ni el extractor T3.
  expect(requests.some(u => u.includes('dinov2s-t3-q8.onnx') || u.includes('t3-cabeza-t1'))).toBe(false);

  // Al activar el ajuste en Ajustes se descarga, valida SHA-256 e inicializa el extractor T3 en su worker.
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const sheet = page.getByRole('dialog', {name: 'Ajustes'});
  await expect(sheet).toBeVisible();
  const toggle = sheet.getByRole('checkbox', {name: /Modelos experimentales/});
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(sheet.getByText('41 categorías · t3-cabeza-t1 1.0.0')).toBeVisible({timeout: 60_000});
  expect(requests.some(u => u.includes('t3-cabeza-t1-1.0.0.json'))).toBe(true);
  expect(requests.some(u => u.includes('dinov2s-t3-q8.onnx'))).toBe(true);
  await sheet.getByRole('button', {name: 'Cerrar'}).click();
  await expect(sheet).toBeHidden();

  // En modo foto sin conceptos enseñados, ejecuta el extractor T3 y no guarda nada en memoria.
  await photo(page, 'core50/s2-o41.png');
  const tag = await settledTag(page);
  expect(tag.length).toBeGreaterThan(0);

  // La memoria del usuario sigue intacta (vacía).
  await page.getByRole('button', {name: 'Memoria'}).click();
  const mem = page.getByRole('dialog', {name: 'Memoria'});
  await expect(mem.getByText('Aún no has enseñado nada.')).toBeVisible();
  await mem.getByRole('button', {name: 'Cerrar'}).click();
  await expect(mem).toBeHidden();

  // Al desactivar el ajuste el estado vuelve a apagado limpiamente.
  await page.getByRole('button', {name: 'Ajustes'}).click();
  await sheet.getByRole('checkbox', {name: /Modelos experimentales/}).uncheck();
  await expect(sheet.getByText('41 categorías · t3-cabeza-t1 1.0.0')).toHaveCount(0);
  expect(errors).toEqual([]);
});
