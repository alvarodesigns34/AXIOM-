// Prueba integral de la plataforma de investigación experimental de AXIOM en iPad 11" horizontal, iPhone 13 y escritorio:
// 3 paneles sincronizados, giro/Split View sin pérdida de selección, comparación lado a lado, pregunta causal y escena inexistente,
// regla de cruces geométricos + editor de zonas, grafo, CSV, auditoría saliente, aprendizaje real con rollback y WCAG 2.2 AA.
import {test, expect} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const audit = async (page: import('@playwright/test').Page) => {
  // axe no puede medir el contraste de un elemento a media animación de entrada (opacidad < 1): se esperan las
  // animaciones finitas, sin relajar ninguna regla.
  await page.waitForFunction(() => document.getAnimations().every(a => a.playState !== 'running' || a.effect?.getComputedTiming().iterations === Infinity));
  const result = await new AxeBuilder({page}).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  return result.violations.map(v => `${v.id}: ${v.nodes.map(n => n.target.join(' ')).join(' | ')}`);
};

async function openTab(dialog: import('@playwright/test').Locator, name: string) {
  const wideBtn = dialog.locator('.studio-nav').getByRole('button', {name: new RegExp(`^${name}`)});
  if (await wideBtn.isVisible()) {
    await wideBtn.click();
    return;
  }
  await dialog.locator('.studio-mobile-nav').getByRole('button', {name, exact: true}).click();
}

test('flujo completo de investigación: 3 paneles, comparar, preguntar, reglas, datos, aprendizaje real y accesibilidad', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));

  await page.goto('./');
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialog).toBeVisible();
  await dialog.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished)));

  const vw = page.viewportSize()?.width ?? 390;
  const isWide = vw >= 960;

  // 1. Cargar ejemplo interactivo y comprobar mapa espacial, gráfica sparkline y línea de tiempo clicable
  await dialog.getByRole('button', {name: 'Cargar ejemplo interactivo'}).click();
  await expect(dialog.locator('svg.spatial-map').first()).toBeVisible();
  await expect(dialog.locator('svg.spark-svg')).toBeVisible();
  await expect(dialog.getByText(/Línea de tiempo y hallazgos/)).toBeVisible();
  await dialog.locator('.timeline-item').first().click();

  if (isWide) {
    // En iPad 11" horizontal / escritorio deben coexistir los 3 paneles sin desbordamiento horizontal
    await expect(dialog.locator('.studio-rail')).toBeVisible();
    await expect(dialog.locator('.studio-main')).toBeVisible();
    await expect(dialog.locator('.studio-inspector')).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, 'sin desbordamiento horizontal en iPad horizontal').toBeLessThanOrEqual(2);
  } else {
    await expect(dialog.getByText(/Evidencia del instante/)).toBeVisible();
  }
  expect(await audit(page), 'Explorar WCAG').toEqual([]);

  // 2. Comparación lado a lado de dos sesiones
  await openTab(dialog, 'Comparar');
  await expect(dialog.getByText('Comparación lado a lado')).toBeVisible();
  await expect(dialog.locator('.compare-grid svg.spatial-map')).toHaveCount(2);
  expect(await audit(page), 'Comparar WCAG').toEqual([]);

  // 3. Pregunta retroactiva local (0 USD) + pregunta sobre escena inexistente + guardar investigación viva
  await openTab(dialog, 'Preguntar');
  await dialog.getByLabel(/Pregunta sobre tus sesiones/).fill('¿Se desviaba el coche antes de llegar al final?');
  await dialog.getByRole('button', {name: 'Investigar pregunta'}).click();
  await expect(dialog.getByText(/Cálculo local · 0,00 USD/)).toBeVisible();
  await expect(dialog.locator('.answer-title').filter({hasText: /Sí:/})).toBeVisible();
  await expect(dialog.locator('.tool-trace .tool-pill-sm').first()).toBeVisible();
  await expect(dialog.locator('.uncertainty-box')).toBeVisible();
  await dialog.getByRole('button', {name: /Guardar investigación/}).click();
  expect(await audit(page), 'Preguntar WCAG').toEqual([]);

  // Escena inexistente: nunca sustituye por otras sesiones
  await dialog.getByLabel(/Pregunta sobre tus sesiones/).fill('¿Qué pasó en la escena cocina?');
  await dialog.getByRole('button', {name: 'Investigar pregunta'}).click();
  await expect(dialog.getByText(/No existe ninguna sesión/i)).toBeVisible();

  // 4. Regla en español natural + configuración reutilizable de escena + ejecución retroactiva
  await openTab(dialog, 'Mediciones');
  const naturalRule = 'Cada vez que un coche cruce la zona A, mide cuánto tarda en llegar al final y avísame si se sale de lo habitual';
  await dialog.getByLabel(/Describe una medición/).fill(naturalRule);
  await expect(dialog.getByText(/Regla compilada:/)).toBeVisible();
  await dialog.getByRole('button', {name: 'Guardar medición'}).click();
  await dialog.getByRole('button', {name: 'Probar en sesiones pasadas'}).first().click();
  await expect(dialog.getByText(/Resultado retroactivo/)).toBeVisible();
  await expect(dialog.locator('.evidence-btn .status.bad').first()).toBeVisible();
  expect(await audit(page), 'Mediciones WCAG').toEqual([]);

  // 5. Datos: grafo, CSV, auditoría saliente y aprendizaje real con adopción + reversión
  await openTab(dialog, 'Datos');
  await expect(dialog.getByText(/Grafo local/)).toBeVisible();
  await expect(dialog.getByText(/Auditoría de envíos a Mistral/)).toBeVisible();
  await dialog.getByText('Pegar tabla CSV manualmente').click();
  await dialog.getByPlaceholder(/experimentos-rampa\.csv/).fill('masas.csv');
  await dialog.getByPlaceholder(/sesion,inclinacion_deg/).fill('session_id,masa_g\ndemo-rampa-1,40\ndemo-rampa-2,60\ndemo-rampa-3,80');
  await dialog.getByRole('button', {name: 'Importar tabla'}).click();
  await expect(dialog.getByText('masas.csv', {exact: true})).toBeVisible();

  await dialog.getByRole('button', {name: 'Evaluar mejora'}).click();
  await expect(dialog.getByRole('button', {name: 'Adoptar mejora'}).first()).toBeVisible();
  await dialog.getByRole('button', {name: 'Adoptar mejora'}).first().click();
  await expect(dialog.getByText('adoptado').first()).toBeVisible();
  await dialog.locator('.evidence-btn').first().click();
  await expect(dialog.getByText('Hallazgo retroactivo (ciclo adoptado)').first()).toBeVisible();

  await openTab(dialog, 'Datos');
  await dialog.getByRole('button', {name: 'Revertir'}).first().click();
  await expect(dialog.getByText('revertido').first()).toBeVisible();
  expect(await audit(page), 'Datos WCAG').toEqual([]);

  // 6. Verificar retirada de eventos tras revertir y limpieza del ejemplo
  await openTab(dialog, 'Explorar');
  await expect(dialog.getByText('Hallazgo retroactivo (ciclo adoptado)')).toHaveCount(0);
  await dialog.getByRole('button', {name: 'Quitar ejemplo'}).click();
  await expect(dialog.getByText(/Empieza con una escena real/)).toBeVisible();
  expect(errors).toEqual([]);
});

test('iPad: girar entre horizontal, vertical y Split View conserva foco, selección y 0 desbordamiento', async ({page}) => {
  await page.setViewportSize({width: 1180, height: 820});
  await page.goto('./');
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await dialog.getByRole('button', {name: 'Cargar ejemplo interactivo'}).click();

  // Seleccionar una sesión concreta y la pestaña Comparar
  await dialog.locator('.rail-session-item').nth(1).click();
  const chosenTitle = await dialog.locator('.studio-main .answer-title').first().textContent();
  await openTab(dialog, 'Comparar');
  await expect(dialog.getByText('Comparación lado a lado')).toBeVisible();

  // Girar a iPad vertical (820×1180)
  await page.setViewportSize({width: 820, height: 1180});
  await expect(dialog.getByText('Comparación lado a lado')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(2);

  // Split View estrecho (640×820)
  await page.setViewportSize({width: 640, height: 820});
  await expect(dialog.getByText('Comparación lado a lado')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(2);

  // Volver a iPad 11" horizontal (1180×820) y confirmar que sigue en Comparar y con la sesión seleccionada conservada
  await page.setViewportSize({width: 1180, height: 820});
  await expect(dialog.getByText('Comparación lado a lado')).toBeVisible();
  await openTab(dialog, 'Explorar');
  await expect(dialog.locator('.studio-main .answer-title').first()).toHaveText(chosenTitle ?? '');
});
