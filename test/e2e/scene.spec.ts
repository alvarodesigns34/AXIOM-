// Escena: profundidad relativa (Depth Anything V2 Small) y lectura de texto (Tesseract), en el dispositivo.
import {test, expect} from '@playwright/test';
import {photo, teach} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('calcula la profundidad relativa de una foto', async ({page}) => {
  await page.goto('./');
  await photo(page, 'core50/s3-o41.png');
  await page.getByRole('button', {name: 'Escena'}).click();
  const sheet = page.getByRole('dialog', {name: 'Escena'});
  await sheet.getByRole('button', {name: 'Calcular profundidad'}).click();
  await expect(sheet.getByText(/Calculado en \d+ ms/)).toBeVisible({timeout: 90_000});
  const size = await sheet.locator('canvas.depth:not(.frame)').evaluate((c: HTMLCanvasElement) => [c.width, c.height]);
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

test('busca en todo el encuadre lo que ha aprendido y lo sitúa', async ({page}) => {
  test.setTimeout(240_000);
  await page.goto('./');
  await page.getByRole('button', {name: 'Usar una foto'}).waitFor();
  // Esta prueba mide LOCALIZACIÓN, no generalización (eso lo mide el protocolo CORe50): la taza se enseña con la
  // misma vista que aparece en la escena; el adaptador, con una vista de otra sesión. La taza vuelta del revés de
  // s7 no se reconoce con solo las vistas de s1-s3 (comprobado), y eso es correcto, no un fallo de la búsqueda.
  for (const f of ['core50/s1-o41.png', 'core50/s7-o41.png']) { await photo(page, f); await teach(page, 'Mi taza'); }
  await photo(page, 'core50/s3-o1.png');
  await teach(page, 'Adaptador');
  // Dos objetos pequeños, a otra escala y sobre el fondo de otra escena: ninguno ocupa el centro del encuadre.
  await photo(page, 'scene-two-objects.png');
  await page.getByRole('button', {name: 'Escena'}).click();
  const sheet = page.getByRole('dialog', {name: 'Escena'});
  await sheet.getByRole('button', {name: 'Buscar lo que conoce'}).click();
  await expect(sheet.getByText(/regiones en \d+ ms/)).toBeVisible({timeout: 120_000});
  const items = sheet.locator('ul.found li');
  await expect(items.filter({hasText: 'Mi taza'})).toContainText('a la derecha');
  await expect(items.filter({hasText: 'Adaptador'})).toContainText('a la izquierda');
  // Cada objeto aparece una sola vez (las ventanas solapadas del mismo objeto se funden).
  await expect(items).toHaveCount(2);
});
