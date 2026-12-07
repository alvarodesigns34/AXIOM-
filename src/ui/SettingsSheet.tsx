// Ajustes: cuenta privada, réplica, modelos descargados, preferencias, diagnóstico y privacidad.
import {useEffect, useState} from 'preact/hooks';
import {Sheet} from './Sheets.tsx';
import {toast} from '../app/state.ts';
import {settings, setSetting, type Settings} from '../app/settings.ts';
import {priorState} from '../perception/experimental.ts';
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

  return (
    <Sheet title="Ajustes">
      <Account onChange={() => force(n => n + 1)} />

      {user && <div class="section">
        <h3>Sincronización</h3>
        <div class="card">
          <p class="num">{syncState.value.running ? 'Sincronizando…' : syncState.value.pending ? syncState.value.pending + ' cambios pendientes de subir' : 'Todo sincronizado'}
            {syncState.value.last ? ' · última ' + new Date(syncState.value.last).toLocaleTimeString('es') : ''}</p>
          {syncState.value.conflicts > 0 && <p class="faint">{syncState.value.conflicts} conflictos resueltos automáticamente (gana el cambio más reciente; el otro se guarda en este dispositivo y sale en Memoria › Exportar).</p>}
          {syncState.value.error && <p style={{color: 'var(--danger)'}}>{syncState.value.error}</p>}
          <Toggle k="autoSync" label="Sincronizar automáticamente" />
          <Toggle k="autoPolicy" label="Adoptar mejoras de política sin preguntar" />
          <button class="btn" disabled={syncState.value.running} onClick={async () => { try { const r = await runSync(true); if (r) toast(`Subidos ${r.pushed}, recibidos ${r.pulled}.`, 'success'); } catch (e) { toast((e as Error).message, 'error'); } }}>Sincronizar ahora</button>
        </div>
      </div>}

      <div class="section">
        <h3>Motores en el dispositivo</h3>
        <div class="list">{Object.values(models).map(m => {
          const s = modelStates.value[m.id];
          return <div key={m.id} class="item">
            <span class="thumb num" style={{fontSize: '11px'}}>{Math.round(m.bytes / 1e6)}MB</span>
            <span><span class="title">{m.title}</span><br /><span class="sub">{s?.status === 'ready' ? 'Descargado · funciona sin conexión' : s?.status === 'downloading' ? 'Descargando ' + Math.round(s.progress * 100) + ' %' : s?.status === 'error' ? s.error : m.essential ? 'Se descarga al enseñar o reconocer' : 'Opcional'} · {m.license}</span></span>
            {s?.status === 'ready' ? <button class="btn small ghost" onClick={() => remove(m.id)}>Borrar</button>
              : <button class="btn small" disabled={s?.status === 'downloading'} onClick={() => load(m.id).catch(e => toast((e as Error).message, 'error'))}>Descargar</button>}
          </div>;
        })}</div>
      </div>

      <div class="section">
        <h3>Preferencias</h3>
        <Toggle k="saver" label="Ahorro de batería" hint="Analiza con menos frecuencia. AXIOM ya se frena solo cuando la escena está quieta." />
        <Toggle k="saveThumbs" label="Guardar miniaturas de lo enseñado" hint="Recortes de 160 px: permiten actualizar el motor de reconocimiento sin volver a enseñar. Se sincronizan con tu cuenta." />
        <Toggle k="shareMemoryContext" label="Contexto de memoria al preguntar" hint="Envía a Mistral los hechos confirmados del objeto enfocado (siempre visibles antes de enviar)." />
        <Toggle k="showPerf" label="Mostrar rendimiento en directo" />
        <Toggle k="experimentalModels" label="Modelos experimentales" hint="Modelos en pruebas de AXIOM 3.0: sugieren categorías como hipótesis («parece…»), pueden equivocarse y no cambian lo que has enseñado." />
        {settings.value.experimentalModels && priorState.value.message && <p class="faint">{priorState.value.message}</p>}
      </div>

      <div class="section">
        <h3>Diagnóstico</h3>
        <p class="faint num">Detección {perf.value.detectMs} ms · vector {perf.value.embedMs} ms · almacenamiento {storage?.usage != null ? mb(storage.usage) : '—'}{storage?.quota ? ' de ' + mb(storage.quota) : ''}{storage?.persisted ? ' · persistente' : ''}</p>
        <button class="btn" onClick={async () => download('axiom-diagnostico.json', diagnostics({sync: syncState.value, conflicts: ((await getMeta<SyncState>('sync'))?.conflicts ?? []).map(c => ({id: c.id, collection: c.collection, at: c.at})), storage}))}>Exportar diagnóstico</button>
        <p class="faint">Solo contiene tiempos, errores y capacidades del navegador. Sin imágenes ni contenido de tu memoria.</p>
      </div>

      <div class="section">
        <h3>Privacidad</h3>
        <ul class="bullets">
          <li>Las imágenes de la cámara se procesan en el dispositivo y no se guardan.</li>
          <li>A Mistral solo llega lo que envías tú, con vista previa: un recorte sin metadatos y el texto mostrado.</li>
          <li>AXIOM no reconoce caras ni personas: el detector las descarta.</li>
          <li>La nube solo guarda tu memoria (conceptos, vectores, miniaturas y hechos) en tu cuenta privada.</li>
        </ul>
        <p class="faint num">AXIOM {import.meta.env.VITE_APP_VERSION ?? 'dev'}</p>
      </div>
    </Sheet>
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
