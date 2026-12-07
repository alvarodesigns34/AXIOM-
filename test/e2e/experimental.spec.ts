// Reconocimiento visual ampliado (AXIOM 3.0 · T4 v2, 90 categorías): no se descarga en la portada;
// al abrir una foto o cámara se carga bajo demanda junto con dinov2s-t3-q8.onnx (con verificación SHA-256),
// ofrece sugerencias visuales sin escribir en la memoria personal y puede desactivarse/reactivarse en Ajustes.
import {test, expect} from '@playwright/test';
import {photo, settledTag} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('Reconocimiento visual ampliado T4 (90 categorías) carga bajo demanda al usar foto, respeta memoria vacía y se puede desactivar', async ({page}) => {
  test.setTimeout(120_000);
  const requests: string[] = [];
  const errors: string[] = [];
  page.on('request', req => requests.push(req.url()));
  page.on('pageerror', err => errors.push(err.message));

  await page.goto('./');
  await expect(page.getByRole('button', {name: 'Usar una foto'})).toBeVisible();

  // En la portada (antes de abrir cámara o foto) no se descarga el modelo visual ampliado.
  expect(requests.some(u => u.includes('dinov2s-t3-q8.onnx') || u.includes('t4-cabeza-v3'))).toBe(false);

  // Al cargar una foto se descarga bajo demanda la cabeza T4 v3 (90 categorías) y su extractor dedicado.
  await photo(page, 'core50/s1-o41.png');
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const sheet = page.getByRole('dialog', {name: 'Ajustes'});
  await expect(sheet).toBeVisible();
  const toggle = sheet.getByRole('checkbox', {name: /Reconocimiento visual ampliado/});
  await expect(toggle).toBeChecked();
  await expect(sheet.getByText('90 categorías · t4-cabeza-v3 3.0.0')).toBeVisible({timeout: 60_000});
  expect(requests.some(u => u.includes('t4-cabeza-v3-3.0.0.json'))).toBe(true);
  expect(requests.some(u => u.includes('dinov2s-t3-q8.onnx'))).toBe(true);
  await sheet.getByRole('button', {name: 'Cerrar'}).click();
  await expect(sheet).toBeHidden();

  // En modo foto sin conceptos enseñados, ejecuta T4 y no guarda nada en memoria personal.
  await photo(page, 'core50/s2-o41.png');
  if (page.context().browser()?.browserType().name() === 'chromium') {
    const tag = await settledTag(page);
    expect(tag).toMatch(/taza/i);
  } else {
    // En WebKit headless MediaPipe puede no tener WebGL; comprobamos que T4 ejecuta igualmente el pase ONNX (> 0 ms).
    await page.getByRole('button', {name: 'Ajustes'}).click();
    await sheet.getByText('Opciones avanzadas y diagnóstico').click();
    await expect(sheet.locator('p.faint.num', {hasText: /vector [1-9]\d* ms/})).toBeVisible({timeout: 30_000});
    await sheet.getByRole('button', {name: 'Cerrar'}).click();
    await expect(sheet).toBeHidden();
  }

  // La memoria del usuario sigue intacta (vacía).
  await page.getByRole('button', {name: 'Memoria'}).click();
  const mem = page.getByRole('dialog', {name: 'Memoria'});
  await expect(mem.getByText('Aún no has enseñado nada.')).toBeVisible();
  await mem.getByRole('button', {name: 'Cerrar'}).click();
  await expect(mem).toBeHidden();

  // Al desactivar el ajuste en Ajustes se libera limpiamente, y al reactivarlo vuelve a estar listo.
  await page.getByRole('button', {name: 'Ajustes'}).click();
  await sheet.getByRole('checkbox', {name: /Reconocimiento visual ampliado/}).uncheck();
  await expect(sheet.getByText('90 categorías · t4-cabeza-v3 3.0.0')).toHaveCount(0);
  await sheet.getByRole('checkbox', {name: /Reconocimiento visual ampliado/}).check();
  await expect(sheet.getByText('90 categorías · t4-cabeza-v3 3.0.0')).toBeVisible({timeout: 60_000});
  expect(errors).toEqual([]);
});
