import {applySync,enableSync,metadata} from './memory.js';

const config = await fetch(new URL('./cloud-config.json',import.meta.url),{credentials:'omit'})
  .then(response => response.ok ? response.json() : null).catch(() => null);
export const cloudAvailable = Boolean(config?.url && config?.publishableKey);
let session;
let refreshing;
let running;
let authEpoch=0;
export const currentSession = () => session?.user?.id;

async function request(path,options = {},accessToken) {
  if (!cloudAvailable) throw Error('La nube de AXIOM todavía no está configurada.');
  const url = new URL(config.url);
  if (url.protocol !== 'https:' || !url.hostname.endsWith('.supabase.co')) throw Error('Configuración de nube inválida.');
  const response = await fetch(new URL(path,url),{
    credentials:'omit',cache:'no-store',signal:AbortSignal.timeout(30000),...options,
    headers:{apikey:config.publishableKey,'Content-Type':'application/json',
      ...(accessToken ? {Authorization:'Bearer '+accessToken} : {}),...options.headers}
  });
  const result = response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) {
    const error = Error(result?.error ?? result?.msg ?? result?.message ?? 'Servicio temporalmente no disponible.');
    error.code = result?.code;
    error.status = response.status;
    throw error;
  }
  return result;
}

async function storeSession(auth) {
  session = auth ? {...auth,expires_at:auth.expires_at ?? Math.floor(Date.now()/1000)+auth.expires_in} : null;
  await metadata('cloud-session',() => session);
  return currentSession();
}

export async function signIn(email,password) {
  const auth = await request('/auth/v1/token?grant_type=password',{method:'POST',body:JSON.stringify({email,password})});
  const settings = await request('/rest/v1/axiom_members?select=user_id',{},auth.access_token);
  if (!settings.some(row => row.user_id === auth.user.id)) throw Error('Esta cuenta no está autorizada en AXIOM.');
  const bound = await metadata('sync');
  if (bound && bound.owner !== auth.user.id) throw Error('La memoria de este dispositivo pertenece a otra cuenta.');
  authEpoch++;
  await storeSession(auth);
}

export async function signOut() {
  const accessToken = session?.access_token;
  authEpoch++;
  await storeSession(null);
  if (accessToken) await request('/auth/v1/logout?scope=local',{method:'POST'},accessToken).catch(() => {});
}

export async function restoreSession() {
  if (cloudAvailable) session = await metadata('cloud-session');
  return currentSession();
}

async function token() {
  if (!session) throw Error('Inicia sesión primero.');
  if (session.expires_at > Date.now()/1000 + 60) return session.access_token;
  const epoch=authEpoch;
  refreshing ??= request('/auth/v1/token?grant_type=refresh_token',{
    method:'POST',body:JSON.stringify({refresh_token:session.refresh_token})
  }).then(async auth=>{
    if (epoch!==authEpoch) throw Error('La sesión se cerró.');
    await storeSession(auth);
    return auth.access_token;
  }).finally(()=>refreshing=undefined);
  return refreshing;
}

async function remoteRequest(path,options) {
  return request(path,options,await token());
}

async function pull(owner,sent=[]) {
  let state = await metadata('sync');
  let applied;
  while (true) {
    const rows = await remoteRequest('/rest/v1/axiom_records?select=id,revision,data&order=revision.asc&limit=100&revision=gt.' + state.cursor);
    applied = await applySync(owner,rows,sent);
    state = applied.state;
    if (rows.length < 100) return applied;
  }
}

async function sync() {
  const owner = currentSession();
  if (!owner) throw Error('Inicia sesión primero.');
  await enableSync(owner);
  let snapshot = await metadata('sync');
  while (snapshot.queue.length) {
    const items = snapshot.queue.slice(0,20);
    try {
      await remoteRequest('/rest/v1/rpc/axiom_push',{method:'POST',body:JSON.stringify({items})});
    } catch (error) {
      if (error.code !== '40001') throw error;
      await pull(owner);
      snapshot = await metadata('sync');
      continue;
    }
    snapshot = (await pull(owner,items)).state;
  }
  return pull(owner);
}

export function syncNow() {
  running ??= sync().finally(() => running = undefined);
  return running;
}

export function analyzeRemotely(payload) {
  return remoteRequest('/functions/v1/axiom-vision',{method:'POST',body:JSON.stringify(payload)});
}

export async function fetchUsage() {
  const [accounts,events] = await Promise.all([
    remoteRequest('/rest/v1/axiom_members?select=external_enabled,budget_microusd,spent_microusd,reserved_microusd'),
    remoteRequest('/rest/v1/axiom_mistral_usage?select=model,status,created_at,input_tokens,output_tokens,total_microusd,cache_hits&order=created_at.desc&limit=20')
  ]);
  return {account:accounts[0],events};
}
