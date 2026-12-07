// Prueba integral de la plataforma de investigación experimental de AXIOM:
// mapa espacial, línea de tiempo clicable, pregunta retroactiva con citas,
// reglas sin código en español natural, fusión CSV, aprendizaje recurrente con vuelta atrás y WCAG 2.2 AA.
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const audit = async (page: import('@playwright/test').Page) => {
  const result = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  return result.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target.join(' ')).join(' | ')}`);
};

test('flujo completo de investigación: explorar, preguntar retroactivo, regla natural, CSV, aprendizaje y accesibilidad', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));

  await page.goto('./');
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialog).toBeVisible();
  await dialog.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished)));

  // 1. Cargar ejemplo interactivo y comprobar mapa espacial + línea de tiempo clicable
  await dialog.getByRole('button', {name: 'Cargar ejemplo interactivo'}).click();
  await expect(dialog.locator('svg.spatial-map')).toBeVisible();
  await expect(dialog.getByText(/Línea de tiempo y hallazgos/)).toBeVisible();
  await dialog.locator('.timeline-item').first().click();
  await expect(dialog.getByText(/Evidencia del instante/)).toBeVisible();
  expect(await audit(page), 'Explorar WCAG').toEqual([]);

  // 2. Pregunta retroactiva local (0 USD) con citas clicables que saltan a la sesión
  await dialog.getByRole('button', {name: 'Preguntar', exact: true}).click();
  await dialog.getByLabel(/Pregunta sobre tus sesiones/).fill('¿Se desviaba el coche antes de llegar al final?');
  await dialog.getByRole('button', {name: 'Investigar pregunta'}).click();
  await expect(dialog.getByText(/Cálculo local · 0,00 USD/)).toBeVisible();
  await expect(dialog.locator('.answer-title').filter({hasText: /Sí:/})).toBeVisible();
  expect(await audit(page), 'Preguntar WCAG').toEqual([]);
  await dialog.locator('.evidence-btn').first().click();
  await expect(dialog.locator('svg.spatial-map')).toBeVisible();

  // 3. Regla en español natural sin código + ejecución retroactiva sobre sesiones pasadas
  await dialog.getByRole('button', {name: 'Mediciones', exact: true}).click();
  const naturalRule = 'Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual';
  await dialog.getByLabel(/Describe una medición/).fill(naturalRule);
  await expect(dialog.getByText(/Regla compilada:/)).toBeVisible();
  await dialog.getByRole('button', {name: 'Guardar medición'}).click();
  await dialog.getByRole('button', {name: 'Probar en sesiones pasadas'}).first().click();
  await expect(dialog.getByText(/Resultado retroactivo/)).toBeVisible();
  await expect(dialog.locator('.evidence-btn .status.bad').first()).toBeVisible();
  expect(await audit(page), 'Mediciones WCAG').toEqual([]);

  // 4. Fusión con tabla CSV + ciclo de aprendizaje recurrente + adopción y vuelta atrás en 1 toque
  await dialog.getByRole('button', {name: 'Datos', exact: true}).click();
  await expect(dialog.getByText(/Correlaciones detectadas/)).toBeVisible();
  await dialog.getByLabel('Nombre de la tabla CSV').fill('masas.csv');
  await dialog.getByLabel('Contenido CSV').fill('session_id,masa_g\ndemo-rampa-1,40\ndemo-rampa-2,60\ndemo-rampa-3,80');
  await dialog.getByRole('button', {name: 'Importar CSV'}).click();
  await expect(dialog.getByText('masas.csv', {exact: true})).toBeVisible();

  await dialog.getByRole('button', {name: 'Analizar y re-escanear sesiones'}).click();
  await expect(dialog.getByRole('button', {name: 'Adoptar mejora'}).first()).toBeVisible();
  await dialog.getByRole('button', {name: 'Adoptar mejora'}).first().click();
  await expect(dialog.getByText('adoptada').first()).toBeVisible();
  await dialog.getByRole('button', {name: 'Volver atrás'}).first().click();
  await expect(dialog.getByText('revertida').first()).toBeVisible();
  expect(await audit(page), 'Datos WCAG').toEqual([]);

  // 5. Retirar ejemplo interactivo limpiamente
  await dialog.getByRole('button', {name: 'Explorar', exact: true}).click();
  await dialog.getByRole('button', {name: 'Quitar ejemplo'}).click();
  await expect(dialog.getByText('Tu mesa de investigación está lista')).toBeVisible();
  expect(errors).toEqual([]);
});
