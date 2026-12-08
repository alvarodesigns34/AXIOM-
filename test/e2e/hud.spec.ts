// Auditoría integral de HUD en iPhone 13 e iPad 11" horizontal: recorre todas las pantallas y hojas
// (portada, cámara en vivo con cámara simulada, grabación, foto, cada hoja y cada pestaña de Investigar)
// y falla si algún control queda fuera de pantalla, tapado, recortado o con scroll horizontal interno indebido.
import {test, expect, type Page} from '@playwright/test';
import {auditHud, type HudReport} from './hud.ts';
import {photo} from './helpers.ts';

test.use({serviceWorkers: 'block'});

/** Cámara simulada: un lienzo animado servido como MediaStream (sin permisos reales ni hardware). */
async function fakeCamera(page: Page) {
  await page.addInitScript(() => {
    const canvas = document.createElement('canvas');
    canvas.width = 640; canvas.height = 480;
    const ctx = canvas.getContext('2d')!;
    let t = 0;
    setInterval(() => {
      t += 1;
      ctx.fillStyle = '#5a6470'; ctx.fillRect(0, 0, 640, 480);
      ctx.fillStyle = '#e4e7ea'; ctx.fillRect(80 + (t * 6) % 420, 180, 120, 90);
      ctx.fillStyle = '#20252b'; ctx.fillRect(400, 300 - (t * 3) % 160, 70, 70);
    }, 66);
    const md = navigator.mediaDevices ?? ({} as MediaDevices);
    Object.defineProperty(navigator, 'mediaDevices', {configurable: true, value: md});
    md.getUserMedia = async () => (canvas as HTMLCanvasElement & {captureStream: (fps: number) => MediaStream}).captureStream(15);
  });
}

async function openSheet(page: Page, button: string | RegExp, title: string) {
  await page.getByRole('button', {name: button}).first().click();
  const dialog = page.getByRole('dialog', {name: title});
  await expect(dialog).toBeVisible();
  await dialog.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished.catch(() => {}))));
  return dialog;
}

async function closeSheet(page: Page, title: string) {
  const dialog = page.getByRole('dialog', {name: title});
  await dialog.getByRole('button', {name: 'Cerrar'}).first().click();
  await expect(dialog).toBeHidden();
}

async function openTab(page: Page, name: string) {
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  const wide = dialog.locator('.studio-nav').getByRole('button', {name: new RegExp(`^${name}`)});
  if (await wide.isVisible()) await wide.click();
  else await dialog.locator('.studio-mobile-nav').getByRole('button', {name: name.split(' ')[0], exact: true}).click();
  await page.waitForTimeout(250);
}

function summarize(reports: HudReport[]) {
  return reports.filter(r => r.errors.length).map(r => `■ ${r.screen}\n  - ${r.errors.join('\n  - ')}`).join('\n');
}

test('HUD sin fallos en portada, cámara, grabación, foto, hojas e Investigar', async ({page}, info) => {
  test.setTimeout(240_000);
  const reports: HudReport[] = [];
  const check = async (screen: string) => {
    reports.push(await auditHud(page, screen));
    // Capturas opcionales para revisión visual (no se guardan en git).
    if (process.env.HUD_CAPTURAS) await page.screenshot({path: `${process.env.HUD_CAPTURAS}/${info.project.name}-${String(reports.length).padStart(2, '0')}-${screen.replace(/[^a-z0-9áéíóúñ]+/gi, '_')}.png`});
  };

  await fakeCamera(page);
  await page.goto('./');
  await expect(page.getByRole('heading', {level: 1})).toBeVisible();
  await check('portada');

  // Cámara en vivo con la barra de modos, el visor y la barra inferior.
  await page.getByRole('button', {name: 'Abrir cámara'}).click();
  await expect(page.locator('.dock')).toBeVisible();
  await page.waitForTimeout(800);
  await check('cámara en vivo');

  // Grabación en curso.
  await page.locator('.mode-switch').getByRole('button', {name: 'Grabar', exact: true}).click();
  await check('modo Grabar');
  {
    await page.getByRole('button', {name: 'Iniciar grabación'}).click();
    await page.waitForTimeout(1500);
    await check('grabación en curso');
    await page.getByRole('button', {name: 'Detener grabación y analizar'}).click();
    const inv = page.getByRole('dialog', {name: 'Investigar'});
    await expect(inv).toBeVisible({timeout: 30_000});
    await inv.evaluate(el => Promise.all(el.getAnimations({subtree: true}).map(a => a.finished.catch(() => {}))));
    await check('sesión recién grabada');
    await closeSheet(page, 'Investigar');
    await page.locator('.mode-switch').getByRole('button', {name: 'Identificar', exact: true}).click();
  }

  // Foto en el visor y cada hoja.
  await photo(page, 'core50/s1-o41.png');
  await check('foto en el visor');
  for (const [button, title] of [
    ['Memoria', 'Memoria'], ['Ajustes', 'Ajustes'], ['Preguntar', 'Preguntar'],
    ['Escena', 'Escena'], ['Evolución', 'Evolución'], ['Enseñar lo que hay en el visor', 'Enseñar'],
  ] as const) {
    const dialog = await openSheet(page, button, title);
    await check(`hoja ${title}`);
    if (title === 'Ajustes') {
      const adv = dialog.getByText('Opciones avanzadas y diagnóstico');
      if (await adv.isVisible().catch(() => false)) { await adv.click(); await check('hoja Ajustes · avanzadas'); }
    }
    await closeSheet(page, title);
  }
  await page.getByRole('button', {name: /Medir movimiento/}).first().click();
  await expect(page.getByRole('dialog', {name: 'Medir movimiento'})).toBeVisible();
  await check('hoja Medir movimiento');
  await closeSheet(page, 'Medir movimiento');

  // Investigar con el ejemplo, en cada pestaña.
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const inv = page.getByRole('dialog', {name: 'Investigar'});
  await expect(inv).toBeVisible();
  const load = inv.getByRole('button', {name: 'Cargar ejemplo interactivo'});
  if (await load.isVisible().catch(() => false)) await load.click();
  await expect(inv.locator('svg.spatial-map').first()).toBeVisible();
  for (const tab of ['Explorar', 'Informe y grafo', 'Comparar', 'Preguntar', 'Mediciones', 'Datos']) {
    await openTab(page, tab);
    await check(`Investigar · ${tab}`);
  }

  const warnings = reports.flatMap(r => r.warnings.map(w => `${r.screen}: ${w}`));
  if (warnings.length) await info.attach('avisos-hig.txt', {body: warnings.join('\n'), contentType: 'text/plain'});
  if (process.env.HUD_AVISOS) console.log(warnings.join('\n'));
  expect(summarize(reports), 'fallos de HUD').toBe('');
});
