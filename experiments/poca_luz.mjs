// Experimento de poca luz: ¿el realce nocturno conserva lo que T4 reconoce de día?
// Uso: node experiments/poca_luz.mjs [url_base]   (con la app compilada y servida, p. ej. vite preview en :3101)
//
// Método (simulación, no medición física):
// - Imágenes permitidas del repositorio: CORe50 s1-o41 y s2-o41 (sesiones no selladas), gato y girasol.
//   Se EXCLUYEN las sesiones selladas 3, 7, 10 y 11 de CORe50 y la escena compuesta con la sesión 7.
// - Cada imagen se oscurece en el navegador como una calle de noche: luz × {0,25; 0,14; 0,08}, tinte naranja de
//   farola de sodio (R 1,0 · G 0,78 · B 0,45), ruido gaussiano de sensor (σ = 5) y JPEG 0,8; 4 semillas por nivel.
// - Referencia: la etiqueta que da T4 a la imagen de día. Se compara la etiqueta nocturna con y sin realce.
// - Los parámetros del realce se fijaron antes de este experimento y no se ajustan con él.
import {chromium, devices} from 'playwright';
import {readFileSync, writeFileSync, mkdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';

const baseUrl = process.argv[2] ?? 'http://127.0.0.1:3101/';
const fixtures = new URL('../test/e2e/fixtures/', import.meta.url);
const IMAGES = ['core50/s1-o41.png', 'core50/s2-o41.png', 'cat.jpg', 'sunflower.jpg'];
const LEVELS = [0.25, 0.14, 0.08];
const SEEDS = [1, 2, 3, 4];

const browser = await chromium.launch();
const ctx = await browser.newContext({...devices['iPhone 13'], serviceWorkers: 'block'});
const page = await ctx.newPage();
await page.goto(baseUrl);
await page.getByRole('button', {name: 'Usar una foto'}).waitFor();

/** Carga una imagen (base64) en el visor, opcionalmente oscurecida, y devuelve la etiqueta estable. */
async function tagFor(b64, mime, night) {
  await page.evaluate(async ({b64, mime, night}) => {
    const img = new Image();
    img.src = `data:${mime};base64,${b64}`;
    await img.decode();
    const c = document.createElement('canvas');
    c.width = Math.max(256, img.naturalWidth); c.height = Math.max(256, img.naturalHeight);
    const g = c.getContext('2d');
    g.drawImage(img, 0, 0, c.width, c.height);
    if (night) {
      const d = g.getImageData(0, 0, c.width, c.height);
      let s = night.seed * 9973;
      const rand = () => { s = (s * 1103515245 + 12345) & 0x7fffffff; return s / 0x7fffffff; };
      const gauss = () => Math.sqrt(-2 * Math.log(rand() + 1e-9)) * Math.cos(2 * Math.PI * rand());
      const tint = [1, 0.78, 0.45];
      for (let i = 0; i < d.data.length; i += 4) {
        for (let k = 0; k < 3; k++) d.data[i + k] = d.data[i + k] * night.light * tint[k] + gauss() * 5;
      }
      g.putImageData(d, 0, 0);
    }
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.8));
    const file = new File([blob], 'prueba.jpg', {type: 'image/jpeg'});
    const input = document.querySelector('input[type=file][accept="image/*"]');
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    input.dispatchEvent(new Event('change', {bubbles: true}));
  }, {b64, mime, night});
  await page.locator('.reticle').waitFor();
  const tag = page.locator('.reticle .tag');
  let last = '', same = 0;
  for (let i = 0; i < 60 && same < 3; i++) {
    await page.waitForTimeout(350);
    const now = (await tag.textContent({timeout: 300}).catch(() => '')) ?? '';
    same = now === last ? same + 1 : 0;
    last = now;
  }
  // Se compara el objeto, no el grado de seguridad: «Parece taza», «¿taza?» y «taza» cuentan como la misma etiqueta.
  return last.replace(/[¿?›]/g, '').replace(/\s*(sugerencia|posible|seguro|probable)\s*$/i, '').replace(/^parece\s+/i, '').trim().toLowerCase();
}

async function setLowLight(on) {
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const sheet = page.getByRole('dialog', {name: 'Ajustes'});
  const box = sheet.getByRole('checkbox', {name: /Realce con poca luz/});
  if ((await box.isChecked()) !== on) await box.click();
  await sheet.getByRole('button', {name: 'Cerrar'}).click();
  await sheet.waitFor({state: 'hidden'});
}

const rows = [];
for (const name of IMAGES) {
  const b64 = readFileSync(new URL(name, fixtures)).toString('base64');
  const mime = name.endsWith('.png') ? 'image/png' : 'image/jpeg';
  await setLowLight(true);
  const day = await tagFor(b64, mime, null);
  for (const light of LEVELS) {
    for (const seed of SEEDS) {
      const result = {imagen: name, luz: light, semilla: seed, dia: day};
      for (const mode of ['sin', 'con']) {
        await setLowLight(mode === 'con');
        result[mode] = await tagFor(b64, mime, {light, seed});
      }
      rows.push(result);
      console.log(JSON.stringify(result));
    }
  }
}
await browser.close();

const usable = rows.filter(r => r.dia && !/no lo conozco/.test(r.dia));
const summary = {};
for (const mode of ['sin', 'con']) {
  const byLevel = {};
  for (const light of LEVELS) {
    const sub = usable.filter(r => r.luz === light);
    const hit = sub.filter(r => r[mode] === r.dia).length;
    const abst = sub.filter(r => !r[mode] || /no lo conozco/.test(r[mode])).length;
    byLevel[light] = {casos: sub.length, coincide_con_dia: hit, se_abstiene: abst, otra_etiqueta: sub.length - hit - abst};
  }
  const hit = usable.filter(r => r[mode] === r.dia).length;
  summary[mode] = {casos: usable.length, coincide_con_dia: hit, tasa: Number((hit / Math.max(1, usable.length)).toFixed(3)), por_nivel: byLevel};
}
const out = {
  experimento: 'poca_luz', fecha: new Date().toISOString().slice(0, 10), navegador: 'Chromium (Playwright, iPhone 13 emulado)',
  advertencia: 'Simulación sintética de noche sobre 4 imágenes permitidas; no sustituye a una medición física en iPhone 13 / iPad A16.',
  referencia: 'etiqueta T4 de la imagen de día', imagenes: IMAGES, niveles_luz: LEVELS, semillas: SEEDS, resumen: summary, filas: rows,
};
mkdirSync(fileURLToPath(new URL('./resultados/', import.meta.url)), {recursive: true});
writeFileSync(new URL('./resultados/poca-luz-v1.json', import.meta.url), JSON.stringify(out, null, 2) + '\n');
console.log(JSON.stringify(summary, null, 2));
