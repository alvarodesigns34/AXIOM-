// Asistente con el servidor simulado (no hay llamadas cobrables): la vista previa muestra exactamente lo
// que se envía, nada sale antes de confirmar, la imagen va sin metadatos y lo que propone Mistral solo
// entra en la memoria tras la confirmación del usuario (las relaciones, como hipótesis).
import {test, expect, type Route, type Page} from '@playwright/test';
import {photo} from './helpers.ts';

test.use({serviceWorkers: 'block'});

const answer = {
  label: 'Taza de cerámica', category: 'vajilla', confidence: 'alta',
  evidence: ['Asa lateral', 'Boca circular abierta'], distinguishing: ['El asa la distingue de un vaso'],
  alternatives: [{label: 'Jarra', reason: 'forma parecida'}],
  relations: [{relation: 'es_un', object: 'recipiente'}], follow_up: '', refusal: '',
};

async function mockCloud(page: Page, analyzed: any[]) {
  await page.route('https://waywemumfoperzdxzmxm.supabase.co/**', async (route: Route) => {
    const url = route.request().url();
    const body = route.request().postDataJSON?.() ?? null;
    const json = (data: unknown, status = 200) => route.fulfill({status, contentType: 'application/json', body: JSON.stringify(data)});
    if (url.includes('/auth/v1/token')) return json({access_token: 'prueba', refresh_token: 'r', expires_in: 3600, user: {id: '00000000-0000-4000-8000-000000000001', email: 'p@example.com'}});
    if (url.includes('/functions/v1/axiom') && body?.action === 'status') return json({
      member: {external_enabled: true, budget_microusd: 1000000, spent_microusd: 0, reserved_microusd: 0},
      mistralEnabled: true,
      globalBudget: {budget_microusd: 1000000, spent_microusd: 0, reserved_microusd: 0, remaining_microusd: 1000000},
      keyConfigured: true,
      ...(body.verify ? {keyValid: true, models: {'mistral-large-2512': true, 'ministral-14b-2512': true, 'ministral-8b-2512': true}} : {})
    });
    if (url.includes('/functions/v1/axiom') && body?.action === 'analyze') { analyzed.push(body); return json({answer, model: 'simulado', cached: false, cost: 1200}); }
    if (url.includes('/rest/v1/axiom_records')) return json([]);
    if (url.includes('/rest/v1/rpc/axiom_push')) return json({revision: 1, accepted: 0, conflicts: []});
    return json({});
  });
}

async function signIn(page: Page) {
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const settings = page.getByRole('dialog', {name: 'Ajustes'});
  await settings.getByLabel('Correo').fill('p@example.com');
  await settings.getByLabel('Contraseña').fill('una-contraseña-larga');
  await settings.getByRole('button', {name: 'Entrar'}).click();
  await expect(settings.getByText('p@example.com')).toBeVisible();
  await settings.getByRole('button', {name: 'Cerrar', exact: true}).click();
}

test('vista previa exacta, envío mínimo y aprendizaje solo tras confirmar', async ({page}) => {
  const analyzed: any[] = [];
  await mockCloud(page, analyzed);

  await page.goto('./');
  await photo(page, 'core50/s3-o41.png');
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const settings = page.getByRole('dialog', {name: 'Ajustes'});
  await settings.getByLabel('Correo').fill('p@example.com');
  await settings.getByLabel('Contraseña').fill('una-contraseña-larga');
  await settings.getByRole('button', {name: 'Entrar'}).click();
  await expect(settings.getByText('p@example.com')).toBeVisible();
  await expect(settings.getByText(/Mistral conectado/)).toBeVisible();
  await settings.getByRole('button', {name: 'Comprobar Mistral'}).click();
  await expect(settings.getByText(/Verificado sin coste/)).toBeVisible();
  await settings.getByRole('button', {name: 'Cerrar', exact: true}).click();

  await page.getByRole('button', {name: 'Preguntar'}).click();
  const sheet = page.getByRole('dialog', {name: /Preguntar/});
  await sheet.getByLabel('Tu pregunta').fill('¿Qué es esto?');
  await sheet.getByText('Ver datos de la petición').click();
  const preview = sheet.locator('pre');
  await expect(preview).toContainText('¿Qué es esto?');
  expect(analyzed).toHaveLength(0);

  await sheet.getByRole('button', {name: 'Enviar a Mistral'}).click();
  await expect(sheet.getByText('Taza de cerámica')).toBeVisible();
  expect(analyzed).toHaveLength(1);
  const sent = analyzed[0];
  expect(sent.consent).toBe(true);
  expect(sent.image).toMatch(/^data:image\/jpeg;base64,/);
  const bytes = Buffer.from(sent.image.split(',')[1], 'base64');
  expect(bytes.includes(Buffer.from('Exif'))).toBe(false);
  expect(bytes.length).toBeLessThan(400_000);

  // Nada se ha aprendido todavía.
  await sheet.getByRole('button', {name: 'Es correcto'}).click();
  await sheet.getByRole('button', {name: 'Aprender esta vista'}).click();
  await expect(page.getByText(/Guardado «Taza de cerámica»/)).toBeVisible();
  await page.keyboard.press('Escape');

  await page.getByRole('button', {name: 'Memoria'}).click();
  await page.getByRole('dialog', {name: 'Memoria'}).getByText('Taza de cerámica').click();
  const concept = page.getByRole('dialog', {name: 'Taza de cerámica'});
  await expect(concept.getByText('recipiente')).toBeVisible();
  await expect(concept.getByText(/hipótesis/i).first()).toBeVisible();
});

test('adjunta el texto leído en Escena y lo muestra en la vista previa', async ({page}) => {
  const analyzed: any[] = [];
  await mockCloud(page, analyzed);
  await page.goto('./');
  await photo(page, 'label.png');
  await signIn(page);
  await page.getByRole('button', {name: 'Escena'}).click();
  await page.getByRole('dialog', {name: 'Escena'}).getByRole('button', {name: 'Leer texto'}).click();
  await expect(page.locator('pre.ocr')).toContainText('AXIOM 204', {timeout: 90_000});
  await page.keyboard.press('Escape');
  await page.getByRole('button', {name: 'Preguntar'}).click();
  const sheet = page.getByRole('dialog', {name: /Preguntar/});
  await sheet.getByLabel('Tu pregunta').fill('¿Qué pone?');
  await sheet.getByText('Ver datos de la petición').click();
  await expect(sheet.locator('pre')).toContainText('AXIOM 204');
  await sheet.getByRole('button', {name: 'Enviar a Mistral'}).click();
  await expect.poll(() => analyzed.length).toBe(1);
  expect(JSON.stringify(analyzed[0].context)).toContain('AXIOM 204');
});
