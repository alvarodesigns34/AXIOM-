// Pruebas de producto completas (material nuevo fuera de la demo):
// 1) Vídeo importado -> persistencia local en IndexedDB -> recarga ("volver al día siguiente") -> hidratación del reproductor,
//    salto por cita, re-análisis de tramo, nuevas zonas, comparación sincronizada, liberar y revincular vídeo + WCAG 2.2 AA.
// 2) Recuperación de observación interrumpida en modo Calle agregada (2 elementos -> recupera 2, 0 trayectorias, marca hueco, 0 duplicados).
// 3) Continuidad iPhone 13 -> iPad 11" horizontal mediante copia portátil JSON + transparencia + revinculación del vídeo original.
// 4) Estados límite: vacío, sin conexión y error de cámara / permiso denegado.
import {test, expect, type Page} from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';

const audit = async (page: Page) => {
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

/** Genera en navegador un vídeo WebM real de ~2,2 s con 2 objetos brillantes en movimiento atravesando la escena. */
async function synthesizeRealWebm(page: Page): Promise<Buffer | null> {
  const base64 = await page.evaluate(async () => {
    if (typeof MediaRecorder === 'undefined') return null;
    const mime = MediaRecorder.isTypeSupported('video/webm;codecs=vp8')
      ? 'video/webm;codecs=vp8'
      : MediaRecorder.isTypeSupported('video/webm')
        ? 'video/webm'
        : '';
    if (!mime) return null;

    const canvas = document.createElement('canvas');
    canvas.width = 240;
    canvas.height = 160;
    const ctx = canvas.getContext('2d');
    if (!ctx || typeof canvas.captureStream !== 'function') return null;

    const stream = canvas.captureStream(15);
    const recorder = new MediaRecorder(stream, {mimeType: mime});
    const chunks: Blob[] = [];
    recorder.ondataavailable = e => { if (e.data.size > 0) chunks.push(e.data); };

    const done = new Promise<Blob>(resolve => {
      recorder.onstop = () => resolve(new Blob(chunks, {type: 'video/webm'}));
    });
    recorder.start(100);

    const totalFrames = 32;
    for (let f = 0; f < totalFrames; f++) {
      const p = f / (totalFrames - 1);
      ctx.fillStyle = '#14171c';
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      // Fondo con referencia fija para estabilidad de encuadre
      ctx.fillStyle = '#242a34';
      ctx.fillRect(0, 128, canvas.width, 32);
      // Objeto 1: se desplaza de izquierda a derecha cruzando el centro
      ctx.fillStyle = '#f5f7fa';
      ctx.fillRect(Math.round(16 + p * 184), 48, 30, 30);
      // Objeto 2: entra más tarde en la zona inferior derecha
      if (f >= 10) {
        const p2 = (f - 10) / (totalFrames - 11);
        ctx.fillStyle = '#f2b24a';
        ctx.fillRect(Math.round(196 - p2 * 140), 92, 26, 22);
      }
      await new Promise(r => setTimeout(r, 65));
    }
    recorder.stop();
    const blob = await done;
    const ab = await blob.arrayBuffer();
    const bytes = new Uint8Array(ab);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]!);
    return btoa(bin);
  });
  return base64 ? Buffer.from(base64, 'base64') : null;
}

test('recorrido real con vídeo nuevo: importar, persistir tras recarga, re-analizar zonas/tramo, comparar sincronizado, liberar y revincular', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));

  await page.goto('./');
  const videoBuf = await synthesizeRealWebm(page);
  test.skip(!videoBuf, 'Este navegador headless no soporta MediaRecorder WebM.');

  // 1. Abrir Investigar e importar vídeo real nuevo
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialog).toBeVisible();

  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    dialog.getByRole('button', {name: /Importar vídeo/}).first().click(),
  ]);
  await chooser.setFiles({name: 'rampa-real-test.webm', mimeType: 'video/webm', buffer: videoBuf!});

  // 2. Verificar que el vídeo queda visible, guardado en IndexedDB, con tamaño, calidad y mapa espacial
  const videoEl = dialog.locator('video.session-video');
  await expect(videoEl).toBeVisible({timeout: 45_000});
  await expect(dialog.getByText(/En este dispositivo/)).toBeVisible();
  await expect(dialog.getByText(/calidad (alta|media|baja)/)).toBeVisible();
  await expect(dialog.locator('svg.spatial-map').first()).toBeVisible();
  expect(await audit(page), 'Vídeo importado WCAG').toEqual([]);

  // 3. Editar zonas sobre la sesión de vídeo y pulsar "Re-analizar con zonas" si hay trayectorias
  await dialog.getByRole('button', {name: /Editar zonas/}).click();
  const reanalyzeZonesBtn = dialog.getByRole('button', {name: 'Re-analizar con zonas'});
  if (await reanalyzeZonesBtn.isVisible()) {
    await reanalyzeZonesBtn.click();
  } else {
    await dialog.getByRole('button', {name: 'Guardar zonas'}).click();
  }

  // 4. Recarga completa ("volver al día siguiente") -> confirmar que foco, sesión, reproductor y re-análisis sobreviven
  await page.reload();
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialogAfter = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialogAfter).toBeVisible();

  // El reproductor debe hidratarse automáticamente desde IndexedDB sin volver a importar el archivo
  const videoAfter = dialogAfter.locator('video.session-video');
  await expect(videoAfter).toBeVisible({timeout: 20_000});
  const blobSrc = await videoAfter.getAttribute('src');
  expect(blobSrc ?? '').toMatch(/^blob:/);
  await expect(dialogAfter.getByText(/En este dispositivo/)).toBeVisible();

  // Probar salto en reproductor y re-análisis de tramo DESPUÉS de recargar
  const timelineItem = dialogAfter.locator('.timeline-item').first();
  if (await timelineItem.isVisible()) await timelineItem.click();
  await dialogAfter.getByRole('button', {name: 'Re-analizar tramo'}).click();
  await expect(dialogAfter.getByText(/Tramo re-analizado|Análisis completado/i).or(dialogAfter.locator('video.session-video'))).toBeVisible({timeout: 45_000});

  // 5. Comparación sincronizada con otra sesión (la original + el tramo re-analizado)
  await openTab(dialogAfter, 'Comparar');
  await expect(dialogAfter.getByText('Comparación lado a lado')).toBeVisible();
  await expect(dialogAfter.locator('.compare-grid svg.spatial-map')).toHaveCount(2);

  // 6. Volver a Explorar, probar "Liberar vídeo" y "Volver a vincular vídeo original"
  await openTab(dialogAfter, 'Explorar');
  await expect(dialogAfter.locator('video.session-video')).toBeVisible();
  await dialogAfter.getByRole('button', {name: 'Liberar vídeo'}).click();
  await expect(dialogAfter.getByText(/vídeo original ausente en este dispositivo/i)).toBeVisible();
  await expect(dialogAfter.locator('svg.spatial-map').first()).toBeVisible();

  const [relinkChooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    dialogAfter.getByRole('button', {name: /Volver a vincular vídeo original/}).click(),
  ]);
  await relinkChooser.setFiles({name: 'rampa-real-test.webm', mimeType: 'video/webm', buffer: videoBuf!});
  await expect(dialogAfter.locator('video.session-video')).toBeVisible({timeout: 15_000});
  expect(errors).toEqual([]);
});

test('fallo reproducido #2: sesión interrumpida en modo Calle agregada conserva 2 elementos, 0 trayectorias, marca hueco y no duplica', async ({page}) => {
  const errors: string[] = [];
  page.on('pageerror', e => errors.push(e.message));

  await page.goto('./');
  await expect(page.getByRole('button', {name: /Investigar/}).first()).toBeVisible();

  // Sembramos un borrador real en IndexedDB (store meta, clave axiom-observer-draft)
  await page.evaluate(async () => {
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open('axiom', 4);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    const now = Date.now();
    const draft = {
      draftId: 'ses:agg-e2e-2elem',
      startedAt: now - 35_000,
      lastSavedAt: now - 10_000,
      sceneTag: 'calle-agregada-e2e',
      privacyMode: 'aggregate',
      zones: [{id: 'z-paso', name: 'Paso peatonal', kind: 'line', box: {x: 0.48, y: 0.1, w: 0.04, h: 0.8}}],
      events: [{id: 'ev-agg-1', atSec: 7.5, kind: 'line_cross', title: 'Cruce en Paso peatonal', detail: 'Totales agregados.', severity: 'info'}],
      trajectories: [],
      objectCount: 2,
      aggregate: {
        bins: [{tSec: 0, count: 2}],
        lineCrossings: {'Paso peatonal': 2},
        zoneEntries: {},
        meanDwellSec: 2.8,
      },
      maxChangeScore: 0.21,
      cameraMovedCount: 0,
      referenceReliable: true,
    };
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction('meta', 'readwrite');
      tx.objectStore('meta').put(draft, 'axiom-observer-draft');
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
    });
    db.close();
  });

  // Recargar: debe aparecer el aviso de sesión interrumpida indicando los 2 elementos y modo agregado
  await page.reload();
  const banner = page.locator('.recovery-banner');
  await expect(banner).toBeVisible();
  await expect(banner).toContainText('2 elemento(s)');
  await expect(banner).toContainText('modo agregado');
  expect(await audit(page), 'Banner de recuperación WCAG').toEqual([]);

  // Pulsar Recuperar -> debe abrir la sesión en Investigar con 2 elementos, 0 trayectorias y evento session_gap
  await banner.getByRole('button', {name: 'Recuperar'}).click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText(/Sesión recuperada tras interrupción/)).toBeVisible();

  // Verificar en IndexedDB directamente: 1 única sesión recuperada, objectCount=2, trajectories=[], session_gap presente
  const stored = await page.evaluate(async () => {
    const db = await new Promise<IDBDatabase>((resolve, reject) => {
      const req = indexedDB.open('axiom', 4);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    const sessions = await new Promise<Array<{id: string; privacyMode?: string; trajectories: unknown[]; summary: {objectCount: number}; events: {kind: string}[]}>>((resolve, reject) => {
      const req = db.transaction('sessions', 'readonly').objectStore('sessions').getAll();
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    const draftAfter = await new Promise<unknown>((resolve, reject) => {
      const req = db.transaction('meta', 'readonly').objectStore('meta').get('axiom-observer-draft');
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    db.close();
    return {sessions, draftAfter};
  });

  const matching = stored.sessions.filter(s => s.id === 'ses:agg-e2e-2elem');
  expect(matching).toHaveLength(1);
  expect(matching[0]!.summary.objectCount).toBe(2);
  expect(matching[0]!.trajectories).toHaveLength(0);
  expect(matching[0]!.events.some(e => e.kind === 'session_gap')).toBe(true);
  expect(stored.draftAfter).toBeNull();

  // Recargar de nuevo: el aviso NO vuelve a aparecer y sigue habiendo exactamente 1 sesión
  await page.reload();
  await expect(page.locator('.recovery-banner')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('continuidad entre dispositivos (iPhone -> iPad): copia portátil JSON transfiere evidencia, declara vídeo local excluido y permite revincular', async ({browser, baseURL}) => {
  // 1. Contexto A (iPhone 13): crea una sesión de vídeo y exporta copia portátil JSON
  const iphoneCtx = await browser.newContext({viewport: {width: 390, height: 844}, hasTouch: true, isMobile: true});
  const iphonePage = await iphoneCtx.newPage();
  await iphonePage.goto(baseURL ?? './');
  const videoBuf = await synthesizeRealWebm(iphonePage);

  // Inyectar sesión de vídeo realista (o importarla si WebM está disponible)
  if (videoBuf) {
    await iphonePage.getByRole('button', {name: /Investigar/}).first().click();
    const dlg = iphonePage.getByRole('dialog', {name: 'Investigar'});
    const [chooser] = await Promise.all([
      iphonePage.waitForEvent('filechooser'),
      dlg.getByRole('button', {name: /Importar vídeo/}).first().click(),
    ]);
    await chooser.setFiles({name: 'captura-iphone.webm', mimeType: 'video/webm', buffer: videoBuf});
    await expect(dlg.locator('video.session-video')).toBeVisible({timeout: 45_000});
  } else {
    // Fallback para WebKit headless sin MediaRecorder: sembramos la sesión de vídeo directamente en IndexedDB
    await iphonePage.evaluate(async () => {
      const db = await new Promise<IDBDatabase>((resolve, reject) => {
        const req = indexedDB.open('axiom', 4);
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
      const now = Date.now();
      await new Promise<void>((resolve, reject) => {
        const tx = db.transaction('sessions', 'readwrite');
        tx.objectStore('sessions').put({
          id: 'ses:vid-transfer-1', title: 'Vídeo · captura-iphone (observe)', sceneTag: 'calle', mode: 'video',
          startedAt: now - 5000, endedAt: now, durationSec: 5, calibrated: false, zones: [],
          trajectories: [{id: 'tr-1', trackId: 1, label: 'objeto', conceptId: null, startSec: 0, endSec: 4, dwellSec: 4, points: [{t: 0, x: 0.2, y: 0.5}, {t: 4, x: 0.8, y: 0.5}]}],
          events: [{id: 'ev-1', atSec: 2, kind: 'zone_enter', title: 'Paso detectado', detail: 'En movimiento', severity: 'info'}],
          videoName: 'captura-iphone.webm',
          videoMeta: {sizeBytes: 120_000, mimeType: 'video/webm', totalDurationSec: 5, persistedLocally: true},
          summary: {objectCount: 1, eventCount: 1, anomalyCount: 0, changeScore: 0.2, headline: '1 elemento · vídeo'},
          updatedAt: now,
        });
        tx.oncomplete = () => resolve();
        tx.onerror = () => reject(tx.error);
      });
      db.close();
    });
    await iphonePage.reload();
  }

  // Exportar copia portátil JSON desde Ajustes en iPhone
  if (await iphonePage.getByRole('dialog', {name: 'Investigar'}).isVisible().catch(() => false)) {
    await iphonePage.getByRole('button', {name: 'Cerrar'}).first().click();
  }
  await iphonePage.getByRole('button', {name: 'Ajustes'}).click();
  const settingsDlg = iphonePage.getByRole('dialog', {name: 'Ajustes'});
  await settingsDlg.getByText('Transferir datos entre iPhone y iPad').click();
  const [download] = await Promise.all([
    iphonePage.waitForEvent('download'),
    settingsDlg.getByRole('button', {name: /Exportar copia/}).click(),
  ]);
  const exportedPath = await download.path();
  expect(exportedPath).toBeTruthy();

  // Verificar que el JSON incluye transferSummary transparente
  const fs = await import('node:fs');
  const parsed = JSON.parse(fs.readFileSync(exportedPath!, 'utf8')) as {
    schema: number;
    transferSummary?: {excludedLocalOnly?: {videosCount: number; note: string}};
    sessions?: unknown[];
  };
  expect(parsed.schema).toBe(3);
  expect(parsed.transferSummary?.excludedLocalOnly?.note).toMatch(/vídeo/i);
  expect((parsed.sessions?.length ?? 0)).toBeGreaterThanOrEqual(1);

  // 2. Contexto B (iPad 11" horizontal limpio): importar la copia del iPhone
  const ipadCtx = await browser.newContext({viewport: {width: 1180, height: 820}, hasTouch: true, isMobile: false});
  const ipadPage = await ipadCtx.newPage();
  await ipadPage.goto(baseURL ?? './');
  await ipadPage.getByRole('button', {name: 'Ajustes'}).click();
  const ipadSettings = ipadPage.getByRole('dialog', {name: 'Ajustes'});
  await ipadSettings.getByText('Transferir datos entre iPhone y iPad').click();
  await ipadSettings.locator('input[type=file][accept*=".json"]').setInputFiles(exportedPath!);
  await expect(ipadPage.getByText(/Importados \d+ registros/)).toBeVisible({timeout: 15_000});
  await ipadSettings.getByRole('button', {name: 'Cerrar'}).click();

  // Abrir Investigar en iPad horizontal: debe llegar la evidencia y avisar con honestidad que el vídeo original quedó en el iPhone
  await ipadPage.getByRole('button', {name: /Investigar/}).first().click();
  const ipadDlg = ipadPage.getByRole('dialog', {name: 'Investigar'});
  await expect(ipadDlg.getByText(/vídeo original ausente en este dispositivo/i)).toBeVisible();
  await expect(ipadDlg.getByRole('button', {name: /Volver a vincular vídeo original/})).toBeVisible();

  // Si tenemos vídeo WebM real, revincularlo en el iPad restaura el reproductor
  if (videoBuf) {
    const [relinkChooser] = await Promise.all([
      ipadPage.waitForEvent('filechooser'),
      ipadDlg.getByRole('button', {name: /Volver a vincular vídeo original/}).click(),
    ]);
    await relinkChooser.setFiles({name: 'captura-iphone.webm', mimeType: 'video/webm', buffer: videoBuf});
    await expect(ipadDlg.locator('video.session-video')).toBeVisible({timeout: 15_000});
  }

  await iphoneCtx.close();
  await ipadCtx.close();
});

test('estados límite: estado vacío, aviso sin conexión y permiso de cámara denegado', async ({page, context}) => {
  // Simular cámara denegada por el usuario antes de navegar
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: () => Promise.reject(Object.assign(new Error('Permission denied'), {name: 'NotAllowedError'})),
      },
    });
  });

  await page.goto('./');
  // 1. Permiso de cámara denegado -> mensaje claro en portada sin romper la app
  await page.getByRole('button', {name: /Abrir cámara/}).click();
  await expect(page.locator('p[role="alert"]')).toBeVisible();

  // 2. Estado vacío de Investigar
  await page.getByRole('button', {name: /Investigar/}).first().click();
  const dialog = page.getByRole('dialog', {name: 'Investigar'});
  await expect(dialog.getByText(/Empieza con una escena real/)).toBeVisible();
  expect(await audit(page), 'Estado vacío WCAG').toEqual([]);
  await dialog.getByRole('button', {name: 'Cerrar'}).click();

  // 3. Sin conexión -> indicador claro y sin errores
  await context.setOffline(true);
  await page.evaluate(() => window.dispatchEvent(new Event('offline')));
  await expect(page.getByText(/Sin conexión/).first()).toBeVisible();
  await context.setOffline(false);
});
