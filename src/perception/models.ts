// Gestor de modelos: descarga bajo demanda, verificación de integridad y caché persistente independiente
// de la versión de la app (una actualización no obliga a volver a descargar pesos que no han cambiado).
import {signal} from '@preact/signals';

export interface ModelSpec {
  id: string;
  title: string;
  file: string; // ruta relativa al origen de la app
  parts?: string[]; // partes ordenadas (≤ 15 MB en git, o > 50 MB alojadas fuera de git)
  localParts?: boolean; // las partes se sirven desde el propio origen de la app (con el espejo de Cloudflare de respaldo)
  externalBase?: string; // origen CDN principal (Cloudflare Edge)
  fallbackBase?: string; // respaldo inmutable (Supabase Storage público)
  bytes: number;
  sha256: string;
  license: string;
  essential: boolean;
}

export const models: Record<string, ModelSpec> = {
  dinov2s: {id: 'dinov2s', title: 'Reconocimiento semántico (DINOv2-S)', file: 'models/dinov2s-q8.onnx', bytes: 24446700,
    parts: ['models/dinov2s-q8.onnx.part0', 'models/dinov2s-q8.onnx.part1'], localParts: true,
    sha256: 'c179f8f7f592449c4c1bca4cd124a7538021428c5ffb89afde9503935b197efb', license: 'Apache-2.0', essential: true},
  dinov2sT3: {id: 'dinov2sT3', title: 'Reconocimiento visual rápido (T4 v3 · 90 categorías)', file: 'models/dinov2s-t3-q8.onnx', bytes: 23124481,
    parts: ['models/dinov2s-t3-q8.onnx.part0', 'models/dinov2s-t3-q8.onnx.part1'], localParts: true,
    sha256: 'df905f94f98898ad8cf45d4b4e319869f81ac06f22257671f4bec1a59500c849', license: 'Apache-2.0 / CC-BY-4.0', essential: false},
  siglip2: {
    id: 'siglip2',
    title: 'Visión de alta precisión (SigLIP 2 B/16 Q4)',
    file: 'models/siglip2-b16-vision-q4.onnx',
    parts: ['models/siglip2-b16-vision-q4.onnx.part0', 'models/siglip2-b16-vision-q4.onnx.part1'],
    externalBase: 'https://axiom.alvarodesigns34.workers.dev/',
    fallbackBase: 'https://waywemumfoperzdxzmxm.supabase.co/storage/v1/object/public/',
    bytes: 63211872,
    sha256: 'b934082b2b7e5c8fb20188012f6878d38fa35746c66ff4fe9ed4e95d9ae652a0',
    license: 'Apache-2.0',
    essential: false,
  },
  depth: {id: 'depth', title: 'Profundidad relativa (Depth Anything V2 Small)', file: 'depth/model.onnx', bytes: 27258801,
    parts: ['depth/model.onnx.part0', 'depth/model.onnx.part1'], localParts: true,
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

const EDGE_MIRROR = 'https://axiom.alvarodesigns34.workers.dev/';

async function downloadOnce(targetUrl: string, spec: ModelSpec, id: string): Promise<Uint8Array> {
  const response = await fetch(targetUrl, {cache: 'no-store'});
  if (!response.ok) throw new Error('No se pudo descargar ' + spec.title + ' (HTTP ' + response.status + ').');
  if (!response.body) {
    const buf = new Uint8Array(await response.arrayBuffer());
    setState(id, {status: 'downloading', progress: 0.99});
    return buf;
  }
  const declared = Number(response.headers.get('content-length')) || 0;
  const total = declared || spec.bytes;
  const reader = response.body.getReader();
  // Si conocemos el tamaño exacto, escribimos en un único buffer sin duplicar memoria (clave en Safari iOS).
  if (declared > 0 && declared <= spec.bytes * 1.1) {
    const bytes = new Uint8Array(declared);
    let offset = 0;
    let lastReport = 0;
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      if (offset + value.byteLength > bytes.byteLength) {
        const grown = new Uint8Array(offset + value.byteLength);
        grown.set(bytes.subarray(0, offset));
        grown.set(value, offset);
        offset += value.byteLength;
        return finishOverflow(grown, reader, total, id, offset);
      }
      bytes.set(value, offset);
      offset += value.byteLength;
      if (offset - lastReport > 512 * 1024) {
        lastReport = offset;
        setState(id, {status: 'downloading', progress: Math.min(0.99, offset / total)});
      }
    }
    return offset === bytes.byteLength ? bytes : bytes.slice(0, offset);
  }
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
  return bytes;
}

/** Descarga un modelo dividido en partes directamente en un único buffer para evitar copias de >60 MB en Safari iOS. */
async function downloadParts(spec: ModelSpec, id: string): Promise<Uint8Array> {
  const parts = spec.parts ?? [];
  const own = new URL('./', document.baseURI).href;
  const bases = (spec.localParts ? [own, own === EDGE_MIRROR ? undefined : EDGE_MIRROR] : [spec.externalBase, spec.fallbackBase])
    .filter((b): b is string => Boolean(b));
  const target = new Uint8Array(spec.bytes);
  let offset = 0;
  let lastReport = 0;

  for (const part of parts) {
    let partDone = false;
    let lastError: Error | null = null;
    for (const base of bases) {
      const partUrl = base + part;
      try {
        const response = await fetch(partUrl, {cache: 'default'});
        if (!response.ok) throw new Error('HTTP ' + response.status + ' al descargar parte del modelo.');
        if (!response.body) {
          const chunk = new Uint8Array(await response.arrayBuffer());
          if (offset + chunk.byteLength > target.byteLength) throw new Error('Tamaño de modelo inesperado.');
          target.set(chunk, offset);
          offset += chunk.byteLength;
          setState(id, {status: 'downloading', progress: Math.min(0.99, offset / spec.bytes)});
        } else {
          const reader = response.body.getReader();
          const startOffset = offset;
          try {
            for (;;) {
              const {done, value} = await reader.read();
              if (done) break;
              if (offset + value.byteLength > target.byteLength) throw new Error('Tamaño de modelo inesperado.');
              target.set(value, offset);
              offset += value.byteLength;
              if (offset - lastReport > 512 * 1024) {
                lastReport = offset;
                setState(id, {status: 'downloading', progress: Math.min(0.99, offset / spec.bytes)});
              }
            }
          } catch (err) {
            offset = startOffset;
            throw err;
          }
        }
        partDone = true;
        break;
      } catch (err) {
        lastError = err as Error;
      }
    }
    if (!partDone) throw lastError ?? new Error('No se pudo descargar ' + spec.title + '.');
  }
  return offset === target.byteLength ? target : target.slice(0, offset);
}

async function finishOverflow(initial: Uint8Array, reader: ReadableStreamDefaultReader<Uint8Array>, total: number, id: string, received: number) {
  const chunks: Uint8Array[] = [initial];
  let lastReport = received;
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
  for (const c of chunks) { bytes.set(c, offset); offset += c.byteLength; }
  return bytes;
}

/** Devuelve los bytes del modelo: desde la caché persistente o descargándolos con progreso, reintento y verificación SHA-256. */
export function load(id: string): Promise<ArrayBuffer> {
  const existing = inflight.get(id);
  if (existing) return existing;
  const task = (async () => {
    const spec = models[id]!;
    const primaryUrl = url(spec);
    const key = primaryUrl + '#' + spec.sha256;
    let cache: Cache | undefined;
    try { cache = await caches.open(cacheName); } catch { cache = undefined; }
    const hit = await cache?.match(key);
    if (hit) {
      setState(id, {status: 'ready', progress: 1});
      return hit.arrayBuffer();
    }
    setState(id, {status: 'downloading', progress: 0});
    let bytes: Uint8Array | null = null;
    if (spec.parts?.length) {
      bytes = await downloadParts(spec, id);
    } else {
      const candidates = [primaryUrl];
      if (!primaryUrl.startsWith('http://127.0.0.1') && !primaryUrl.startsWith('http://localhost') && !primaryUrl.startsWith(EDGE_MIRROR)) {
        candidates.push(EDGE_MIRROR + spec.file);
      }
      let lastError: Error | null = null;
      for (const target of candidates) {
        for (let attempt = 0; attempt < 2; attempt++) {
          try {
            bytes = await downloadOnce(target, spec, id);
            break;
          } catch (err) {
            lastError = err as Error;
            if (attempt === 0) await new Promise(r => setTimeout(r, 400));
          }
        }
        if (bytes) break;
      }
      if (!bytes) throw lastError ?? new Error('No se pudo descargar ' + spec.title + '.');
    }
    setState(id, {status: 'checking', progress: 1});
    const buffer = bytes.buffer as ArrayBuffer;
    if (spec.sha256 && await digest(buffer) !== spec.sha256) throw new Error('El modelo descargado no supera la verificación de integridad.');
    // Guarda en caché antes de transferir el ArrayBuffer al worker.
    await cache?.put(key, new Response(new Blob([bytes.buffer as ArrayBuffer], {type: 'application/octet-stream'}),
      {headers: {'Content-Type': 'application/octet-stream'}})).catch(() => {});
    setState(id, {status: 'ready', progress: 1});
    return buffer;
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
