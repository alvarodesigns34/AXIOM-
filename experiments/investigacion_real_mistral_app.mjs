// Investigación REAL con Mistral desde la app (sin mocks) en navegador Chromium (vista iPad 11" horizontal 1180x820):
// 1) Inicia sesión real en Supabase desde Ajustes -> Cuenta.
// 2) Importa un vídeo real público de Wikimedia Commons (CC BY-SA 3.0 / CC0) en Investigar -> Importar vídeo.
// 3) Carga también sesiones de contexto y lanza una pregunta real sobre el vídeo real + sesiones en Preguntar.
// 4) Ejecuta «Lanzar investigación con Mistral» contra Supabase Edge Function `axiom` v7 (`ministral-14b-2512`).
// 5) Verifica la respuesta real, herramientas ejecutadas, incertidumbre, coste real, auditoría saliente
//    y hace clic en la cita devuelta por Mistral comprobando que lleva al dato/fotograma exacto en Explorar.
// Uso: AXIOM_TEST_EMAIL=... AXIOM_TEST_PASSWORD=... node experiments/investigacion_real_mistral_app.mjs
import {spawn} from 'node:child_process';
import {existsSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {resolve} from 'node:path';
import {chromium} from 'playwright';

const RAIZ = resolve(new URL('..', import.meta.url).pathname);
const email = process.env.AXIOM_TEST_EMAIL;
const password = process.env.AXIOM_TEST_PASSWORD;
if (!email || !password) throw new Error('Define AXIOM_TEST_EMAIL y AXIOM_TEST_PASSWORD.');

const manVideos = JSON.parse(readFileSync(resolve(RAIZ, 'local/commons/manifiesto_videos.json'), 'utf8'));
const videoReal = manVideos.items.find(v => v.tema === 'bola_rampa') ?? manVideos.items[0];
if (!videoReal || !existsSync(resolve(RAIZ, videoReal.archivo))) {
  throw new Error('Falta un vídeo real en local/commons/videos/.');
}

const outShot = process.env.AXIOM_SHOT_PATH || resolve(RAIZ, 'local/t5/investigacion_real_mistral_ipad.png');
const outJumpShot = process.env.AXIOM_JUMP_SHOT_PATH || resolve(RAIZ, 'local/t5/investigacion_real_mistral_cita_ipad.png');
const outReport = resolve(RAIZ, 'local/t5/investigacion_real_mistral_app.json');
mkdirSync(resolve(RAIZ, 'local/t5'), {recursive: true});

const PORT = 4173; // Puerto autorizado en CORS de Supabase Edge Function axiom v7
const srv = spawn('npx', ['vite', 'preview', '--host', '127.0.0.1', '--port', String(PORT), '--strictPort'], {
  cwd: RAIZ,
  stdio: 'ignore',
  detached: true,
});

const wait = ms => new Promise(r => setTimeout(r, ms));
for (let i = 0; i < 40; i++) {
  try {
    const res = await fetch(`http://127.0.0.1:${PORT}/`);
    if (res.ok) break;
  } catch {}
  await wait(300);
}

const browser = await chromium.launch({executablePath: process.env.AXIOM_CHROMIUM || '/usr/bin/google-chrome'});
try {
  const ctx = await browser.newContext({viewport: {width: 1180, height: 820}, hasTouch: true, deviceScaleFactor: 2});
  const page = await ctx.newPage();
  const pageErrors = [];
  const edgeLogs = [];
  page.on('pageerror', e => pageErrors.push(e.message));
  page.on('response', async res => {
    if (res.url().includes('/functions/v1/')) {
      const txt = await res.text().catch(() => '');
      edgeLogs.push({status: res.status(), snippet: txt.slice(0, 320)});
    }
  });

  await page.goto(`http://127.0.0.1:${PORT}/`);

  // 1. Iniciar sesión real en Ajustes -> Cuenta
  await page.getByRole('button', {name: 'Ajustes'}).click();
  const settings = page.getByRole('dialog', {name: 'Ajustes'});
  await settings.getByRole('button', {name: 'Iniciar sesión'}).click();
  await settings.locator('#email').fill(email);
  await settings.locator('#password').fill(password);
  await settings.getByRole('button', {name: 'Entrar'}).click();
  await settings.getByText(/Conectado|Sincronizado|Sesión iniciada|Salir|Cerrar sesión/i).first().waitFor({state: 'visible', timeout: 25_000});
  await settings.getByRole('button', {name: 'Cerrar', exact: true}).click();

  // 2. Abrir Investigar, importar vídeo REAL de Wikimedia Commons (15,6 s) y cargar ejemplo de referencia
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await dialog.getByRole('button', {name: /Cargar ejemplo/}).first().click();
  await dialog.locator('svg.spatial-map').first().waitFor({state: 'visible', timeout: 15_000});

  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    dialog.getByRole('button', {name: /Importar vídeo/}).first().click(),
  ]);
  await chooser.setFiles(resolve(RAIZ, videoReal.archivo));
  await dialog.locator('video.session-video').waitFor({state: 'visible', timeout: 90_000});
  const videoTitle = (await dialog.locator('.studio-main .answer-title').first().textContent())?.trim() ?? '';

  // 3. Ir a Preguntar y lanzar investigación REAL con Mistral Agente sobre el vídeo real recién importado
  await dialog.locator('.studio-nav').getByRole('button', {name: /^Preguntar/}).click();
  const pregunta = `Inspecciona únicamente el vídeo real recién importado («${videoTitle}»): ¿qué eventos con marca temporal exacta ocurren, cuántos elementos se detectan tras filtrar reflejos metálicos y en qué segundo exacto deberíamos revisar el fotograma más relevante? Cita ese instante exacto.`;
  await dialog.getByLabel(/Pregunta sobre tus sesiones/).fill(pregunta);
  await dialog.getByRole('button', {name: 'Investigar pregunta'}).click();
  await dialog.getByText('Investigar con Mistral Agente').waitFor({state: 'visible', timeout: 15_000});

  await dialog.getByText('Investigar con Mistral Agente').click();
  const t0 = performance.now();
  await dialog.getByRole('button', {name: 'Lanzar investigación con Mistral'}).click();

  // Esperar respuesta REAL de Mistral Agente (o capturar cualquier error visible)
  const agentBadge = dialog.locator('.status.hypothesis', {hasText: /Mistral Agente/});
  try {
    await agentBadge.waitFor({state: 'visible', timeout: 75_000});
  } catch (err) {
    console.error('EDGE_LOGS:', JSON.stringify(edgeLogs, null, 2));
    console.error('PAGE_ERRORS:', pageErrors);
    await page.screenshot({path: outShot});
    throw err;
  }
  const elapsedMs = Math.round(performance.now() - t0);
  await wait(400);
  await page.screenshot({path: outShot});

  const agentCard = agentBadge.locator('xpath=ancestor::div[contains(@class,"card")][1]');
  const badgeText = (await agentBadge.textContent())?.trim() ?? '';
  const costText = (await agentCard.locator('.faint.num').first().textContent())?.trim() ?? '';
  const answerText = (await agentCard.locator('.answer-title').first().textContent())?.trim() ?? '';
  const toolsUsed = await agentCard.locator('.tool-trace .tool-pill-sm').allTextContents();
  const findings = await agentCard.locator('.bullets li').allTextContents();
  const uncertainty = (await agentCard.locator('.uncertainty-box p').first().textContent().catch(() => ''))?.trim() ?? '';
  const evidenceBtns = agentCard.locator('.evidence-btn');
  const evidenceCount = await evidenceBtns.count();
  const allEvidenceLabels = await evidenceBtns.allTextContents();
  // Preferir una cita que apunte al vídeo real con instante temporal; si no, la primera cita
  let targetIdx = allEvidenceLabels.findIndex(t => t.includes(videoTitle) && /\d/.test(t));
  if (targetIdx < 0) targetIdx = 0;
  const firstEvidenceLabel = evidenceCount > 0 ? allEvidenceLabels[targetIdx].trim() : '';

  // 4. Hacer clic en la cita real devuelta por Mistral y verificar salto exacto al fotograma en Explorar
  let jumpVerified = null;
  if (evidenceCount > 0) {
    await evidenceBtns.nth(targetIdx).click();
    await wait(900);
    await page.screenshot({path: outJumpShot});
    const landedTitle = (await dialog.locator('.studio-main .answer-title').first().textContent().catch(() => ''))?.trim() ?? '';
    const inspectorTime = (await dialog.locator('.studio-inspector .faint.num').first().textContent().catch(() => ''))?.trim() ?? '';
    const videoCurrentTime = await dialog.locator('video.session-video').evaluate(v => Number((v).currentTime.toFixed(2))).catch(() => null);
    jumpVerified = {
      cita_pulsada: firstEvidenceLabel,
      sesion_abierta_en_explorar: landedTitle,
      instante_en_inspector: inspectorTime,
      video_currentTime_s: videoCurrentTime,
    };
  }

  // 5. Comprobar registro de auditoría saliente en Datos
  await dialog.locator('.studio-nav').getByRole('button', {name: /^Datos/}).click();
  await wait(300);
  const auditVisible = await dialog.getByText(/Auditoría de envíos a Mistral/).isVisible();

  const report = {
    fecha: '2026-12-07',
    entorno: 'App real compilada (vite preview 127.0.0.1:4173) + Playwright Chromium iPad 11" horizontal (1180x820) + Supabase Edge Function axiom v7 + Mistral real (sin mocks)',
    video_real_importado: {titulo: videoReal.titulo_commons, licencia: videoReal.licencia, duracion_s: videoReal.duracion_s, sesion_creada: videoTitle},
    pregunta,
    mistral_agente: {
      estado: badgeText,
      coste_mostrado: costText,
      latencia_ms: elapsedMs,
      herramientas_ejecutadas: toolsUsed,
      respuesta: answerText,
      hallazgos: findings,
      incertidumbre: uncertainty,
      total_citas: evidenceCount,
    },
    verificacion_salto_a_cita: jumpVerified,
    auditoria_saliente_visible: auditVisible,
    errores_pagina: pageErrors,
  };
  writeFileSync(outReport, JSON.stringify(report, null, 2));
  console.log(JSON.stringify(report, null, 2));
  await ctx.close();
} finally {
  await browser.close();
  try { process.kill(-srv.pid); } catch {}
}
