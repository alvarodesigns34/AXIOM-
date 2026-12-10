// Graba 20 s con la cámara simulada fija sobre una imagen (y4m) y cuenta los eventos por tipo. EMULACIÓN (Chromium).
// Uso: node experiments/eventos/escena-quieta.mjs <video.y4m>   (vista previa de la build en 127.0.0.1:3102)
import {chromium, devices} from 'playwright';
const y4m = process.argv[2];
const b = await chromium.launch({executablePath: '/usr/bin/google-chrome', args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream', '--use-file-for-fake-video-capture=' + y4m]});
const p = await (await b.newContext({...devices['iPhone 13'], permissions: ['camera']})).newPage();
await p.goto('http://127.0.0.1:3102/');
await p.getByRole('button', {name: /Abrir cámara/}).click();
await p.waitForTimeout(4000);
await p.getByRole('button', {name: 'Grabar', exact: true}).click();
await p.getByRole('button', {name: 'Iniciar grabación'}).click();
await p.waitForTimeout(20000);
await p.getByRole('button', {name: 'Detener grabación y analizar'}).click();
await p.waitForTimeout(4000);
const kinds = await p.evaluate(() => new Promise(res => { const r = indexedDB.open('axiom'); r.onsuccess = () => { const db = r.result; const names = [...db.objectStoreNames]; const st = names.find(n => /session/i.test(n)); const tx = db.transaction(st).objectStore(st).getAll(); tx.onsuccess = () => res({names, sessions: tx.result.map(s => ({d: s.durationSec, kinds: s.events.reduce((m, e) => (m[e.kind] = (m[e.kind] || 0) + 1, m), {}), objs: s.summary?.objectCount, tr: s.trajectories?.length}))}); }; }));
console.log(JSON.stringify(kinds));
await b.close();
