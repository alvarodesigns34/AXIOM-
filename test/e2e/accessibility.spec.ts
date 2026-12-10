// Accesibilidad automática (axe, WCAG 2.2 A/AA) en la portada y en las hojas principales.
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {photo, teach, settledTag} from './helpers.ts';

const audit = async (page: import('@playwright/test').Page) => {
  // axe no puede medir el contraste de un elemento a media animación de entrada (opacidad < 1): se esperan las
  // animaciones finitas, sin relajar ninguna regla.
  await page.waitForFunction(() => document.getAnimations().every(a => a.playState !== 'running' || a.effect?.getComputedTiming().iterations === Infinity));
  const result = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  return result.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target.join(' ')).join(' | ')}`);
};

test('portada sin infracciones', async ({page}) => {
  await page.goto('./');
  await expect(page.getByRole('button', {name: 'Abrir cámara'})).toBeVisible();
  expect(await audit(page)).toEqual([]);
});

test('visor y hojas sin infracciones', async ({page}) => {
  await page.goto('./');
  await photo(page, 'core50/s3-o41.png');
  expect(await audit(page)).toEqual([]);
  for (const name of ['Memoria', 'Evolución', 'Ajustes', 'Preguntar', 'Escena', 'Investigar']) {
    if (name === 'Evolución') await page.getByRole('button', {name: 'Memoria'}).click();
    await page.getByRole('button', {name}).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await dialog.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished)));
    expect(await audit(page), name).toEqual([]);
    await page.keyboard.press('Escape');
  }
});

test('la hoja de interpretación es accesible', async ({page}, info) => {
  test.skip(info.project.name !== 'chromium-iphone', 'basta con un proyecto: la hoja es la misma');
  await page.goto('./');
  await page.getByRole('button', {name: 'Usar una foto'}).waitFor();
  test.setTimeout(180_000);
  await photo(page, 'core50/s1-o41.png');
  await teach(page, 'Mi taza');
  await photo(page, 'core50/s3-o41.png');
  await settledTag(page);
  await page.locator('.reticle .tag').click();
  const sheet = page.getByRole('dialog', {name: 'Interpretación'});
  await expect(sheet).toBeVisible();
  await sheet.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished)));
  expect(await audit(page)).toEqual([]);
});
