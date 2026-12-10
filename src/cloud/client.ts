// Nube de AXIOM (Supabase): sesión privada, réplica de la memoria y consultas a Mistral a través del servidor.
// La app funciona igual sin conexión: todo se encola y se replica al volver.
import config from '../cloud-config.json';
import {collectionOf, enqueue, getMeta, req, setMeta, storeOfCollection, syncedStores, transact, type OutboxEntry, type SyncState} from '../memory/db.ts';
import {validateRemote} from './validate.ts';

interface Session {access_token: string; refresh_token: string; expires_at: number; user: {id: string; email?: string}}

export const cloudConfigured = Boolean(config.url && config.publishableKey);
const functionUrl = () => config.url + '/functions/v1/' + config.function;
let session: Session | null = null;
let refreshing: Promise<string> | undefined;
let epoch = 0;

export class CloudError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly detail?: unknown;
  constructor(message: string, status = 0, code?: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

async function request<T>(url: string, init: RequestInit & {timeout?: number} = {}): Promise<T> {
  if (!cloudConfigured) throw new CloudError('La nube de AXIOM no está configurada.');
  let response: Response;
  try {
    response = await fetch(url, {credentials: 'omit', cache: 'no-store', ...init,
      signal: AbortSignal.timeout(init.timeout ?? 30000),
      headers: {apikey: config.publishableKey, 'Content-Type': 'application/json', ...init.headers}});
  } catch (error) {
    throw new CloudError(navigator.onLine ? 'El servidor no respondió.' : 'Sin conexión.', 0, 'network', error);
  }
  const body = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    throw new CloudError(body?.error ?? body?.msg ?? body?.message ?? body?.error_description ?? 'Servicio no disponible.',
      response.status, body?.code ?? body?.error_code, body);
  }
  return body as T;
}

async function store(next: Session | null) {
  session = next;
  await setMeta('cloud-session', next);
}

export async function restore() {
  if (!cloudConfigured) return null;
  session = (await getMeta<Session>('cloud-session')) ?? null;
  return session?.user ?? null;
}

export const currentUser = () => session?.user ?? null;

function fromAuth(auth: {access_token: string; refresh_token: string; expires_in: number; expires_at?: number; user: Session['user']}): Session {
  return {access_token: auth.access_token, refresh_token: auth.refresh_token,
    expires_at: auth.expires_at ?? Math.floor(Date.now() / 1000) + auth.expires_in, user: {id: auth.user.id, email: auth.user.email}};
}

export async function signIn(email: string, password: string) {
  const auth = await request<Parameters<typeof fromAuth>[0]>(config.url + '/auth/v1/token?grant_type=password',
    {method: 'POST', body: JSON.stringify({email: email.trim(), password})});
  const bound = await getMeta<SyncState>('sync');
  if (bound && bound.owner !== auth.user.id) throw new CloudError('La memoria de este dispositivo pertenece a otra cuenta.');
  epoch++;
  await store(fromAuth(auth));
  const status = await assistantStatus().catch(error => error as CloudError);
  if (status instanceof CloudError && status.status === 403) {
    await signOut();
    throw new CloudError('Esta cuenta no está autorizada en AXIOM.', 403);
  }
  return session!.user;
}

/** Alta del propietario con el código de un solo uso. Después inicia sesión. */
export async function enroll(email: string, password: string, code: string) {
  await request(functionUrl(), {method: 'POST', headers: {'x-axiom-action': 'enroll'}, body: JSON.stringify({email, password, code})});
  return signIn(email, password);
}

export async function signOut() {
  const token = session?.access_token;
  epoch++;
  await store(null);
  if (token) await request(config.url + '/auth/v1/logout?scope=local', {method: 'POST', headers: {authorization: 'Bearer ' + token}}).catch(() => {});
}

async function token(): Promise<string> {
  if (!session) throw new CloudError('Inicia sesión para usar la nube.', 401);
  if (session.expires_at > Date.now() / 1000 + 60) return session.access_token;
  const started = epoch;
  refreshing ??= request<Parameters<typeof fromAuth>[0]>(config.url + '/auth/v1/token?grant_type=refresh_token',
    {method: 'POST', body: JSON.stringify({refresh_token: session.refresh_token})})
    .then(async auth => {
      if (started !== epoch) throw new CloudError('La sesión cambió.');
      await store(fromAuth(auth));
      return session!.access_token;
    })
    .catch(async error => {
      if (error instanceof CloudError && error.status >= 400 && error.status < 500) await store(null);
      throw error instanceof CloudError && error.status ? new CloudError('La sesión caducó. Vuelve a iniciarla.', 401) : error;
    })
    .finally(() => { refreshing = undefined; });
  return refreshing;
}

async function authed<T>(url: string, init: RequestInit & {timeout?: number} = {}) {
  return request<T>(url, {...init, headers: {...init.headers, authorization: 'Bearer ' + await token()}});
}

// ---------------- asistente ----------------

export interface AssistantStatus {
  member: {external_enabled: boolean; budget_microusd: number; spent_microusd: number; reserved_microusd: number};
  mistralEnabled?: boolean;
  globalBudget?: {budget_microusd: number; spent_microusd: number; reserved_microusd: number; remaining_microusd: number};
  keyConfigured: boolean; keyValid?: boolean; models?: Record<string, boolean>;
}

export function formatMicroUsd(micro: number) {
  return (micro / 1e6).toLocaleString('es', {style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 4});
}

export function effectiveRemainingMicroUsd(status: AssistantStatus) {
  const memberRemaining = Math.max(0, status.member.budget_microusd - status.member.spent_microusd - status.member.reserved_microusd);
  if (!status.globalBudget) return memberRemaining;
  return Math.max(0, Math.min(memberRemaining, status.globalBudget.remaining_microusd));
}

export function mistralAvailability(status: AssistantStatus): {ok: boolean; reason?: string} {
  if (!status.keyConfigured) return {ok: false, reason: 'La clave de Mistral no está configurada en el servidor.'};
  if (status.mistralEnabled === false) return {ok: false, reason: 'Mistral está desactivado temporalmente en el servidor.'};
  if (!status.member.external_enabled) return {ok: false, reason: 'Tu cuenta no tiene habilitado el asistente externo.'};
  if (status.keyValid === false) return {ok: false, reason: 'La clave de Mistral configurada en el servidor no es válida.'};
  if (effectiveRemainingMicroUsd(status) <= 0) return {ok: false, reason: 'Se ha agotado el presupuesto autorizado de Mistral.'};
  return {ok: true};
}

export function assistantStatus(verify = false) {
  return authed<AssistantStatus>(functionUrl(), {method: 'POST', body: JSON.stringify({action: 'status', verify})});
}

export interface AnalyzeRequest {
  mode: 'identify' | 'scene' | 'chat' | 'investigate' | 'agent_step' | 'briefing';
  question: string;
  image?: string | null;
  images?: string[];
  context?: unknown;
  history?: {role: 'user' | 'assistant'; text: string}[];
}

export interface InvestigateAnswer {
  answer: string;
  confidence: 'baja' | 'media' | 'alta';
  findings: string[];
  evidence_refs: {session_id: string; at_sec: string; metric: string; note: string}[];
  hypotheses: {title: string; statement: string}[];
  next_observation: string;
  follow_up: string;
  refusal: string;
}

export interface AgentStepAnswer {
  action: 'call_tools' | 'final';
  tool_calls: {name: string; args_json: string; reason: string}[];
  answer: string;
  confidence: 'baja' | 'media' | 'alta';
  findings: string[];
  evidence_refs: {session_id: string; at_sec: string; metric: string; note: string}[];
  uncertainty: string;
  hypotheses: {title: string; statement: string}[];
  next_observation: string;
  refusal: string;
}

/** Tipo epistémico de una afirmación del informe. */
export type ClaimKind = 'observacion' | 'inferencia' | 'hipotesis' | 'prediccion' | 'confirmado';

export interface BriefingAnswer {
  title: string;
  executive_summary: string;
  situation_picture: string;
  scene_description?: string;
  chapters?: {start_sec: string; end_sec: string; title: string; summary: string}[];
  object_inventory?: {name: string; first_sec: string; last_sec: string; presence: string; note: string}[];
  visual_observations?: {at_sec: string; observation: string; source: 'fotograma' | 'datos' | 'ambos'}[];
  data_gaps?: string[];
  claims?: {statement: string; kind: ClaimKind; start_sec: string; end_sec: string; evidence: string}[];
  provisional_review?: {text: string; verdict: 'confirmada' | 'descartada' | 'sin_datos'; at_sec: string; reason: string}[];
  key_metrics: {label: string; value: string; context: string}[];
  timeline_highlights: {session_id: string; at_sec: string; title: string; detail: string; severity: 'info' | 'notable' | 'anomaly'}[];
  anomalies: {title: string; explanation: string; session_id: string; at_sec: string}[];
  causal_hypotheses: {title: string; statement: string; status: 'principal' | 'rival' | 'por_comprobar'}[];
  recommended_actions: string[];
  confidence: 'baja' | 'media' | 'alta';
  uncertainty: string;
  refusal: string;
}

export interface AnalyzeResponse {
  answer: import('../core/types.ts').AssistantAnswer;
  model: string; cached: boolean; cost: number | null;
  usage?: {input: number | null; output: number | null};
}

export interface InvestigateResponse {
  answer: InvestigateAnswer;
  model: string; cached: boolean; cost: number | null;
  usage?: {input: number | null; output: number | null};
}

export interface AgentStepResponse {
  answer: AgentStepAnswer;
  model: string; cached: boolean; cost: number | null;
  usage?: {input: number | null; output: number | null};
}

export interface BriefingResponse {
  answer: BriefingAnswer;
  model: string; cached: boolean; cost: number | null;
  usage?: {input: number | null; output: number | null};
}

export async function analyze(payload: AnalyzeRequest) {
  const body = JSON.stringify({action: 'analyze', consent: true, ...payload});
  const res = await authed<AnalyzeResponse>(functionUrl(), {method: 'POST', timeout: 65000, body});
  void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
    mode: payload.mode,
    model: res.model,
    bytesSent: body.length,
    summary: `${payload.image ? 'Imagen + ' : ''}${payload.question.slice(0, 80)}`,
    costMicroUsd: res.cost,
    cached: res.cached,
  })).catch(() => {});
  return res;
}

export async function investigateRemote(question: string, context: unknown, history?: {role: 'user' | 'assistant'; text: string}[]) {
  const body = JSON.stringify({action: 'analyze', consent: true, mode: 'investigate', question, context, history});
  const res = await authed<InvestigateResponse>(functionUrl(), {method: 'POST', timeout: 65000, body});
  void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
    mode: 'investigate',
    model: res.model,
    bytesSent: body.length,
    summary: question.slice(0, 100),
    costMicroUsd: res.cost,
    cached: res.cached,
  })).catch(() => {});
  return res;
}

export function agentStepRemote(question: string, context: unknown, images?: string[]) {
  return authed<AgentStepResponse>(functionUrl(), {method: 'POST', timeout: images?.length ? 110000 : 85000,
    body: JSON.stringify({action: 'analyze', consent: true, mode: 'agent_step', question, context, ...(images?.length ? {images: images.slice(0, 4)} : {})})});
}

export async function generateBriefingRemote(question: string, context: unknown, images?: string[]) {
  const body = JSON.stringify({
    action: 'analyze',
    consent: true,
    mode: 'briefing',
    question,
    context,
    ...(images?.length ? {images: images.slice(0, 6)} : {}),
  });
  const res = await authed<BriefingResponse>(functionUrl(), {method: 'POST', timeout: 150000, body});
  void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
    mode: 'briefing',
    model: res.model,
    bytesSent: body.length,
    summary: `Informe IA${images?.length ? ` (${images.length} imagen/es)` : ''}: ${question.slice(0, 72)}`,
    costMicroUsd: res.cost,
    cached: res.cached,
  })).catch(() => {});
  return res;
}

/** Respuesta de la revisión de un tramo del vídeo (modo «review» de la Edge, axiom-edge-8). */
export interface ReviewAnswer {
  segment_summary: string;
  observations: {start_sec: string; end_sec: string; kind: 'objeto' | 'accion' | 'cambio' | 'movimiento' | 'relacion_espacial' | 'anomalia' | 'contexto' | 'personas_agregado';
    novelty: 'nuevo' | 'continua' | 'cambia' | 'desaparece'; description: string; evidence: string}[];
  objects: {name: string; first_sec: string; last_sec: string; local_detector: 'lo_vio' | 'no_lo_vio' | 'dudoso'; note: string}[];
  changes: {at_sec: string; description: string}[];
  uncertain_intervals: {start_sec: string; end_sec: string; reason: string}[];
  contradictions: {before: string; now: string; at_sec: string}[];
  scene_state: string;
  confidence: 'baja' | 'media' | 'alta';
}
export interface ReviewResponse {answer: ReviewAnswer; model: string; cached: boolean; cost: number | null}

export async function reviewSegmentRemote(question: string, context: unknown, images: string[]) {
  const body = JSON.stringify({action: 'analyze', consent: true, mode: 'review', question, context, images: images.slice(0, 6)});
  const res = await authed<ReviewResponse>(functionUrl(), {method: 'POST', timeout: 150000, body});
  void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
    mode: 'review', model: res.model, bytesSent: body.length,
    summary: `Revisión de tramo (${images.length} hoja/s de contacto)`, costMicroUsd: res.cost, cached: res.cached,
  })).catch(() => {});
  return res;
}

/** Verificación de candidatos del reconocimiento local (modo «verify», axiom-edge-9). */
export interface VerifyAnswer {presentes: string[]; dudosos: string[]; principal: string; escena: string; nota: string; refusal: string}
export async function verifyRemote(image: string, candidates: string[]) {
  const body = JSON.stringify({action: 'analyze', consent: true, mode: 'verify', question: 'Comprueba qué candidatos se ven en la foto.',
    context: {candidatos: candidates.slice(0, 15)}, image});
  const res = await authed<{answer: VerifyAnswer; model: string; cached: boolean; cost: number | null}>(functionUrl(), {method: 'POST', timeout: 70000, body});
  void import('../intelligence/runtime.ts').then(m => m.recordOutboundAudit({
    mode: 'verify', model: res.model, bytesSent: body.length, summary: `Verificar ${candidates.length} candidatos`, costMicroUsd: res.cost, cached: res.cached,
  })).catch(() => {});
  return res;
}

// ---------------- sincronización ----------------

export interface SyncReport {pushed: number; pulled: number; conflicts: number; pending: number}
let running: Promise<SyncReport> | undefined;

/** Activa la réplica: vincula la memoria local a la cuenta y encola todo lo existente. */
export async function enableSync() {
  const user = currentUser();
  if (!user) throw new CloudError('Inicia sesión primero.', 401);
  await transact([...syncedStores, 'outbox', 'meta'], 'readwrite', async tx => {
    const meta = tx.objectStore('meta');
    let state = await req(meta.get('sync') as IDBRequest<SyncState | undefined>);
    if (state && state.owner !== user.id) throw new CloudError('Esta memoria está vinculada a otra cuenta.');
    if (state) return;
    state = {owner: user.id, cursor: 0, revisions: {}, conflicts: []};
    meta.put(state, 'sync');
    for (const name of syncedStores) {
      const records = await req(tx.objectStore(name).getAll() as IDBRequest<{id: string}[]>);
      for (const record of records) if (!(record as {localOnly?: boolean}).localOnly) await enqueue(tx, state, collectionOf[name], record.id, record);
    }
  });
}

const stamp = (data: unknown) => {
  const value = data as {updatedAt?: number; createdAt?: number} | null;
  return value?.updatedAt ?? value?.createdAt ?? 0;
};

/** Aplica cambios remotos. Conflicto = el registro cambió en otro dispositivo mientras había un cambio local pendiente:
 *  gana la versión editada más recientemente y la otra se conserva en el registro de conflictos (exportable). */
async function applyRemote(rows: {id: string; collection: string; revision: number; data: unknown}[], owner: string) {
  return transact([...syncedStores, 'outbox', 'meta'], 'readwrite', async tx => {
    const meta = tx.objectStore('meta');
    const state = await req(meta.get('sync') as IDBRequest<SyncState | undefined>);
    if (!state || state.owner !== owner) throw new CloudError('Cuenta de sincronización distinta.');
    let conflicts = 0;
    for (const row of rows) {
      if (row.revision <= state.cursor) continue;
      state.cursor = row.revision;
      const storeName = storeOfCollection[row.collection];
      if (!storeName || !validateRemote(row.collection, row.id, row.data)) continue;
      state.revisions[row.id] = row.revision;
      const outbox = tx.objectStore('outbox');
      const pending = await req(outbox.get(row.id) as IDBRequest<OutboxEntry | undefined>);
      const target = tx.objectStore(storeName);
      if (pending && pending.base !== row.revision) {
        if (JSON.stringify(pending.data) === JSON.stringify(row.data)) {
          outbox.delete(row.id);
          continue;
        }
        conflicts++;
        const localWins = stamp(pending.data) > stamp(row.data);
        state.conflicts = [...state.conflicts.slice(-99), {id: row.id, collection: row.collection,
          local: localWins ? null : pending.data, remote: localWins ? row.data : null, at: Date.now()}];
        if (localWins) {
          outbox.put({...pending, base: row.revision});
          continue;
        }
        outbox.delete(row.id);
      }
      if (row.data === null) target.delete(row.id);
      else {
        const local = await req(target.get(row.id) as IDBRequest<Record<string, unknown> | undefined>);
        // Las miniaturas no autorizadas para la nube se conservan localmente.
        const merged = local?.['thumb'] && !(row.data as Record<string, unknown>)['thumb'] ? {...row.data as object, thumb: local['thumb']} : row.data;
        target.put(merged);
      }
    }
    meta.put(state, 'sync');
    return conflicts;
  });
}

async function pull(owner: string) {
  let pulled = 0;
  let conflicts = 0;
  for (;;) {
    const state = await getMeta<SyncState>('sync');
    const rows = await authed<{id: string; collection: string; revision: number; data: unknown}[]>(
      config.url + '/rest/v1/axiom_records?select=id,collection,revision,data&order=revision.asc&limit=200&revision=gt.' + (state?.cursor ?? 0));
    conflicts += await applyRemote(rows, owner);
    pulled += rows.length;
    if (rows.length < 200) return {pulled, conflicts};
  }
}

async function outbox(): Promise<OutboxEntry[]> {
  return transact(['outbox'], 'readonly', tx => req(tx.objectStore('outbox').getAll() as IDBRequest<OutboxEntry[]>));
}

async function acknowledge(sent: OutboxEntry[], revisionFloor: number, conflicted: Set<string>) {
  await transact(['outbox', 'meta'], 'readwrite', async tx => {
    const box = tx.objectStore('outbox');
    for (const entry of sent) {
      if (conflicted.has(entry.id)) continue;
      const current = await req(box.get(entry.id) as IDBRequest<OutboxEntry | undefined>);
      // Si el registro volvió a cambiar mientras se enviaba, la nueva entrada se queda en cola.
      if (current?.operation === entry.operation) box.delete(entry.id);
    }
    void revisionFloor;
  });
}

async function run(): Promise<SyncReport> {
  const user = currentUser();
  if (!user) throw new CloudError('Inicia sesión primero.', 401);
  await enableSync();
  let {pulled, conflicts} = await pull(user.id);
  let pushed = 0;
  for (let round = 0; round < 50; round++) {
    const pending = (await outbox()).sort((a, b) => a.queuedAt - b.queuedAt);
    if (!pending.length) break;
    const batch: OutboxEntry[] = [];
    let size = 0;
    for (const entry of pending) {
      const bytes = JSON.stringify(entry.data).length;
      if (batch.length && (batch.length >= 25 || size + bytes > 1_200_000)) break;
      batch.push(entry);
      size += bytes;
    }
    const result = await authed<{revision: number; accepted: number; conflicts: {id: string}[]}>(
      config.url + '/rest/v1/rpc/axiom_push', {method: 'POST', timeout: 45000,
        body: JSON.stringify({items: batch.map(({id, collection, data, base, operation}) => ({id, collection, data, base, operation}))})});
    pushed += result.accepted;
    await acknowledge(batch, result.revision, new Set(result.conflicts.map(item => item.id)));
    const after = await pull(user.id);
    pulled += after.pulled;
    conflicts += after.conflicts;
    if (result.conflicts.length && !after.pulled) break;
  }
  return {pushed, pulled, conflicts, pending: (await outbox()).length};
}

export function syncNow() {
  running ??= run().finally(() => { running = undefined; });
  return running;
}

export async function pendingCount() {
  return (await outbox()).length;
}
