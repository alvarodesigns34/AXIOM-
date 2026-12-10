// Inventario visual de AXIOM: recorre todas las pantallas y estados principales y guarda capturas por dispositivo.
// EMULACIÓN: Chromium (Playwright) con viewport, escala y táctil de cada dispositivo. No es Safari ni hardware físico.
//
// Uso: node scripts/inventario-visual.mjs <url> <carpeta-salida> [video.y4m] [dispositivos separados por comas]
// La cámara se simula con --use-file-for-fake-video-capture (un vídeo y4m), o con el patrón de prueba de Chromium.
import {chromium, devices} from 'playwright';
import {mkdirSync, writeFileSync} from 'node:fs';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';

const [url = 'http://127.0.0.1:3102/AXIOM-/', out = 'salida/inventario', y4m, only] = process.argv.slice(2);
const fixture = n => fileURLToPath(new URL('../test/e2e/fixtures/' + n, import.meta.url));

const perfiles = {
  'iphone13': {...devices['iPhone 13']},
  'ipad11-horizontal': {viewport: {width: 1180, height: 820}, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
    userAgent: devices['iPad Pro 11 landscape']?.userAgent},
  'ipad11-vertical': {viewport: {width: 820, height: 1180}, deviceScaleFactor: 2, isMobile: true, hasTouch: true,
    userAgent: devices['iPad Pro 11']?.userAgent},
  'windows-1024': {viewport: {width: 1024, height: 768}, deviceScaleFactor: 1},
  'windows-1366': {viewport: {width: 1366, height: 768}, deviceScaleFactor: 1},
  'windows-1920': {viewport: {width: 1920, height: 1080}, deviceScaleFactor: 1},
};

const args = ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'];
if (y4m) args.push('--use-file-for-fake-video-capture=' + y4m);
const browser = await chromium.launch({args, executablePath: process.env.AXIOM_CHROMIUM || undefined});
const informe = [];

for (const [nombre, perfil] of Object.entries(perfiles)) {
  if (only && !only.split(',').includes(nombre)) continue;
  const dir = join(out, nombre);
  mkdirSync(dir, {recursive: true});
  const ctx = await browser.newContext({...perfil, locale: 'es-ES', permissions: ['camera']});
  const page = await ctx.newPage();
  const errores = [];
  page.on('pageerror', e => errores.push(String(e.message).slice(0, 200)));
  page.on('console', m => { if (m.type() === 'error') errores.push(m.text().slice(0, 200)); });
  let n = 0;
  const pasos = [];

  /** Captura con nombre numerado; si la hoja tiene más contenido, captura también el final. */
  async function foto(etiqueta, {desplazar = true} = {}) {
    await page.waitForTimeout(450);
    const base = String(++n).padStart(2, '0') + '-' + etiqueta;
    await page.screenshot({path: join(dir, base + '.png')});
    const desbordaX = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
    const extra = desplazar ? await page.evaluate(() => {
      const b = [...document.querySelectorAll('.sheet .body, .studio-main, .home')].find(e => e.scrollHeight > e.clientHeight + 40);
      if (!b) return false;
      b.scrollTop = b.scrollHeight; return true;
    }) : false;
    if (extra) {
      await page.waitForTimeout(300);
      await page.screenshot({path: join(dir, base + '-final.png')});
      await page.evaluate(() => document.querySelectorAll('.sheet .body, .studio-main, .home').forEach(e => { e.scrollTop = 0; }));
    }
    pasos.push({captura: base, desbordamientoHorizontal: desbordaX, desplazable: extra});
  }
  async function paso(etiqueta, fn) {
    try { await fn(); } catch (e) { pasos.push({captura: etiqueta, error: String(e.message).split('\n')[0].slice(0, 220)}); }
  }
  const cerrar = async () => {
    const b = page.getByRole('button', {name: 'Cerrar'}).first();
    if (await b.isVisible().catch(() => false)) await b.click();
    await page.waitForTimeout(250);
  };
  const dialogo = nombre => page.getByRole('dialog', {name: nombre});
  async function pestana(nombre) {
    const d = dialogo('Investigar');
    const ancha = d.locator('.studio-nav').getByRole('button', {name: new RegExp('^' + nombre)});
    if (await ancha.isVisible().catch(() => false)) await ancha.click();
    else await d.locator('.studio-mobile-nav').getByRole('button', {name: nombre, exact: true}).click();
  }

  await page.goto(url);
  await page.waitForLoadState('networkidle').catch(() => {});
  await paso('inicio-vacio', () => foto('inicio-vacio'));
  await paso('ajustes', async () => { await page.getByRole('button', {name: 'Ajustes'}).first().click(); await foto('ajustes'); await cerrar(); });
  await paso('investigar-vacio', async () => { await page.getByRole('button', {name: /^Investigar/}).first().click(); await foto('investigar-vacio'); });
  await paso('investigar-ejemplo', async () => {
    await dialogo('Investigar').getByRole('button', {name: /Cargar ejemplo/}).first().click();
    await page.waitForTimeout(1500);
    for (const t of ['Explorar', 'Informe', 'Comparar', 'Preguntar', 'Mediciones', 'Datos']) {
      await paso('investigar-' + t, async () => { await pestana(t); await page.waitForTimeout(700); await foto('investigar-' + t.toLowerCase()); });
    }
    await cerrar();
  });
  await paso('inicio-con-datos', () => foto('inicio-con-datos'));
  await paso('memoria', async () => { await page.getByRole('button', {name: /^Ver$/}).first().click(); await foto('memoria'); await cerrar(); });
  await paso('evolucion', async () => { await page.getByRole('button', {name: /Evolución/}).first().click(); await foto('evolucion'); await cerrar(); });

  // Foto: identificar, foco, enseñar, preguntar, escena.
  await paso('foto', async () => {
    await page.locator('input[type=file][accept="image/*"]').setInputFiles(fixture('cat.jpg'));
    await page.locator('.reticle').waitFor({timeout: 30_000});
    await page.waitForTimeout(6000);
    await foto('foto-identificar', {desplazar: false});
  });
  await paso('foco', async () => { await page.locator('.reticle .tag').click({timeout: 5000}); await foto('foto-foco'); await cerrar(); });
  await paso('ensenar', async () => { await page.getByRole('button', {name: 'Enseñar lo que hay en el visor'}).click(); await foto('ensenar'); await cerrar(); });
  await paso('asistente', async () => { await page.getByRole('button', {name: /^Preguntar/}).first().click(); await foto('preguntar-asistente'); await cerrar(); });
  await paso('escena', async () => { await page.getByRole('button', {name: 'Escena'}).click(); await page.waitForTimeout(1500); await foto('escena'); await cerrar(); });

  // Cámara simulada: identificar, grabar, grabando, medir.
  await paso('camara', async () => {
    await page.getByRole('button', {name: 'Volver al inicio'}).click();
    await page.getByRole('button', {name: /Abrir cámara/}).click();
    await page.locator('video').waitFor({state: 'visible', timeout: 15_000});
    await page.waitForTimeout(4000);
    await foto('camara-identificar', {desplazar: false});
  });
  await paso('camara-grabar', async () => { await page.getByRole('button', {name: 'Grabar', exact: true}).click(); await foto('camara-modo-grabar', {desplazar: false}); });
  await paso('grabando', async () => {
    await page.getByRole('button', {name: 'Iniciar grabación'}).click();
    await page.waitForTimeout(6000);
    await foto('camara-grabando', {desplazar: false});
    await page.getByRole('button', {name: 'Detener grabación y analizar'}).click();
    await page.waitForTimeout(5000);
    await foto('tras-grabar-informe');
    await cerrar();
  });
  await paso('medir', async () => {
    await page.getByRole('button', {name: 'Identificar'}).click().catch(() => {});
    await page.getByRole('button', {name: 'Medir movimiento'}).click();
    await foto('medir');
    await cerrar();
  });
  await paso('sin-conexion', async () => {
    await page.getByRole('button', {name: 'Volver al inicio'}).click().catch(() => {});
    await ctx.setOffline(true);
    await page.evaluate(() => dispatchEvent(new Event('offline')));
    await foto('inicio-sin-conexion', {desplazar: false});
    await ctx.setOffline(false);
  });
  informe.push({dispositivo: nombre, viewport: perfil.viewport, escala: perfil.deviceScaleFactor, pasos, errores: [...new Set(errores)].slice(0, 20)});
  await ctx.close();

  // Cámara denegada en un contexto aparte.
  const ctx2 = await browser.newContext({...perfil, locale: 'es-ES', permissions: []});
  const p2 = await ctx2.newPage();
  await p2.addInitScript(() => { navigator.mediaDevices.getUserMedia = () => Promise.reject(new DOMException('Permiso denegado', 'NotAllowedError')); });
  await p2.goto(url);
  await p2.getByRole('button', {name: /Abrir cámara/}).click().catch(() => {});
  await p2.waitForTimeout(1200);
  await p2.screenshot({path: join(dir, String(++n).padStart(2, '0') + '-camara-denegada.png')});
  await ctx2.close();
  console.log(nombre, pasos.filter(p => p.error).length, 'errores de paso');
}
await browser.close();
writeFileSync(join(out, 'informe.json'), JSON.stringify({emulacion: 'Chromium Playwright; no Safari ni hardware físico', fecha: new Date().toISOString(), informe}, null, 2));
