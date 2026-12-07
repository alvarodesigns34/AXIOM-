import {render} from 'preact';
import './ui/styles.css';
import {App} from './ui/App.tsx';
import {loadSettings} from './app/settings.ts';
import {load, loadBackground} from './memory/knowledge.ts';
import {loadIntelligence} from './intelligence/store.ts';
import {checkInterruptedObservation} from './intelligence/observer.ts';
import {migrateFromV03} from './memory/migrate.ts';
import {restore} from './cloud/client.ts';
import {startAutoSync} from './ui/sync.ts';
import {toast} from './app/state.ts';
import {record} from './core/diagnostics.ts';

async function boot() {
  const started = performance.now();
  await loadSettings().catch(() => {});
  await load().catch(error => toast('No se pudo abrir la memoria local: ' + (error as Error).message, 'error', 8000));
  render(<App />, document.getElementById('root')!);
  void loadBackground();
  void loadIntelligence().then(() => checkInterruptedObservation()).catch(error => record('intelligence-load-error', {message: (error as Error).message}));
  migrateFromV03().then(result => {
    if (result) toast(`Memoria de AXIOM 0.3 importada: ${result.concepts} conceptos y ${result.examples} vistas. Actualízalas en Memoria.`, 'success', 8000);
  }).catch(error => record('migration-error', {message: (error as Error).message}));
  await restore().catch(() => null);
  startAutoSync();
  // Pide que el navegador no borre la memoria local por falta de espacio.
  void navigator.storage?.persist?.().catch(() => false);
  record('boot', {ms: Math.round(performance.now() - started)});
  if ('serviceWorker' in navigator && import.meta.env.PROD) {
    navigator.serviceWorker.register('./sw.js', {scope: './'}).catch(error => record('sw-error', {message: (error as Error).message}));
  }
}

void boot();
