import {expect, type Page} from '@playwright/test';
import {fileURLToPath} from 'node:url';

export const fixture = (name: string) => fileURLToPath(new URL('./fixtures/' + name, import.meta.url));

/** Modo foto: carga una imagen de prueba en el visor como si fuera el fotograma de la cámara. */
export async function photo(page: Page, name: string) {
  await page.locator('input[type=file][accept="image/*"]').setInputFiles(fixture(name));
  await expect(page.locator('.reticle')).toBeVisible();
}

/** Espera a que la etiqueta de la retícula se estabilice y la devuelve. */
export async function settledTag(page: Page) {
  const tag = page.locator('.reticle .tag');
  let last = '', same = 0;
  for (let i = 0; i < 60 && same < 3; i++) {
    await page.waitForTimeout(400);
    const now = (await tag.textContent({timeout: 300}).catch(() => '')) ?? '';
    same = now && now === last ? same + 1 : 0;
    last = now;
  }
  return last;
}

export async function teach(page: Page, name: string) {
  await page.getByRole('button', {name: 'Enseñar lo que hay en el visor'}).click();
  await page.getByLabel('¿Qué es?').fill(name);
  await page.getByRole('button', {name: /Capturar/}).click();
  await page.getByRole('button', {name: 'Guardar en la memoria'}).click({timeout: 90_000});
  await expect(page.getByText(/vistas? nuevas?/)).toBeVisible();
  await page.getByRole('button', {name: 'Listo'}).click();
}
