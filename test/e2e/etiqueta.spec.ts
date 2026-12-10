// Modo foto con la memoria vacía: la etiqueta del detector se puede tocar y abre Enseñar con el nombre propuesto.
// Antes era texto inerte (hallazgo 9 de docs/horizonte/auditoria-visual.md).
import {test, expect} from '@playwright/test';
import {fixture} from './helpers.ts';

test('tocar la etiqueta de una foto abre Enseñar con el nombre propuesto', async ({page}) => {
  await page.goto('./');
  await page.locator('input[type=file][accept="image/*"]').setInputFiles(fixture('cat.jpg'));
  const tag = page.locator('.reticle .tag');
  await expect(tag).toBeVisible({timeout: 60_000});
  const name = (await tag.textContent())!.replace('›', '').trim();
  await tag.click();
  const dialog = page.getByRole('dialog', {name: 'Enseñar'});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByLabel('¿Qué es?')).toHaveValue(new RegExp(name.split(' ')[0]!.replace(/[¿?]/g, ''), 'i'));
});
