// Accesibilidad automática (axe, WCAG 2.2 A/AA) en la portada y en las hojas principales.
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import {photo} from './helpers.ts';

const audit = async (page: import('@playwright/test').Page) => {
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
  for (const name of ['Memoria', 'Ajustes', 'Preguntar']) {
    await page.getByRole('button', {name}).click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.waitForTimeout(400); // fin de la animación de entrada
    expect(await audit(page), name).toEqual([]);
    await page.keyboard.press('Escape');
  }
});
