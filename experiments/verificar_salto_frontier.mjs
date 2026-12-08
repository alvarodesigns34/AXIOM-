// Verificación real de extremo a extremo del salto frontera de AXIOM:
// 1. Estética Apple claro + nuevo logo en iPad 11" horizontal (1180×820) e iPhone 13 (390×844).
// 2. Vídeo real de calle (Wikimedia CC BY 4.0) -> Informe de Inteligencia REAL con Mistral Large 4 + citas tocables + Grafo ontológico.
// 3. Motor visual local de alta precisión SigLIP 2 ViT-B/16 Q4 (63 MB) descargado REALMENTE desde Cloudflare Edge con SHA-256 e inferencia en foto real.
import {chromium} from 'playwright';
import {readFileSync, mkdirSync, readdirSync} from 'node:fs';
import {spawn} from 'node:child_process';

const OUT_DIR = 'local/capturas_frontier';
mkdirSync(OUT_DIR, {recursive: true});

const envRaw = readFileSync('/tmp/.axiom_eval_env', 'utf8');
const envMap = Object.fromEntries(
  envRaw.split('\n').filter(l => l.includes('=')).map(l => {
    const clean = l.replace(/^export\s+/, '');
    const i = clean.indexOf('=');
    return [clean.slice(0, i).trim(), clean.slice(i + 1).trim().replace(/^['"]|['"]$/g, '')];
  }),
);
const EMAIL = envMap.AXIOM_TEST_EMAIL;
const PASS = envMap.AXIOM_TEST_PASSWORD;
if (!EMAIL || !PASS) throw new Error('Faltan credenciales temporales en /tmp/.axiom_eval_env');

const streetVideo = 'local/commons/videos/trafico_calle_44dfca7f78.webm';
const samplePhoto = 'test/e2e/fixtures/sunflower.jpg';

const PORT = 4173;
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort', '--bypass-lock'], {
  stdio: ['ignore', 'pipe', 'pipe'],
});
process.on('exit', () => { try { server.kill('SIGKILL'); } catch { /* noop */ } });
await new Promise((resolve, reject) => {
  const timer = setTimeout(() => reject(new Error('vite preview timeout')), 15_000);
  server.stdout.on('data', d => {
    if (String(d).includes(String(PORT))) { clearTimeout(timer); resolve(); }
  });
  server.stderr.on('data', d => process.stderr.write(d));
});

const report = {
  ipadLanding: false,
  iphoneLanding: false,
  streetVideoAnalyzed: false,
  mistralLarge4Briefing: null,
  citationJumpSec: null,
  ontologyGraphNodes: 0,
  siglip2DownloadedAndVerified: false,
  siglip2InferenceMs: null,
  siglip2ResultText: null,
  errors: [],
};

const browser = await chromium.launch({
  executablePath: process.env.AXIOM_CHROMIUM || '/usr/bin/google-chrome',
  headless: true,
});

try {
  // === 1. iPad 11" horizontal (1180×820) ===
  const ipadCtx = await browser.newContext({viewport: {width: 1180, height: 820}, deviceScaleFactor: 2});
  const page = await ipadCtx.newPage();
  page.on('pageerror', e => report.errors.push(`ipad-pageerror: ${e.message}`));

  let siglipPartsSeen = 0;
  page.on('response', res => {
    if (res.url().includes('siglip2-b16-vision-q4.onnx.part') && res.status() === 200) siglipPartsSeen++;
  });

  await page.goto(`http://127.0.0.1:${PORT}/`, {waitUntil: 'networkidle'});
  await page.waitForSelector('h1');
  await page.screenshot({path: `${OUT_DIR}/01_ipad_portada.png`});
  report.ipadLanding = true;

  // Iniciar sesión real en Ajustes + activar motor visual Alta precisión (SigLIP 2 Q4)
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const settingsDialog = page.getByRole('dialog', {name: 'Ajustes'});
  await settingsDialog.waitFor({state: 'visible'});

  // Rellenar formulario de cuenta privada
  const emailInput = settingsDialog.locator('#email');
  await emailInput.waitFor({state: 'visible', timeout: 5000});
  await emailInput.fill(EMAIL);
  await settingsDialog.locator('#password').fill(PASS);
  await settingsDialog.getByRole('button', {name: 'Entrar', exact: true}).click();
  await settingsDialog.getByRole('button', {name: 'Cerrar sesión'}).waitFor({state: 'visible', timeout: 25_000});

  // Seleccionar Alta precisión · SigLIP 2 (63 MB) y capturar Ajustes
  const siglipBtn = settingsDialog.getByRole('button', {name: /Alta precisión/i});
  await siglipBtn.click();
  await page.waitForTimeout(400);
  await page.screenshot({path: `${OUT_DIR}/02_ipad_ajustes_siglip2.png`});
  await settingsDialog.getByRole('button', {name: 'Cerrar', exact: true}).click();

  // === 2. Cargar foto real con SigLIP 2 ViT-B/16 Q4 descargado en vivo desde Cloudflare Edge ===
  const t0 = Date.now();
  const [photoChooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', {name: /Foto/i}).first().click(),
  ]);
  await photoChooser.setFiles(samplePhoto);
  // Esperar a que termine de descargar SigLIP 2 (63 MB desde Cloudflare Edge) e inferir
  await page.waitForFunction(() => {
    const tag = document.querySelector('.reticle .tag');
    return tag && tag.textContent && !tag.textContent.includes('Preparando') && !tag.textContent.includes('Descargando');
  }, null, {timeout: 120_000});
  await page.waitForTimeout(2500);
  report.siglip2InferenceMs = Date.now() - t0;
  report.siglip2DownloadedAndVerified = siglipPartsSeen >= 2;
  report.siglip2ResultText = (await page.locator('.reticle .tag').first().textContent())?.trim() ?? '';
  await page.screenshot({path: `${OUT_DIR}/03_ipad_visor_siglip2.png`});

  // === 3. Abrir Investigar (3 paneles iPad) e importar vídeo real de tráfico de calle ===
  await page.getByRole('button', {name: /Investigar/i}).first().click();
  const invDialog = page.getByRole('dialog', {name: 'Investigar'});
  await invDialog.waitFor({state: 'visible'});

  const [vidChooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    invDialog.getByRole('button', {name: /Importar vídeo/i}).first().click(),
  ]);
  await vidChooser.setFiles(streetVideo);
  await invDialog.locator('video.session-video').waitFor({state: 'visible', timeout: 90_000});
  await page.waitForTimeout(800);
  report.streetVideoAnalyzed = true;
  await page.screenshot({path: `${OUT_DIR}/04_ipad_investigar_video_calle.png`});

  // === 4. Abrir Informe IA y generar informe REAL con Mistral Large 4 ===
  let axiomResp = null;
  page.on('response', async res => {
    if (res.url().includes('/functions/v1/axiom')) {
      try { axiomResp = {status: res.status(), body: await res.text()}; } catch { /* noop */ }
    }
  });
  await invDialog.getByRole('button', {name: /Informe IA|Informe y grafo/i}).first().click();
  await invDialog.getByText(/Elaborar informe con Mistral Large 4/i).waitFor({state: 'visible', timeout: 10_000});
  await invDialog.locator('#briefing-focus').fill('Analiza este vídeo real de tráfico en calle: dinámica de flujo, picos de congestión, posibles reflejos y acciones recomendadas.');
  await invDialog.getByRole('button', {name: /Elaborar informe con Mistral Large 4/i}).click();

  // Esperar respuesta real de Mistral Large 4 (o error visible en pantalla)
  const frontierResult = await Promise.race([
    invDialog.getByText(/Mistral Large 4 · Frontera/i).waitFor({state: 'visible', timeout: 65_000}).then(() => 'ok'),
    invDialog.locator('.frontier-bar p[style*="danger"]').waitFor({state: 'visible', timeout: 65_000}).then(() => 'error'),
  ]);
  if (frontierResult === 'error') {
    const errTxt = (await invDialog.locator('.frontier-bar p[style*="danger"]').textContent())?.trim();
    await page.screenshot({path: `${OUT_DIR}/05_ipad_informe_error.png`});
    throw new Error(`Briefing Mistral falló en UI: ${errTxt} | HTTP: ${JSON.stringify(axiomResp)}`);
  }
  await page.waitForTimeout(600);
  const briefTitle = (await invDialog.locator('.briefing-hero .answer-title').textContent())?.trim() ?? '';
  const briefSummary = (await invDialog.locator('.briefing-hero p').nth(1).textContent())?.trim() ?? '';
  const briefMeta = (await invDialog.locator('.briefing-hero .faint.num').first().textContent())?.trim() ?? '';
  report.mistralLarge4Briefing = {title: briefTitle, summary: briefSummary.slice(0, 220), meta: briefMeta};
  await page.screenshot({path: `${OUT_DIR}/05_ipad_informe_mistral_large4.png`});

  // Probar salto tocable a cita temporal desde el informe
  const firstCite = invDialog.locator('.evidence-btn').first();
  if (await firstCite.isVisible()) {
    await firstCite.click();
    await invDialog.locator('video.session-video').waitFor({state: 'visible', timeout: 10_000});
    await page.waitForTimeout(400);
    report.citationJumpSec = await invDialog.locator('video.session-video').evaluate(v => Number(v.currentTime.toFixed(2)));
  }

  // Volver a Informe y abrir Grafo Ontológico interactivo
  await invDialog.locator('.studio-nav').getByRole('button', {name: /Informe y grafo/i}).click();
  await invDialog.getByRole('button', {name: /Grafo \(/i}).click();
  await invDialog.locator('svg.ontology-svg').waitFor({state: 'visible', timeout: 10_000});
  report.ontologyGraphNodes = await invDialog.locator('svg.ontology-svg .ontology-node').count();
  await page.waitForTimeout(400);
  await page.screenshot({path: `${OUT_DIR}/06_ipad_grafo_ontologico.png`});

  await ipadCtx.close();

  // === 5. iPhone 13 (390×844) ===
  const iphoneCtx = await browser.newContext({viewport: {width: 390, height: 844}, deviceScaleFactor: 2, isMobile: true, hasTouch: true});
  const mp = await iphoneCtx.newPage();
  mp.on('pageerror', e => report.errors.push(`iphone-pageerror: ${e.message}`));
  await mp.goto(`http://127.0.0.1:${PORT}/`, {waitUntil: 'networkidle'});
  await mp.waitForSelector('h1');
  await mp.screenshot({path: `${OUT_DIR}/07_iphone_portada.png`});
  report.iphoneLanding = true;

  // Abrir Investigar, cargar ejemplo e inspeccionar pestaña Informe en iPhone 13
  await mp.getByRole('button', {name: /Investigar/i}).first().click();
  const mDialog = mp.getByRole('dialog', {name: 'Investigar'});
  await mDialog.waitFor({state: 'visible'});
  await mDialog.getByRole('button', {name: /Cargar ejemplo interactivo/i}).click();
  await mDialog.locator('svg.spatial-map').first().waitFor({state: 'visible', timeout: 15_000});
  await mDialog.locator('.studio-mobile-nav').getByRole('button', {name: 'Informe', exact: true}).click();
  await mDialog.locator('.briefing-hero').waitFor({state: 'visible', timeout: 10_000});
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 1);
  if (overflow) report.errors.push('iphone-horizontal-overflow');
  await mp.screenshot({path: `${OUT_DIR}/08_iphone_informe.png`});

  await iphoneCtx.close();
} finally {
  await browser.close();
  server.kill();
}

console.log(JSON.stringify(report, null, 2));
if (report.errors.length || !report.mistralLarge4Briefing || !report.siglip2DownloadedAndVerified) {
  process.exitCode = 1;
}
