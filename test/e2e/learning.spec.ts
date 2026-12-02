// Bucle de aprendizaje local completo con el extractor real (DINOv2-S en ONNX Runtime Web) y fotos de
// CORe50 (CC BY 4.0): enseñar una taza en dos sesiones, reconocerla en una tercera y rechazar objetos
// que no ha visto. Sin nube. Comprueba también que la memoria sobrevive a una recarga.
import {test, expect} from '@playwright/test';
import {photo, settledTag, teach} from './helpers.ts';

test.use({serviceWorkers: 'block'});

test('enseña, reconoce, rechaza lo desconocido y recuerda tras recargar', async ({page}) => {
  await page.goto('./');
  await page.getByRole('button', {name: 'Usar una foto'}).waitFor();
  await photo(page, 'core50/s1-o41.png');
  await teach(page, 'Mi taza');
  await photo(page, 'core50/s2-o41.png');
  await teach(page, 'Mi taza');

  await photo(page, 'core50/s3-o41.png');
  expect(await settledTag(page)).toContain('Mi taza');

  // Un adaptador y un rotulador: el sistema debe abstenerse, no forzar «Mi taza».
  for (const other of ['core50/s3-o1.png', 'core50/s3-o36.png']) {
    await photo(page, other);
    expect(await settledTag(page)).not.toContain('Mi taza');
  }

  await page.reload();
  await expect(page.getByText('1 concepto en tu memoria', {exact: false})).toBeVisible();
  await photo(page, 'core50/s3-o41.png');
  expect(await settledTag(page)).toContain('Mi taza');

  await page.getByRole('button', {name: 'Memoria'}).click();
  await expect(page.getByRole('dialog', {name: 'Memoria'}).getByText('Mi taza')).toBeVisible();
});
