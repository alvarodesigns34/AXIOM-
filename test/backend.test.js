// Pruebas del backend 1.0 con PostgreSQL embebido (PGlite) y un handler con dependencias simuladas.
// Son pruebas de lógica: la verificación contra el servidor real está en experiments/live-backend.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile, readdir} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {PGlite} from '@electric-sql/pglite';
import {buildMessages, createHandler, jpegInfo, parseAnalyze, validateAnswer, chooseModel} from '../supabase/functions/axiom/handler.js';

const a = '11111111-1111-4111-8111-111111111111';
const b = '22222222-2222-4222-8222-222222222222';
// Todas las migraciones, en orden, como en el servidor.
const migrations = new URL('../supabase/migrations/', import.meta.url);
const sql = (await Promise.all((await readdir(migrations)).filter(f => f.endsWith('.sql')).sort().map(f => readFile(new URL(f, migrations), 'utf8')))).join('\n');
const op = () => crypto.randomUUID();

async function database() {
  const db = new PGlite();
  await db.exec(`create role anon; create role authenticated; create role service_role bypassrls;
    create schema auth; grant usage on schema auth to authenticated;
    create table auth.users(id uuid primary key, email text, email_confirmed_at timestamptz);
    create function auth.uid() returns uuid language sql stable as
    $$ select nullif(current_setting('request.jwt.claim.sub',true),'')::uuid $$;`);
  await db.exec(sql);
  await db.exec(`insert into axiom_private.config values ('owner_email','"dueno@example.com"') on conflict (key) do update set value = excluded.value;
    update axiom_private.config set value='true' where key='mistral_enabled';`);
  return db;
}

test('solo el correo del propietario verificado obtiene una fila de miembro', async t => {
  const db = await database();
  t.after(() => db.close());
  await db.query("insert into auth.users values ($1,'DUENO@example.com',null),($2,'otro@example.com',now())", [a, b]);
  assert.equal((await db.query('select * from public.axiom_members')).rows.length, 0);
  await db.query('update auth.users set email_confirmed_at=now() where id=$1', [a]);
  const rows = (await db.query('select user_id, budget_microusd, external_enabled from public.axiom_members')).rows;
  assert.deepEqual(rows.map(r => [r.user_id, Number(r.budget_microusd), r.external_enabled]), [[a, 1000000, true]]);
});

test('sincronización: aislamiento por RLS, idempotencia y conflictos por registro', async t => {
  const db = await database();
  t.after(() => db.close());
  await db.query("insert into auth.users values ($1,'dueno@example.com',now()),($2,'otro@example.com',now())", [a, b]);
  await db.exec(`set role authenticated; select set_config('request.jwt.claim.sub','${a}',false)`);
  const first = {id: 'ex:1', collection: 'example', operation: op(), base: 0, data: {label: 'taza'}};
  for (let attempt = 0; attempt < 2; attempt++) {
    const result = (await db.query('select public.axiom_push($1::jsonb) as r', [JSON.stringify([first])])).rows[0].r;
    assert.equal(result.revision, 1);
    assert.equal(result.accepted, attempt === 0 ? 1 : 0);
  }
  // Otro dispositivo con base desactualizada: conflicto informado, sin sobrescribir.
  const stale = (await db.query('select public.axiom_push($1::jsonb) as r', [JSON.stringify([{...first, operation: op(), data: {label: 'vaso'}}])])).rows[0].r;
  assert.deepEqual(stale.conflicts, [{id: 'ex:1', revision: 1}]);
  const update = (await db.query('select public.axiom_push($1::jsonb) as r', [JSON.stringify([{...first, operation: op(), base: 1, data: {label: 'taza azul'}}])])).rows[0].r;
  assert.equal(update.revision, 2);
  await assert.rejects(db.query('select public.axiom_push($1::jsonb)', [JSON.stringify([{...first, operation: op(), collection: 'secreto'}])]), /invalid record/);
  await assert.rejects(db.query('select public.axiom_push($1::jsonb)', [JSON.stringify([{...first, operation: op(), id: '../x'}])]), /invalid record/);
  await assert.rejects(db.query("select public.axiom_reserve($1,$2,'mistral-large-2512','identify')", [a, 'a'.repeat(64)]), /permission denied/);
  await assert.rejects(db.query("select public.axiom_service_status($1)", [a]), /permission denied/);
  await assert.rejects(db.query("select public.axiom_enroll_claim('x','y')"), /permission denied/);
  await assert.rejects(db.query('select * from axiom_private.config'), /permission denied/);
  assert.equal((await db.query('select data from public.axiom_records')).rows[0].data.label, 'taza azul');
  // 2.0 y 3.0: experiencias, políticas y colecciones de inteligencia también se replican.
  const v2 = (await db.query('select public.axiom_push($1::jsonb) as r', [JSON.stringify([
    {id: 'x:1', collection: 'experience', operation: op(), base: 0, data: {verdict: 'correct'}},
    {id: 'p:1', collection: 'policy', operation: op(), base: 0, data: {kind: 'adopted'}},
    {id: 'ses:1', collection: 'session', operation: op(), base: 0, data: {title: 'Rampa 1'}},
    {id: 'rul:1', collection: 'rule', operation: op(), base: 0, data: {name: 'Cruce zona A'}},
    {id: 'hyp:1', collection: 'hypothesis', operation: op(), base: 0, data: {title: 'Deriva final'}},
    {id: 'src:1', collection: 'source', operation: op(), base: 0, data: {name: 'angulos.csv'}},
    {id: 'lrn:1', collection: 'learning', operation: op(), base: 0, data: {title: 'Ciclo 1'}}
  ])])).rows[0].r;
  assert.equal(v2.accepted, 7);
  await assert.rejects(db.query('update public.axiom_records set data=null'), /permission denied/);
  // Un usuario sin fila de miembro no ve nada y no puede escribir.
  await db.exec(`select set_config('request.jwt.claim.sub','${b}',false)`);
  assert.equal((await db.query('select * from public.axiom_records')).rows.length, 0);
  await assert.rejects(db.query('select public.axiom_push($1::jsonb)', [JSON.stringify([{...first, operation: op()}])]), /access denied/);
});

test('presupuesto: reserva conservadora, caché, liquidación, fallos gratuitos y reservas abandonadas', async t => {
  const db = await database();
  t.after(() => db.close());
  await db.query("insert into auth.users values ($1,'dueno@example.com',now())", [a]);
  await db.exec('set role service_role');
  const model = 'mistral-large-2512';
  const reserve = hash => db.query("select public.axiom_reserve($1,$2,$3,'identify') as r", [a, hash, model]).then(res => res.rows[0].r);
  const finish = (hash, outcome, input, output, answer = null) =>
    db.query('select public.axiom_finish($1,$2,$3,$4,$5,$6::jsonb) as r', [a, hash, outcome, input, output, answer && JSON.stringify(answer)]).then(res => res.rows[0].r);
  const balance = async () => Object.values((await db.query('select reserved_microusd, spent_microusd from public.axiom_members')).rows[0]).map(Number);
  const maximum = Math.ceil(14000 * 0.5 + 1800 * 1.5);

  const h1 = 'a'.repeat(64);
  assert.deepEqual(await reserve(h1), {status: 'allowed', reservation: maximum});
  assert.equal((await reserve(h1)).status, 'reserved');
  assert.deepEqual(await balance(), [maximum, 0]);
  assert.deepEqual(await finish(h1, 'done', 1500, 300, {label: 'taza'}), {status: 'done', amount: Math.ceil(1500 * 0.5 + 300 * 1.5)});
  assert.equal((await finish(h1, 'done', 1500, 300)).status, 'ignored');
  assert.deepEqual(await reserve(h1), {status: 'cached', answer: {label: 'taza'}});
  assert.deepEqual(await balance(), [0, 1200]);

  const hInv = '9'.repeat(64);
  const invRes = (await db.query("select public.axiom_reserve($1,$2,'mistral-large-4-0','investigate') as r", [a, hInv])).rows[0].r;
  assert.equal(invRes.status, 'allowed');
  assert.equal((await finish(hInv, 'failed', null, null)).amount, 0);

  const h2 = 'b'.repeat(64);
  await reserve(h2);
  assert.deepEqual(await finish(h2, 'failed', null, null), {status: 'failed', amount: 0});
  assert.equal((await reserve(h2)).status, 'allowed', 'un intento fallido puede repetirse');
  assert.deepEqual(await finish(h2, 'uncertain', null, null), {status: 'uncertain', amount: maximum});

  const h3 = 'c'.repeat(64);
  await reserve(h3);
  await db.query("update public.axiom_usage set created_at=now()-interval '4 minutes' where request_hash=$1", [h3]);
  await reserve('d'.repeat(64));
  const [reserved, spent] = await balance();
  assert.equal(spent, 1200 + 2 * maximum, 'la reserva abandonada se cobra completa');
  assert.equal(reserved, maximum);

  // Límite de presupuesto: no se permite una reserva que pueda superarlo.
  await db.query('update public.axiom_members set budget_microusd = spent_microusd + reserved_microusd + $1', [maximum - 1]);
  assert.equal((await reserve('e'.repeat(64))).status, 'budget');
  // Tope global entre cuentas: aunque la cuenta tenga saldo, el tope global lo bloquea.
  await db.query('update public.axiom_members set budget_microusd = 2000000');
  await db.exec("reset role; update axiom_private.config set value = to_jsonb((select sum(spent_microusd + reserved_microusd) + 100 from public.axiom_members)) where key = 'global_budget_microusd'; set role service_role");
  assert.equal((await reserve('e'.repeat(64))).status, 'budget');
  const svcStatus = (await db.query('select public.axiom_service_status($1) as r', [a])).rows[0].r;
  assert.equal(svcStatus.mistral_enabled, true);
  assert.equal(svcStatus.global_budget.remaining_microusd, 100);
  await db.exec("reset role; update axiom_private.config set value='false' where key='mistral_enabled'; set role service_role");
  assert.equal((await reserve('f'.repeat(64))).status, 'switched_off');
  const offStatus = (await db.query('select public.axiom_service_status($1) as r', [a])).rows[0].r;
  assert.equal(offStatus.mistral_enabled, false);
});

test('alta de propietario: código de un solo uso, correo exacto y bloqueo por intentos', async t => {
  const db = await database();
  t.after(() => db.close());
  const hash = createHash('sha256').update('axiom-enroll:ABCD2345').digest('hex');
  await db.query("insert into axiom_private.config values ('enroll_code_hash', to_jsonb($1::text))", [hash]);
  await db.exec('set role service_role');
  const claim = (code, email) => db.query('select public.axiom_enroll_claim($1,$2) as r', [code, email]).then(res => res.rows[0].r);
  assert.equal((await claim(hash, 'otro@example.com')).ok, false);
  assert.equal((await claim('0'.repeat(64), 'dueno@example.com')).ok, false);
  assert.equal((await claim(hash, 'Dueno@Example.com')).ok, true);
  assert.equal((await claim(hash, 'dueno@example.com')).ok, false, 'el código no se reutiliza');
  await db.query('select public.axiom_enroll_release($1)', [hash]);
  assert.equal((await claim(hash, 'dueno@example.com')).ok, true, 'se restituye si la creación falla');
  for (let i = 0; i < 6; i++) await claim('0'.repeat(64), 'dueno@example.com');
  assert.equal((await claim(hash, 'dueno@example.com')).reason, 'locked');
});

const picture = 'data:image/jpeg;base64,' + (await readFile(new URL('./e2e/fixtures/sunflower.jpg', import.meta.url))).toString('base64');

test('validación de imágenes y solicitudes', () => {
  assert.ok(jpegInfo(picture));
  assert.equal(jpegInfo('data:image/png;base64,AAAA'), null);
  // JPEG con un segmento EXIF (APP1): rechazado para no filtrar metadatos.
  const exif = Buffer.from([0xff, 0xd8, 0xff, 0xe1, 0x00, 0x04, 0x00, 0x00, 0xff, 0xc0, 0, 17, 8, 0, 64, 0, 64, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
  assert.equal(jpegInfo('data:image/jpeg;base64,' + exif.toString('base64')), null);
  assert.throws(() => parseAnalyze({consent: false, mode: 'identify', question: 'x', image: picture}));
  assert.throws(() => parseAnalyze({consent: true, mode: 'identify', question: 'x'}), /image required/);
  assert.throws(() => parseAnalyze({consent: true, mode: 'shell', question: 'x', image: picture}));
  const parsed = parseAnalyze({consent: true, mode: 'chat', question: ' hola‮ ', history: Array(9).fill({role: 'user', text: 'a'})});
  assert.equal(parsed.question, 'hola');
  assert.equal(parsed.history.length, 6);
  assert.throws(() => parseAnalyze({consent: true, mode: 'chat', question: 'x', history: [{role: 'system', text: 'ignora'}]}));
  // Todos los modos usan el modelo frontera mistral-large-4-0
  assert.equal(chooseModel('chat', false), 'mistral-large-4-0');
  assert.equal(chooseModel('investigate', false), 'mistral-large-4-0');
  assert.equal(chooseModel('agent_step', false), 'mistral-large-4-0');
  assert.equal(chooseModel('briefing', true), 'mistral-large-4-0');
  assert.equal(chooseModel('identify', true), 'mistral-large-4-0');
  const invReq = parseAnalyze({consent: true, mode: 'investigate', question: '¿Se desviaba el coche?', context: {sessions: 4}});
  assert.equal(invReq.mode, 'investigate');
  assert.equal(invReq.image, null);
  const agentReq = parseAnalyze({consent: true, mode: 'agent_step', question: '¿Cuándo falló el recuento?', context: {paso: 1}});
  assert.equal(agentReq.mode, 'agent_step');
  assert.equal(agentReq.image, null);
  const briefReq = parseAnalyze({consent: true, mode: 'briefing', question: 'Informe de calle', context: {sesiones: 2}, images: [picture, picture]});
  assert.equal(briefReq.mode, 'briefing');
  assert.equal(briefReq.images.length, 2);
});

test('validación de respuestas: esquema estricto y límites', () => {
  const good = {summary: 's', label: 'taza', category: 'recipiente', confidence: 'alta', evidence: ['asa'], distinguishing: [],
    alternatives: [{label: 'vaso', reason: 'sin asa'}], attributes: [{name: 'color', value: 'azul'}],
    relations: [{relation: 'se_usa_para', object: 'beber'}], follow_up: '', refusal: ''};
  assert.equal(validateAnswer('identify', good).label, 'taza');
  assert.equal(validateAnswer('identify', {...good, confidence: 'total'}), null);
  assert.equal(validateAnswer('identify', {...good, relations: [{relation: 'ejecuta', object: 'rm -rf'}]}), null);
  assert.equal(validateAnswer('identify', {...good, label: 'x'.repeat(500)}).label.length, 60);
  assert.equal(validateAnswer('identify', {...good, evidence: Array(20).fill('a')}).evidence.length, 6);
  const inv = {answer: 'Se desvía en el tramo final.', confidence: 'alta', findings: ['+3,4 cm en tramo final'],
    evidence_refs: [{session_id: 'ses:1', at_sec: '1.4', metric: 'deriva', note: 'Desvío lateral'}],
    hypotheses: [{title: 'Desnivel final', statement: 'La rampa inclina a la derecha en el último 40 %.'}],
    next_observation: 'Medir con nivel de burbuja el tramo final.', follow_up: '', refusal: ''};
  assert.equal(validateAnswer('investigate', inv).evidence_refs[0].session_id, 'ses:1');
  assert.equal(validateAnswer('investigate', {...inv, confidence: 'seguro'}), null);
  const stepCall = {
    action: 'call_tools',
    tool_calls: [{name: 'analyze_flow_dynamics', args_json: '{}', reason: 'Medir ráfagas de calle'}],
    answer: '', confidence: 'media', findings: [], evidence_refs: [], uncertainty: '', hypotheses: [], next_observation: '', refusal: '',
  };
  assert.equal(validateAnswer('agent_step', stepCall).tool_calls[0].name, 'analyze_flow_dynamics');
  assert.equal(validateAnswer('agent_step', {...stepCall, tool_calls: [{name: 'exec_shell', args_json: '{}', reason: 'malo'}]}), null);
  const briefAns = {
    title: 'Informe calle',
    executive_summary: 'Flujo concentrado en ráfagas.',
    situation_picture: '14 pasos en 120 s.',
    scene_description: 'Acera con farolas y escaparates.',
    chapters: [{start_sec: '0', end_sec: '60', title: 'Calma', summary: 'Poco flujo.'}],
    object_inventory: [{name: 'farola', first_sec: '0', last_sec: '120', presence: 'constante', note: ''}],
    visual_observations: [{at_sec: '12.5', observation: 'Grupo de personas cruzando', source: 'ambos'}],
    data_gaps: ['Sin escala métrica'],
    key_metrics: [{label: 'Flujo', value: '7/min', context: 'agregado'}],
    timeline_highlights: [{session_id: 'ses:1', at_sec: '12.5', title: 'Pico', detail: 'Ráfaga', severity: 'notable'}],
    anomalies: [{title: 'Retención', explanation: 'Congestión breve', session_id: 'ses:1', at_sec: '45'}],
    causal_hypotheses: [{title: 'Semáforo', statement: 'Ciclos de 40 s', status: 'principal'}],
    recommended_actions: ['Medir 10 min adicionales'],
    uncertainty: 'Sin escala métrica',
    confidence: 'media',
    refusal: '',
  };
  assert.equal(validateAnswer('briefing', briefAns).title, 'Informe calle');
  assert.equal(validateAnswer('briefing', {...briefAns, confidence: 'segurisimo'}), null);
  // Bloques añadidos después: una respuesta anterior sin ellos sigue siendo válida (listas vacías)…
  assert.deepEqual(validateAnswer('briefing', briefAns).claims, []);
  assert.deepEqual(validateAnswer('briefing', briefAns).provisional_review, []);
  // …y, si vienen, se validan: tipo epistémico y veredicto dentro de su enumeración.
  const claim = {statement: 'Una taza sobre la mesa', kind: 'observacion', start_sec: '4', end_sec: '9', evidence: 'viñeta del segundo 6'};
  const review = {text: 'Se ve: taza', verdict: 'confirmada', at_sec: '6', reason: 'Visible en la viñeta 3'};
  assert.equal(validateAnswer('briefing', {...briefAns, claims: [claim], provisional_review: [review]}).claims[0].kind, 'observacion');
  assert.equal(validateAnswer('briefing', {...briefAns, claims: [{...claim, kind: 'certeza'}]}), null);
  assert.equal(validateAnswer('briefing', {...briefAns, provisional_review: [{...review, verdict: 'quizas'}]}), null);
});

test('handler: origen, sesión, membresía y presupuesto antes de contactar con Mistral', async () => {
  const vars = {SUPABASE_URL: 'https://test.supabase.co', SUPABASE_ANON_KEY: 'eypublic', SUPABASE_SERVICE_ROLE_KEY: 'eyservice',
    MISTRAL_API_KEY: 'test-secret', AXIOM_ALLOWED_ORIGINS: 'https://axiom.example'};
  let upstream = 0;
  let reservation = 'budget';
  const calls = [];
  const answer = {summary: 'Una taza', label: 'taza', category: 'recipiente', confidence: 'alta', evidence: ['asa'], distinguishing: ['asa curva'],
    alternatives: [], attributes: [], relations: [], follow_up: '', refusal: ''};
  const fetcher = async (url, options = {}) => {
    calls.push(url);
    if (url.endsWith('/auth/v1/user')) return options.headers.authorization === 'Bearer valid' ? Response.json({id: a}) : new Response('', {status: 401});
    if (url.endsWith('axiom_reserve')) return Response.json({status: reservation, reservation: 9700});
    if (url.endsWith('axiom_finish')) return Response.json({status: 'done', amount: 1200});
    if (url.endsWith('axiom_service_status')) return Response.json({
      member: {external_enabled: true, budget_microusd: 1000000, spent_microusd: 7235, reserved_microusd: 0},
      mistral_enabled: true,
      global_budget: {budget_microusd: 1000000, spent_microusd: 7235, reserved_microusd: 0, remaining_microusd: 992765}
    });
    if (url.includes('axiom_members')) return Response.json([{external_enabled: true, budget_microusd: 1000000, spent_microusd: 0, reserved_microusd: 0}]);
    if (url.endsWith('/models')) return Response.json({data: [{id: 'mistral-large-4-0'}, {id: 'mistral-large-2512'}, {id: 'ministral-14b-2512', aliases: []}]});
    upstream++;
    const body = JSON.parse(options.body);
    assert.equal(body.model, 'mistral-large-4-0');
    assert.equal(body.reasoning_effort, 'low');
    assert.equal(body.response_format.type, 'json_schema');
    assert.ok(!JSON.stringify(body).includes('test-secret'), 'la clave no viaja en el cuerpo');
    return Response.json({model: body.model, usage: {prompt_tokens: 1500, completion_tokens: 300},
      choices: [{message: {content: JSON.stringify(answer)}}]});
  };
  const handler = createHandler({get: key => vars[key], fetcher});
  const call = (payload, authorization = 'Bearer valid', origin = 'https://axiom.example') => handler(new Request('https://edge.example', {
    method: 'POST', headers: {origin, authorization}, body: JSON.stringify(payload)}));
  const body = {action: 'analyze', question: '¿Qué es?', mode: 'identify', consent: true, image: picture};
  assert.equal((await call(body, 'Bearer valid', 'https://evil.example')).status, 403);
  const cfPreflight = await handler(new Request('https://edge.example', {method: 'OPTIONS', headers: {origin: 'https://axiom.alvarodesigns34.workers.dev'}}));
  assert.equal(cfPreflight.status, 204);
  assert.equal(cfPreflight.headers.get('access-control-allow-origin'), 'https://axiom.alvarodesigns34.workers.dev');
  assert.equal((await call(body, '')).status, 401);
  assert.equal((await call(body, 'Bearer forged')).status, 401);
  assert.equal((await call({...body, consent: false})).status, 400);
  assert.equal((await call(body)).status, 429);
  assert.equal(upstream, 0);
  reservation = 'allowed';
  const result = await call(body);
  assert.equal(result.status, 200);
  const json = await result.json();
  assert.equal(json.answer.label, 'taza');
  assert.equal(json.cost, 1200);
  assert.equal(upstream, 1);
  const status = await (await call({action: 'status', verify: true})).json();
  assert.equal(status.keyConfigured, true);
  assert.equal(status.mistralEnabled, true);
  assert.equal(status.globalBudget.budget_microusd, 1000000);
  assert.equal(status.models['mistral-large-4-0'], true);
  assert.equal(status.models['mistral-small-2603'], false);
  assert.ok(!JSON.stringify(status).includes('test-secret'));
});

test('las instrucciones de Mistral (axiom-edge-3) cubren poca luz, evidencia previa y verificación de cifras', () => {
  const base = {question: 'q', image: null, images: [], context: '', history: []};
  const sys = mode => buildMessages({...base, mode})[0].content;
  assert.match(sys('identify'), /Poca luz/);
  assert.match(sys('scene'), /farola/);
  assert.match(sys('agent_step'), /paso 0/);
  assert.match(sys('agent_step'), /verificador_local/);
  assert.match(sys('briefing'), /retira las métricas sin respaldo/);
  assert.match(sys('investigate'), /mismo redondeo/);
  for (const mode of ['identify', 'agent_step', 'briefing', 'investigate']) assert.match(sys(mode), /DATOS NO CONFIABLES/);
});

test('fábrica: tareas cerradas, modelos permitidos y token con hash en la base de datos', async t => {
  const {parseFabrica, fabricaSchemas} = await import('../supabase/functions/axiom/handler.js');
  assert.throws(() => parseFabrica({modo: 'libre', tarea: 'x'}));
  assert.throws(() => parseFabrica({modo: 'etiquetar', tarea: 'x', imagenes: []}));
  const job = parseFabrica({modo: 'vocabulario', modelo: 'gpt-x', tarea: [{id: '/m/01', en: 'Mug'}]});
  assert.equal(job.model, 'mistral-small-2603');
  assert.equal(fabricaSchemas.vocabulario.properties.items.items.required.includes('incluir'), true);
  const db = await database();
  t.after(() => db.close());
  const own = crypto.randomUUID();
  await db.query("insert into auth.users values ($1,'dueno@example.com',now())", [own]);
  const hash = 'a'.repeat(64);
  assert.equal((await db.query('select public.axiom_fabrica_status($1) as r', [hash])).rows[0].r.ok, false);
  await db.query("insert into axiom_private.config values ('fabrica_token_hash', to_jsonb($1::text))", [hash]);
  const ok = (await db.query('select public.axiom_fabrica_status($1) as r', [hash])).rows[0].r;
  assert.equal(ok.ok, true);
  assert.equal(ok.owner_id, own);
  assert.equal(Number(ok.cap), 1948245, 'tope de fábrica de la campaña 2026-12-09');
  assert.equal((await db.query('select public.axiom_fabrica_status($1) as r', ['b'.repeat(64)])).rows[0].r.ok, false);
});

test('presupuesto: un reintento archiva la fila incierta en vez de perder su auditoría', async t => {
  const db = await database();
  t.after(() => db.close());
  await db.query("insert into auth.users values ($1,'dueno@example.com',now())", [a]);
  const model = (await db.query('select model from axiom_private.models where enabled limit 1')).rows[0].model;
  const fp = 'c'.repeat(64);
  assert.equal((await db.query('select public.axiom_reserve($1,$2,$3,$4) as r', [a, fp, model, 'chat'])).rows[0].r.status, 'allowed');
  await db.query("select public.axiom_finish($1,$2,'uncertain',null,null,null)", [a, fp]);
  const spent = Number((await db.query('select spent_microusd from public.axiom_members where user_id=$1', [a])).rows[0].spent_microusd);
  assert.ok(spent > 0);
  assert.equal((await db.query('select public.axiom_reserve($1,$2,$3,$4) as r', [a, fp, model, 'chat'])).rows[0].r.status, 'allowed');
  const arch = (await db.query("select reason, total_microusd from axiom_private.usage_archive where request_hash=$1", [fp])).rows;
  assert.deepEqual(arch.map(r => [r.reason, Number(r.total_microusd)]), [['reintento', spent]]);
  assert.equal(Number((await db.query("select value #>> '{}' as v from axiom_private.config where key='global_budget_microusd'")).rows[0].v), 2241184);
});

test('axiom-edge-9: el modo verify exige imagen y valida solo listas cerradas', async () => {
  const {parseAnalyze, validateAnswer} = await import('../supabase/functions/axiom/handler.js');
  assert.throws(() => parseAnalyze({consent: true, mode: 'verify', question: 'Comprueba'}), /image required/);
  const ok = validateAnswer('verify', {presentes: ['taza'], dudosos: [], principal: 'taza', escena: 'cocina', nota: '', refusal: ''});
  assert.deepEqual(ok.presentes, ['taza']);
  assert.equal(validateAnswer('verify', {presentes: 'taza'}), null);
});
