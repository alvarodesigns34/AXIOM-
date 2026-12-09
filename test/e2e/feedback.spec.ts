// Retroalimentación inmediata con el extractor real: confirmar, rechazar y corregir desde la etiqueta del visor,
// y comprobar que cada respuesta tiene consecuencias en reconocimientos posteriores y en Evolución.
import {test, expect, type Page} from '@playwright/test';
import {photo, settledTag, teach} from './helpers.ts';

test.use({serviceWorkers: 'block'});

async function answer(page: Page, choices: RegExp) {
  await page.locator('.reticle .tag').click();
  const sheet = page.getByRole('dialog', {name: 'Interpretación'});
  await expect(sheet).toBeVisible();
  await sheet.getByRole('button', {name: choices}).first().click();
  await expect(sheet.getByRole('status')).toBeVisible({timeout: 60_000});
  const text = (await sheet.getByRole('status').textContent()) ?? '';
  await sheet.getByRole('button', {name: 'Listo'}).click();
  return text;
}

test('confirmar, rechazar y corregir cambian lo que AXIOM decide después', async ({page}) => {
  test.setTimeout(240_000);
  await page.goto('./');
  await page.getByRole('button', {name: 'Usar una foto'}).waitFor();
  await photo(page, 'core50/s1-o41.png');
  await teach(page, 'Mi taza');

  // 1. Otra sesión de la taza: AXIOM la afirma o la sugiere; el usuario lo confirma y la vista se aprende.
  await photo(page, 'core50/s2-o41.png');
  const first = await settledTag(page);
  expect(first).toContain('Mi taza');
  const confirmed = await answer(page, /^(Correcto|Sí, es Mi taza)$/);
  expect(confirmed).toMatch(/Aprendo esta vista|verificación/);

  // 2. Un adaptador: el usuario dice qué es. Una vista de OTRA sesión del adaptador pasa a reconocerse.
  await photo(page, 'core50/s3-o1.png');
  await settledTag(page);
  await page.locator('.reticle .tag').click();
  const sheet = page.getByRole('dialog', {name: 'Interpretación'});
  await sheet.getByRole('button', {name: /otra cosa|^Es…$/}).first().click();
  await sheet.getByLabel('¿Qué es?').fill('Adaptador');
  await sheet.getByRole('button', {name: 'Su tipo'}).click();
  await sheet.getByRole('button', {name: 'Corregir'}).click();
  await expect(sheet.getByRole('status')).toContainText('Aprendo esta vista porque me equivoqué');
  await expect(sheet.getByRole('status')).toContainText('«Adaptador»');
  await sheet.getByRole('button', {name: 'Listo'}).click();
  await photo(page, 'core50/s7-o1.png');
  expect(await settledTag(page)).toContain('Adaptador');

  // 3. Un rotulador: si AXIOM lo afirma como algo aprendido, «Incorrecto» lo convierte en ejemplo difícil;
  //    si no (abstención o hipótesis visual previa), «No es nada que conozca» cuenta como rechazo correcto.
  //    En ambos casos después no lo afirma como ningún concepto enseñado.
  await photo(page, 'core50/s3-o36.png');
  const tag = await settledTag(page);
  const claimedLearned = /^(¿?(Mi taza|Adaptador)\??)(\s|$)/.test(tag);
  if (claimedLearned) await answer(page, /^Incorrecto$/);
  else await answer(page, /^No es nada que conozca$/);
  await photo(page, 'core50/s3-o36.png');
  const after = await settledTag(page);
  expect(after).toMatch(/No lo conozco|No es |Parece |¿/);
  expect(after).not.toMatch(/^(¿?(Mi taza|Adaptador)\??)(\s|$)/);

  // 4. Evolución (desde Memoria) refleja las respuestas, separadas de la evaluación independiente.
  await page.getByRole('button', {name: 'Memoria'}).click();
  await page.getByRole('dialog', {name: 'Memoria'}).getByRole('button', {name: 'Evolución'}).click();
  const evo = page.getByRole('dialog', {name: 'Evolución'});
  await expect(evo.getByText('Interpretaciones respondidas')).toBeVisible();
  await expect(evo.locator('dt:has-text("Interpretaciones respondidas") + dd')).toHaveText('3');
  await expect(evo.getByText('Uso')).toBeVisible();
  await expect(evo.getByText('Evaluación independiente')).toBeVisible();

  // 5. Persisten tras recargar (memoria episódica en IndexedDB).
  await page.reload();
  await page.getByRole('button', {name: 'Evolución'}).click();
  await expect(page.getByRole('dialog', {name: 'Evolución'}).locator('dt:has-text("Interpretaciones respondidas") + dd')).toHaveText('3');
});
