// Estado de la réplica en la nube y sincronización automática (con espera tras cada cambio).
import {signal} from '@preact/signals';
import {currentUser, pendingCount, syncNow, cloudConfigured} from '../cloud/client.ts';
import {getMeta, type SyncState} from '../memory/db.ts';
import {reload, modelVersion, concepts, examples, facts} from '../memory/knowledge.ts';
import {settings} from '../app/settings.ts';
import {online} from '../app/state.ts';
import {record} from '../core/diagnostics.ts';

export const syncState = signal({pending: 0, running: false, last: 0, error: '', conflicts: 0});

export async function refreshPending() {
  if (!cloudConfigured) return;
  const pending = await pendingCount().catch(() => 0);
  const meta = await getMeta<SyncState>('sync').catch(() => undefined);
  syncState.value = {...syncState.value, pending, conflicts: meta?.conflicts.length ?? 0};
}

export async function runSync(manual = false) {
  if (!currentUser() || syncState.value.running) return null;
  syncState.value = {...syncState.value, running: true, error: ''};
  try {
    const report = await syncNow();
    if (report.pulled) await reload();
    syncState.value = {...syncState.value, running: false, last: Date.now(), pending: report.pending};
    record('sync', {...report});
    await refreshPending();
    return report;
  } catch (error) {
    syncState.value = {...syncState.value, running: false, error: (error as Error).message};
    if (manual) throw error;
    return null;
  }
}

let timer: ReturnType<typeof setTimeout> | undefined;
function schedule(delay = 4000) {
  clearTimeout(timer);
  timer = setTimeout(() => {
    void refreshPending();
    if (settings.value.autoSync && online.value && currentUser()) void runSync();
  }, delay);
}

export function startAutoSync() {
  // Cualquier cambio en la memoria programa una réplica; también al recuperar la conexión o volver a la app.
  let first = true;
  const changed = () => { if (first) return; schedule(); };
  concepts.subscribe(changed); examples.subscribe(changed); facts.subscribe(changed); modelVersion.subscribe(changed);
  first = false;
  addEventListener('online', () => schedule(500));
  document.addEventListener('visibilitychange', () => { if (!document.hidden) schedule(800); });
  schedule(1500);
}
