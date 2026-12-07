// Auditoría de escenas completas, sombras y latencia real en Chromium y WebKit (sin tocar conjuntos sellados).
// Uso: node experiments/escena_completa.mjs [url_base]
import {chromium, webkit, devices} from 'playwright';
import {mkdirSync, writeFileSync} from 'node:fs';

const baseUrl = process.argv[2] ?? 'http://127.0.0.1:3101/';
const outDir = '/tmp/axiom-escena-completa';
mkdirSync(outDir, {recursive: true});

async function runEngine(name, launcher, opts = {}) {
  const browser = await launcher.launch(opts);
  const ctx = await browser.newContext({...devices['iPhone 13']});
  const page = await ctx.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.goto(baseUrl, {waitUntil: 'domcontentloaded'});

  const synthetic = await page.evaluate(() => {
    const mk = fn => {
      const c = document.createElement('canvas');
      c.width = 480; c.height = 640;
      fn(c.getContext('2d'), 480, 640);
      return c.toDataURL('image/png').split(',')[1];
    };
    return {
      sombra_diagonal: mk((g, w, h) => {
        const gr = g.createLinearGradient(0, 0, w, h);
        gr.addColorStop(0, '#55524d'); gr.addColorStop(0.55, '#3b3834'); gr.addColorStop(1, '#151413');
        g.fillStyle = gr; g.fillRect(0, 0, w, h);
        g.fillStyle = 'rgba(10,10,12,0.75)'; g.beginPath(); g.ellipse(240, 340, 110, 75, 0.3, 0, Math.PI * 2); g.fill();
      }),
      sombra_suave: mk((g, w, h) => {
        g.fillStyle = '#c8c2b8'; g.fillRect(0, 0, w, h);
        const rg = g.createRadialGradient(230, 320, 20, 240, 330, 150);
        rg.addColorStop(0, '#2a2826'); rg.addColorStop(0.6, '#5c5852'); rg.addColorStop(1, '#c8c2b8');
        g.fillStyle = rg; g.fillRect(0, 0, w, h);
      }),
      pared_oscura: mk((g, w, h) => { g.fillStyle = '#1e1d1b'; g.fillRect(0, 0, w, h); }),
    };
  });
  for (const [k, b64] of Object.entries(synthetic)) writeFileSync(`${outDir}/${k}.png`, Buffer.from(b64, 'base64'));

  // Calentamiento: carga el extractor T4 con la primera foto y espera a que esté listo en Ajustes.
  const tLoad0 = Date.now();
  await page.locator('input[type=file][accept="image/*"]').setInputFiles('test/e2e/fixtures/core50/s1-o41.png');
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const sheet = page.getByRole('dialog', {name: 'Ajustes'});
  await sheet.getByText('90 categorías · t4-cabeza-v2 2.0.0').waitFor({timeout: 60_000});
  const t4LoadMs = Date.now() - tLoad0;
  await sheet.getByRole('button', {name: 'Cerrar'}).click();

  const casos = [
    ['sombra_diagonal', `${outDir}/sombra_diagonal.png`, true],
    ['sombra_suave', `${outDir}/sombra_suave.png`, true],
    ['pared_oscura', `${outDir}/pared_oscura.png`, true],
    ['taza_s2', 'test/e2e/fixtures/core50/s2-o41.png', false],
    ['escena_dos_objetos', 'test/e2e/fixtures/scene-two-objects.png', false],
    ['etiqueta_texto', 'test/e2e/fixtures/label.png', false],
    ['girasol', 'test/e2e/fixtures/sunflower.jpg', false],
  ];

  const rows = [];
  for (const [id, file, isShadow] of casos) {
    const t0 = Date.now();
    await page.locator('input[type=file][accept="image/*"]').setInputFiles(file);
    await page.waitForTimeout(2200);
    const tag = ((await page.locator('.reticle .tag').textContent({timeout: 200}).catch(() => '')) ?? '').trim();
    const boxes = await page.locator('svg.overlay text.box-label').allTextContents().catch(() => []);
    rows.push({id, isShadow, tag, boxes, wallMs: Date.now() - t0});
  }
  await browser.close();
  const shadowFP = rows.filter(r => r.isShadow && (r.tag !== '' || r.boxes.length > 0)).length;
  return {engine: name, t4LoadMs, shadowFalsePositives: shadowFP, errors, rows};
}

const results = [];
results.push(await runEngine('chromium-iphone', chromium, process.env.AXIOM_CHROMIUM ? {executablePath: process.env.AXIOM_CHROMIUM} : {}));
if (process.env.AXIOM_WEBKIT !== '0') {
  results.push(await runEngine('webkit-iphone', webkit));
}
console.log(JSON.stringify(results, null, 2));
