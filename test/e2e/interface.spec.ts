// Interfaz: arranque, hojas, teclado, sin desbordamiento horizontal y funcionamiento sin conexión.
import {test, expect} from '@playwright/test';
import {photo} from './helpers.ts';

test('arranca sin errores y presenta la portada', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto('./');
  await expect(page.getByRole('heading', {level: 1})).toBeVisible();
  await expect(page.getByRole('button', {name: 'Abrir cámara'})).toBeVisible();
  await expect(page.getByText('Memoria vacía')).toBeVisible();
  expect(errors).toEqual([]);
});

test('las hojas se abren, reciben el foco, se cierran con Escape y no desbordan', async ({page}) => {
  await page.goto('./');
  await photo(page, 'core50/s3-o41.png');
  for (const [button, title] of [['Memoria', 'Memoria'], ['Ajustes', 'Ajustes'], ['Medir movimiento', 'Medir movimiento']] as const) {
    await page.getByRole('button', {name: button}).click();
    const dialog = page.getByRole('dialog', {name: title});
    await expect(dialog).toBeVisible();
    if (title !== 'Medir movimiento') await expect(dialog).toBeFocused(); // el panel compacto deja la imagen operable
    await dialog.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished)));
    const box = await dialog.boundingBox();
    const view = page.viewportSize()!;
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(view.width + 0.5);
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
  }
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
});

test('vuelve a abrir sin conexión gracias al service worker', async ({page, context, browserName}) => {
  test.skip(browserName !== 'chromium', 'el modo sin conexión de WebKit en Linux no representa a Safari');
  await page.goto('./');
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.reload();
  await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
  await context.setOffline(true);
  await page.reload();
  await expect(page.getByRole('button', {name: 'Abrir cámara'})).toBeVisible();
  await context.setOffline(false);
});
