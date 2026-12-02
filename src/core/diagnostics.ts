// Diagnósticos exportables desde el iPhone. Solo se registra lo que el navegador permite medir de verdad:
// latencias, frecuencia real de inferencia, errores y capacidades. Nunca temperatura ni memoria del sistema.

interface Event {t: number; type: string; data?: Record<string, unknown>}
const events: Event[] = [];
const started = Date.now();
const counters = new Map<string, {count: number; total: number; max: number; samples: number[]}>();

export function record(type: string, data?: Record<string, unknown>) {
  events.push({t: Math.round(performance.now()), type, ...(data ? {data} : {})});
  if (events.length > 600) events.splice(0, events.length - 600);
}

/** Acumula duraciones para obtener medianas y percentiles honestos. */
export function timing(name: string, ms: number) {
  const entry = counters.get(name) ?? {count: 0, total: 0, max: 0, samples: []};
  entry.count++;
  entry.total += ms;
  entry.max = Math.max(entry.max, ms);
  entry.samples.push(ms);
  if (entry.samples.length > 300) entry.samples.shift();
  counters.set(name, entry);
}

const quantile = (values: number[], q: number) => {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return Math.round(sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]!);
};

export function timingSummary() {
  return Object.fromEntries([...counters].map(([name, entry]) => [name, {
    count: entry.count, mean: Math.round(entry.total / entry.count), p50: quantile(entry.samples, 0.5),
    p90: quantile(entry.samples, 0.9), max: Math.round(entry.max)
  }]));
}

export function capabilities() {
  const nav = navigator as Navigator & {gpu?: unknown; deviceMemory?: number};
  return {
    userAgent: navigator.userAgent,
    standalone: matchMedia('(display-mode: standalone)').matches || (navigator as {standalone?: boolean}).standalone === true,
    crossOriginIsolated: globalThis.crossOriginIsolated ?? false,
    hardwareConcurrency: navigator.hardwareConcurrency ?? null,
    webgpu: Boolean(nav.gpu),
    offscreenCanvas: typeof OffscreenCanvas === 'function',
    videoFrameCallback: 'requestVideoFrameCallback' in HTMLVideoElement.prototype,
    screen: {width: screen.width, height: screen.height, dpr: devicePixelRatio},
    online: navigator.onLine
  };
}

export function snapshot(extra: Record<string, unknown> = {}) {
  return {format: 'axiom-diagnostics', version: 1, appVersion: import.meta.env?.VITE_APP_VERSION ?? 'dev',
    createdAt: new Date().toISOString(), uptimeSeconds: Math.round((Date.now() - started) / 1000),
    capabilities: capabilities(), timings: timingSummary(), events: events.slice(-400), ...extra};
}

export function download(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], {type: 'application/json'});
  const url = URL.createObjectURL(blob);
  const link = Object.assign(document.createElement('a'), {href: url, download: name});
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

globalThis.addEventListener?.('error', (event: ErrorEvent) => record('error', {message: String(event.message).slice(0, 200)}));
globalThis.addEventListener?.('unhandledrejection', (event: PromiseRejectionEvent) => record('rejection', {message: String((event.reason as Error)?.message ?? event.reason).slice(0, 200)}));
