// Flujos completos que no tenían prueba de extremo a extremo: ajustes que persisten tras recargar y calibración de
// «Medir» con la cámara (simulada por Chromium).
import {test, expect} from '@playwright/test';

test.use({launchOptions: {executablePath: process.env.AXIOM_CHROMIUM || undefined,
  args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream']}, permissions: ['camera']});

test('un ajuste cambiado sigue igual tras recargar la app', async ({page}) => {
  await page.goto('./');
  await page.getByRole('button', {name: 'Ajustes'}).first().click();
  const saver = page.getByRole('dialog', {name: 'Ajustes'}).getByLabel(/Ahorro de batería/);
  const before = await saver.isChecked();
  await saver.click();
  await expect(saver).toBeChecked({checked: !before});
  await page.reload();
  await page.getByRole('button', {name: 'Ajustes'}).first().click();
  await expect(page.getByRole('dialog', {name: 'Ajustes'}).getByLabel(/Ahorro de batería/)).toBeChecked({checked: !before});
});

test('Medir: calibrar el plano cuenta los toques y permite deshacer', async ({page}) => {
  await page.goto('./');
  await page.getByRole('button', {name: /Abrir cámara/}).click();
  await expect(page.locator('video')).toBeVisible({timeout: 20_000});
  await page.getByRole('button', {name: 'Medir movimiento'}).click();
  const lab = page.getByRole('dialog', {name: /Medir/});
  await lab.getByRole('button', {name: 'Calibrar plano'}).click({timeout: 20_000});
  await expect(lab.getByText(/Paso 1 de \d+/)).toBeVisible();
  const stage = page.locator('.stage');
  const box = (await stage.boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.3, box.y + box.height * 0.3);
  await expect(lab.getByText(/Paso 2 de \d+/)).toBeVisible();
  await lab.getByRole('button', {name: 'Deshacer toque'}).click();
  await expect(lab.getByText(/Paso 1 de \d+/)).toBeVisible();
});
