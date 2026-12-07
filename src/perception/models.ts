// Gestor de modelos: descarga bajo demanda, verificación de integridad y caché persistente independiente
// de la versión de la app (una actualización no obliga a volver a descargar pesos que no han cambiado).
import {signal} from '@preact/signals';

export interface ModelSpec {
  id: string;
  title: string;
  file: string; // ruta relativa al origen de la app
  bytes: number;
  sha256: string;
  license: string;
  essential: boolean;
}

export const models: Record<string, ModelSpec> = {
  dinov2s: {id: 'dinov2s', title: 'Reconocimiento semántico (DINOv2-S)', file: 'models/dinov2s-q8.onnx', bytes: 24446700,
    sha256: 'c179f8f7f592449c4c1bca4cd124a7538021428c5ffb89afde9503935b197efb', license: 'Apache-2.0', essential: true},
  dinov2sT3: {id: 'dinov2sT3', title: 'Conocimiento previo experimental (DINOv2-S T3)', file: 'models/dinov2s-t3-q8.onnx', bytes: 23124481,
    sha256: 'df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849', license: 'Apache-2.0 / CC-BY-4.0', essential: false},
  depth: {id: 'depth', title: 'Profundidad relativa (Depth Anything V2 Small)', file: 'depth/model.onnx', bytes: 27258801,
    sha256: 'fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d', license: 'Apache-2.0', essential: false}
};

export type ModelState = {status: 'absent' | 'checking' | 'downloading' | 'ready' | 'error'; progress: number; error?: string};
export const modelStates = signal<Record<string, ModelState>>({});
const cacheName = 'axiom-models-v1';

function setState(id: string, state: ModelState) {
  modelStates.value = {...modelStates.value, [id]: state};
}

async function digest(buffer: ArrayBuffer) {
  const hash = await crypto.subtle.digest('SHA-256', buffer);
  return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, '0')).join('');
}

const url = (spec: ModelSpec) => new URL(spec.file, document.baseURI).href;

export async function probe(id: string) {
  const spec = models[id]!;
  try {
    const cache = await caches.open(cacheName);
    const hit = await cache.match(url(spec) + '#' + spec.sha256);
    setState(id, {status: hit ? 'ready' : 'absent', progress: hit ? 1 : 0});
    return Boolean(hit);
  } catch {
    setState(id, {status: 'absent', progress: 0});
    return false;
  }
}

const inflight = new Map<string, Promise<ArrayBuffer>>();

/** Devuelve los bytes del modelo: desde la caché persistente o descargándolos con progreso. */
export function load(id: string): Promise<ArrayBuffer> {
  const existing = inflight.get(id);
  if (existing) return existing;
  const task = (async () => {
    const spec = models[id]!;
    const key = url(spec) + '#' + spec.sha256;
    let cache: Cache | undefined;
    try { cache = await caches.open(cacheName); } catch { cache = undefined; }
    const hit = await cache?.match(key);
    if (hit) {
      setState(id, {status: 'ready', progress: 1});
      return hit.arrayBuffer();
    }
    setState(id, {status: 'downloading', progress: 0});
    const response = await fetch(url(spec), {cache: 'no-store'});
    if (!response.ok || !response.body) throw new Error('No se pudo descargar ' + spec.title + '.');
    const total = Number(response.headers.get('content-length')) || spec.bytes;
    const reader = response.body.getReader();
    const chunks: Uint8Array[] = [];
    let received = 0;
    let lastReport = 0;
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      chunks.push(value);
      received += value.byteLength;
      if (received - lastReport > 512 * 1024) {
        lastReport = received;
        setState(id, {status: 'downloading', progress: Math.min(0.99, received / total)});
      }
    }
    const bytes = new Uint8Array(received);
    let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
    setState(id, {status: 'checking', progress: 1});
    if (spec.sha256 && await digest(bytes.buffer) !== spec.sha256) throw new Error('El modelo descargado no supera la verificación de integridad.');
    await cache?.put(key, new Response(bytes.slice().buffer, {headers: {'Content-Type': 'application/octet-stream'}})).catch(() => {});
    setState(id, {status: 'ready', progress: 1});
    return bytes.buffer;
  })().catch(error => {
    setState(id, {status: 'error', progress: 0, error: (error as Error).message});
    throw error;
  }).finally(() => inflight.delete(id));
  inflight.set(id, task);
  return task;
}

export async function remove(id: string) {
  const spec = models[id]!;
  const cache = await caches.open(cacheName);
  await cache.delete(url(spec) + '#' + spec.sha256);
  setState(id, {status: 'absent', progress: 0});
}
