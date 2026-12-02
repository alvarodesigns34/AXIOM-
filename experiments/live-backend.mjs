// Verificación contra la infraestructura REAL (Supabase + Mistral). No es una prueba simulada.
// Uso: AXIOM_TEST_EMAIL=... AXIOM_TEST_PASSWORD=... node experiments/live-backend.mjs <status|identify|chat|concurrency> [imagen.jpg]
import {readFile} from 'node:fs/promises';

const config = JSON.parse(await readFile(new URL('../src/cloud-config.json', import.meta.url), 'utf8'));
const [action = 'status', imagePath] = process.argv.slice(2);
const email = process.env.AXIOM_TEST_EMAIL;
const password = process.env.AXIOM_TEST_PASSWORD;
if (!email || !password) throw Error('Define AXIOM_TEST_EMAIL y AXIOM_TEST_PASSWORD.');

const login = await fetch(config.url + '/auth/v1/token?grant_type=password', {
  method: 'POST', headers: {apikey: config.publishableKey, 'Content-Type': 'application/json'},
  body: JSON.stringify({email, password})
});
const session = await login.json();
if (!login.ok) throw Error('Inicio de sesión: ' + JSON.stringify(session));

const call = async body => {
  const started = performance.now();
  const response = await fetch(config.url + '/functions/v1/' + config.function, {
    method: 'POST', headers: {apikey: config.publishableKey, authorization: 'Bearer ' + session.access_token,
      'Content-Type': 'application/json', origin: 'https://alvarodesigns34.github.io'},
    body: JSON.stringify(body)
  });
  return {status: response.status, ms: Math.round(performance.now() - started), body: await response.json()};
};

const image = imagePath ? 'data:image/jpeg;base64,' + (await readFile(imagePath)).toString('base64') : null;
if (action === 'status') console.log(JSON.stringify(await call({action: 'status', verify: true}), null, 2));
if (action === 'identify') {
  console.log(JSON.stringify(await call({action: 'analyze', mode: 'identify', consent: true, image,
    question: '¿Qué objeto es? Identifícalo con la mayor precisión justificable.',
    context: {detector: [], memoria: 'sin coincidencias'}}), null, 2));
}
if (action === 'chat') {
  console.log(JSON.stringify(await call({action: 'analyze', mode: 'chat', consent: true,
    question: process.env.AXIOM_QUESTION ?? '¿Para qué sirve normalmente?',
    history: JSON.parse(process.env.AXIOM_HISTORY ?? '[]')}), null, 2));
}
if (action === 'concurrency') {
  // Mismo contenido enviado dos veces a la vez: solo una llamada cobrable; la otra queda en curso o en caché.
  const body = {action: 'analyze', mode: 'identify', consent: true, image, question: 'Prueba de concurrencia: ¿qué objeto es?'};
  const results = await Promise.all([call(body), call(body), call(body)]);
  console.log(JSON.stringify(results.map(result => ({status: result.status, cached: result.body.cached, cost: result.body.cost,
    error: result.body.error})), null, 2));
}
