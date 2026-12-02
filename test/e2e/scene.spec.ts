// Escena: profundidad relativa (Depth Anything V2 Small) y lectura de texto (Tesseract), en el dispositivo.
import {test, expect} from '@playwright/test';
import {photo} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('calcula la profundidad relativa de una foto', async ({page}) => {
  await page.goto('./');
  await photo(page, 'core50/s3-o41.png');
  await page.getByRole('button', {name: 'Escena'}).click();
  const sheet = page.getByRole('dialog', {name: 'Escena'});
  await sheet.getByRole('button', {name: 'Calcular profundidad'}).click();
  await expect(sheet.getByText(/Calculado en \d+ ms/)).toBeVisible({timeout: 90_000});
  const size = await sheet.locator('canvas.depth').evaluate((c: HTMLCanvasElement) => [c.width, c.height]);
  expect(size[0]).toBeGreaterThan(100);
  expect(size[1]).toBeGreaterThan(100);
});

test('lee el texto de una etiqueta', async ({page}) => {
  await page.goto('./');
  await photo(page, 'label.png');
  await page.getByRole('button', {name: 'Escena'}).click();
  const sheet = page.getByRole('dialog', {name: 'Escena'});
  await sheet.getByRole('button', {name: 'Leer texto'}).click();
  await expect(sheet.locator('pre.ocr')).toBeVisible({timeout: 90_000});
  await expect(sheet.locator('pre.ocr')).toContainText('AXIOM 204');
});
