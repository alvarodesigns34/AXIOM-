// Ajustes: cuenta privada, réplica, modelos descargados, preferencias, diagnóstico y privacidad.
import {useEffect, useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {toast} from '../app/state.ts';
import {settings, setSetting, type Settings} from '../app/settings.ts';
import {priorState, setPriorEnabled} from '../perception/experimental.ts';
import {cloudConfigured, currentUser, signIn, enroll, signOut, assistantStatus, formatMicroUsd, effectiveRemainingMicroUsd, mistralAvailability, type AssistantStatus} from '../cloud/client.ts';
import {syncState, runSync, refreshPending} from './sync.ts';
import {models, modelStates, load, remove, probe} from '../perception/models.ts';
import {snapshot as diagnostics, download} from '../core/diagnostics.ts';
import {storageEstimate, getMeta, type SyncState} from '../memory/db.ts';
import {perf} from '../perception/live.ts';

const mb = (bytes: number) => (bytes / 1e6).toLocaleString('es', {maximumFractionDigits: 1}) + ' MB';

export function SettingsSheet() {
  const [, force] = useState(0);
  const [storage, setStorage] = useState<{usage: number | null; quota: number | null; persisted: boolean | null} | null>(null);
  useEffect(() => { void storageEstimate().then(setStorage); void refreshPending(); for (const id of Object.keys(models)) void probe(id); }, []);
  const user = currentUser();

  const readyCount = Object.keys(models).filter(id => modelStates.value[id]?.status === 'ready').length;

  return (
    <Sheet title="Ajustes">
      <Account onChange={() => force(n => n + 1)} />

      {user && <div class="section">
        <h3>Sincronización</h3>
        <div class="card">
          <div class="row">
            <span class="grow num">{syncState.value.running ? 'Sincronizando…' : syncState.value.pending ? syncState.value.pending + ' cambios pendientes' : 'Todo sincronizado'}
              {syncState.value.last ? ' · ' + new Date(syncState.value.last).toLocaleTimeString('es') : ''}</span>
            <button class="btn small" disabled={syncState.value.running} onClick={async () => { try { const r = await runSync(true); if (r) toast(`Subidos ${r.pushed}, recibidos ${r.pulled}.`, 'success'); } catch (e) { toast((e as Error).message, 'error'); } }}>Sincronizar</button>
          </div>
          {syncState.value.conflicts > 0 && <p class="faint">{syncState.value.conflicts} conflictos resueltos (gana la edición más reciente).</p>}
          {syncState.value.error && <p style={{color: 'var(--danger)'}}>{syncState.value.error}</p>}
          <Toggle k="autoSync" label="Sincronizar automáticamente" />
        </div>
      </div>}

      <div class="section">
        <h3>Reconocimiento</h3>
        <div class="card">
          <Toggle k="experimentalModels" label="Reconocimiento visual ampliado" hint="Sugiere 90 categorías cotidianas en tu dispositivo sin tocar lo que has enseñado." />
          {settings.value.experimentalModels && (
            <div class="field">
              <span class="label">Motor visual local</span>
              <div class="segmented" role="group" aria-label="Motor visual local">
                <button
                  type="button"
                  aria-pressed={settings.value.visionEngine !== 'precision'}
                  onClick={() => setSetting('visionEngine', 'fast')}
                >
                  Rápido · 23 MB
                </button>
                <button
                  type="button"
                  aria-pressed={settings.value.visionEngine === 'precision'}
                  onClick={() => setSetting('visionEngine', 'precision')}
                >
                  Preciso · 63 MB
                </button>
              </div>
              <p class="faint">
                {settings.value.visionEngine === 'precision'
                  ? 'Reconoce muchas más cosas (unos 1 400 conceptos) y describe la escena; descarga más y gasta algo más de batería.'
                  : 'Responde más deprisa con la cámara en marcha y gasta menos batería; reconoce menos tipos de objeto.'}
              </p>
            </div>
          )}
          {settings.value.experimentalModels && priorState.value.message && <div class="row">
            <p class={priorState.value.state === 'error' ? 'warn grow' : 'faint num grow'}>{priorState.value.message}</p>
            {priorState.value.state === 'error' && <button class="btn small" onClick={() => { void setPriorEnabled(false).then(() => setPriorEnabled(true)); }}>Reintentar</button>}
          </div>}
          <label class="check"><input type="checkbox" checked={settings.value.lowLight !== 'off'} onChange={e => setSetting('lowLight', (e.target as HTMLInputElement).checked ? 'auto' : 'off')} />
            <span>Realce con poca luz<br /><span class="faint">De noche o con farolas, aclara y equilibra el color antes de detectar y reconocer. Solo actúa cuando la escena es oscura.</span></span></label>
          <Toggle k="recordVideo" label="Guardar el vídeo al grabar" hint="Solo en modo personal y solo en este dispositivo, para revisar cada evento. En Calle agregada nunca se guarda vídeo." />
          <Toggle k="saver" label="Ahorro de batería" hint="Analiza con menos frecuencia en cámara." />
        </div>
      </div>

      <details class="panel">
        <summary>Motores en el dispositivo ({readyCount}/{Object.keys(models).length})</summary>
        <div class="panel-body">
          <div class="list">{Object.values(models).map(m => {
            const s = modelStates.value[m.id];
            return <div key={m.id} class="item">
              <span class="thumb num" style={{fontSize: '11px'}}>{Math.round(m.bytes / 1e6)}MB</span>
              <span><span class="title">{m.title}</span><br /><span class="sub">{s?.status === 'ready' ? 'Listo sin conexión' : s?.status === 'downloading' ? 'Descargando ' + Math.round(s.progress * 100) + ' %' : s?.status === 'error' ? s.error : m.essential ? 'Se descarga al usarlo' : 'Opcional'} · {m.license}</span></span>
              {s?.status === 'ready' ? <button class="btn small ghost" onClick={() => remove(m.id)}>Borrar</button>
                : <button class="btn small" disabled={s?.status === 'downloading'} onClick={() => load(m.id).catch(e => toast((e as Error).message, 'error'))}>Descargar</button>}
            </div>;
          })}</div>
        </div>
      </details>

      <details class="panel">
        <summary>Opciones avanzadas y diagnóstico</summary>
        <div class="panel-body">
          <Toggle k="saveThumbs" label="Guardar miniaturas de lo enseñado" hint="Permite actualizar el motor local sin volver a enseñar." />
          <Toggle k="shareMemoryContext" label="Contexto de memoria al preguntar" hint="Incluye hechos confirmados al consultar a Mistral." />
          <Toggle k="liveMistral" label="Lectura de Mistral durante la grabación" hint="Hasta 2 consultas por grabación, con un fotograma reducido (ninguno en Calle agregada). Gasta presupuesto; el resultado es provisional." />
          {user && <Toggle k="autoPolicy" label="Adoptar mejoras de política sin preguntar" />}
          <Toggle k="showPerf" label="Mostrar rendimiento en directo" />
          <p class="faint num">Detección {perf.value.detectMs} ms · vector {perf.value.embedMs} ms · almacenamiento {storage?.usage != null ? mb(storage.usage) : '—'}{storage?.quota ? ' de ' + mb(storage.quota) : ''}{storage?.persisted ? ' · persistente' : ''}</p>
          <button class="btn small" onClick={async () => download('axiom-diagnostico.json', diagnostics({sync: syncState.value, conflicts: ((await getMeta<SyncState>('sync'))?.conflicts ?? []).map(c => ({id: c.id, collection: c.collection, at: c.at})), storage}))}>Exportar diagnóstico</button>
        </div>
      </details>

      <details class="panel">
        <summary>Transferir datos entre iPhone y iPad</summary>
        <div class="panel-body">
          <p class="muted">
            La copia JSON incluye memoria, sesiones, trayectorias, eventos, zonas, reglas, tablas CSV, hipótesis y aprendizaje.
            Los archivos de vídeo pesados se quedan solo en el dispositivo de origen y se pueden volver a vincular en Explorar.
          </p>
          <LocalMediaSummary />
          <div class="row">
            <button class="btn small" onClick={async () => {
              const {exportAll} = await import('../memory/db.ts');
              const data = await exportAll();
              download(`axiom-copia-${new Date().toISOString().slice(0, 10)}.json`, data);
              toast('Copia portátil descargada.', 'success');
            }}>Exportar copia JSON</button>
            <label class="btn small ghost" style={{cursor: 'pointer'}}>
              Importar copia JSON
              <input type="file" accept=".json,application/json" hidden onChange={async e => {
                const file = (e.target as HTMLInputElement).files?.[0];
                (e.target as HTMLInputElement).value = '';
                if (!file) return;
                try {
                  const parsed = JSON.parse(await file.text());
                  const {importBackupJson} = await import('../intelligence/store.ts');
                  const {load} = await import('../memory/knowledge.ts');
                  const rep = await importBackupJson(parsed);
                  await load();
                  const extra = rep.excludedVideos > 0 ? ` (${rep.excludedVideos} vídeo(s) siguen en el otro dispositivo).` : '.';
                  toast(`Importados ${rep.imported} registros sin borrar tu memoria previa${extra}`, 'success', 6000);
                } catch (err) {
                  toast((err as Error).message || 'Archivo JSON inválido.', 'error');
                }
              }} />
            </label>
          </div>
        </div>
      </details>

      <details class="panel">
        <summary>Privacidad, auditoría saliente y versión</summary>
        <div class="panel-body">
          <ul class="bullets">
            <li>Las imágenes de la cámara se procesan en el dispositivo y no se guardan.</li>
            <li>En «Calle agregada» se descartan miniaturas y trayectorias individuales tanto en local como al sincronizar.</li>
            <li>A Mistral solo llega lo que envías tú, sin metadatos EXIF ni ubicación.</li>
            <li>AXIOM no reconoce caras ni personas.</li>
          </ul>
          <OutboundAuditMini />
          <p class="faint num">AXIOM {import.meta.env.VITE_APP_VERSION ?? 'dev'}</p>
        </div>
      </details>
    </Sheet>
  );
}

function LocalMediaSummary() {
  const [info, setInfo] = useState<{count: number; totalBytes: number} | null>(null);
  useEffect(() => {
    void import('../memory/db.ts').then(m => m.mediaStats()).then(setInfo).catch(() => {});
  }, []);
  if (!info) return null;
  return (
    <p class="faint num">
      {info.count === 0
        ? 'Vídeos guardados en este dispositivo: 0 (0,0 MB).'
        : `Vídeos guardados solo en este dispositivo: ${info.count} (${mb(info.totalBytes)}).`}
    </p>
  );
}

function OutboundAuditMini() {
  const [entries, setEntries] = useState<{id: string; at: number; mode: string; model: string; bytesSent: number; costMicroUsd: number | null; cached: boolean}[]>([]);
  useEffect(() => {
    void import('../intelligence/runtime.ts').then(m => {
      setEntries(m.outboundLog.value.slice(0, 5));
    });
  }, []);
  if (!entries.length) return <p class="faint">Todavía no se ha enviado ninguna consulta externa a Mistral desde este dispositivo.</p>;
  return (
    <div class="section" style={{gap: '6px'}}>
      <h3>Últimos envíos salientes a Mistral ({entries.length})</h3>
      <div class="list">
        {entries.map(e => (
          <div key={e.id} class="card-row">
            <div class="row" style={{justifyContent: 'space-between'}}>
              <strong class="num">{e.mode} · {e.model}</strong>
              <span class="faint num">{Math.round(e.bytesSent / 1024 * 10) / 10} KB · {e.cached ? 'caché' : e.costMicroUsd != null ? formatMicroUsd(e.costMicroUsd) : '—'}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function Toggle({k, label, hint}: {k: keyof Settings; label: string; hint?: string}) {
  return <label class="check"><input type="checkbox" checked={Boolean(settings.value[k])} onChange={e => setSetting(k, (e.target as HTMLInputElement).checked as never)} />
    <span>{label}{hint && <><br /><span class="faint">{hint}</span></>}</span></label>;
}

function Account({onChange}: {onChange: () => void}) {
  const user = currentUser();
  const [mode, setMode] = useState<'login' | 'enroll'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState('');
  const [status, setStatus] = useState<AssistantStatus | null>(null);
  useEffect(() => { if (user) assistantStatus().then(setStatus, () => {}); }, [user?.id]);

  if (!cloudConfigured) return <div class="section"><h3>Cuenta</h3><p class="faint">Esta compilación no tiene nube configurada.</p></div>;

  async function verifyMistral() {
    setChecking(true);
    try {
      const next = await assistantStatus(true);
      setStatus(next);
      const avail = mistralAvailability(next);
      toast(avail.ok ? 'Conexión con Mistral verificada sin coste.' : avail.reason ?? 'Mistral no disponible.', avail.ok ? 'success' : 'error');
    } catch (e) {
      toast((e as Error).message, 'error');
    } finally { setChecking(false); }
  }

  if (user) {
    const avail = status ? mistralAvailability(status) : null;
    const remaining = status ? effectiveRemainingMicroUsd(status) : null;
    const budgetCap = status?.globalBudget ? Math.min(status.member.budget_microusd, status.globalBudget.budget_microusd) : status?.member.budget_microusd;
    const activeModels = status?.models ? Object.entries(status.models).filter(([, ok]) => ok).map(([id]) => id) : [];
    return <div class="section">
      <h3>Cuenta</h3>
      <div class="card">
        <p><b>{user.email}</b></p>
        {status && <>
          <p class="faint num">Mistral {avail?.ok ? 'conectado' : 'no disponible'} · disponible {formatMicroUsd(remaining ?? 0)} de {formatMicroUsd(budgetCap ?? 0)}</p>
          {avail && !avail.ok && <p class="faint">{avail.reason}</p>}
          {status.keyValid === true && activeModels.length > 0 && <p class="faint num">Verificado sin coste · modelos listos: {activeModels.join(', ')}</p>}
        </>}
        <div class="row">
          <button class="btn small" disabled={checking} onClick={verifyMistral}>{checking ? 'Comprobando…' : 'Comprobar Mistral'}</button>
          <button class="btn ghost small" onClick={async () => { await signOut(); onChange(); }}>Cerrar sesión</button>
        </div>
      </div>
    </div>;
  }

  async function submit(event: Event) {
    event.preventDefault();
    setBusy(true); setError('');
    try {
      if (mode === 'enroll') await enroll(email, password, code.trim()); else await signIn(email, password);
      toast('Sesión iniciada.', 'success');
      onChange();
      void runSync();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  return <div class="section">
    <h3>Cuenta privada</h3>
    <p class="faint">Necesaria para sincronizar tu memoria entre dispositivos y para consultar a Mistral. Solo tu cuenta está autorizada.</p>
    <div class="segmented" role="group" aria-label="Acceso">
      <button aria-pressed={mode === 'login'} onClick={() => setMode('login')}>Iniciar sesión</button>
      <button aria-pressed={mode === 'enroll'} onClick={() => setMode('enroll')}>Crear con código</button>
    </div>
    <form class="section" onSubmit={submit}>
      <div class="field"><label for="email">Correo</label><input id="email" class="input" type="email" autoComplete="username" required value={email} onInput={e => setEmail((e.target as HTMLInputElement).value)} /></div>
      <div class="field"><label for="password">Contraseña</label><input id="password" class="input" type="password" minLength={10} required autoComplete={mode === 'enroll' ? 'new-password' : 'current-password'} value={password} onInput={e => setPassword((e.target as HTMLInputElement).value)} /></div>
      {mode === 'enroll' && <div class="field"><label for="code">Código de alta (un solo uso)</label><input id="code" class="input num" required autoComplete="one-time-code" value={code} onInput={e => setCode((e.target as HTMLInputElement).value)} /></div>}
      {error && <p role="alert" style={{color: 'var(--danger)'}}>{error}</p>}
      <button class="btn primary" disabled={busy}>{busy ? 'Un momento…' : mode === 'enroll' ? 'Crear cuenta' : 'Entrar'}</button>
    </form>
  </div>;
}
