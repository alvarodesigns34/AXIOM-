// AXIOM · Cloudflare Edge Worker (origen dedicado, caché global de modelos ONNX y cabeceras de seguridad).
// Sirve la misma compilación publicada en GitHub Pages con origen aislado y sin límite de 25 MiB en archivos estáticos.

export const UPSTREAM_ORIGIN = 'https://alvarodesigns34.github.io';
export const UPSTREAM_PREFIX = '/AXIOM-';
export const GITHUB_PAGES_ORIGIN = 'https://alvarodesigns34.github.io';
export const EXTERNAL_MODELS_ORIGIN = 'https://waywemumfoperzdxzmxm.supabase.co/storage/v1/object/public/models';
const EXTERNAL_MODEL_PATHS = new Set([
  '/models/siglip2-b16-vision-q4.onnx.part0',
  '/models/siglip2-b16-vision-q4.onnx.part1',
]);

/** Devuelve la URL de origen (GitHub Pages o almacén inmutable de modelos grandes) o null si la ruta es inválida. */
export function upstreamUrl(pathname) {
  let decoded;
  try {
    decoded = decodeURIComponent(pathname || '/');
  } catch {
    return null;
  }
  if (!decoded.startsWith('/') || decoded.includes('..') || decoded.includes('\\') || decoded.includes('\0')) {
    return null;
  }
  const cleanPath = decoded === '/' ? '/' : decoded.replace(/\/{2,}/g, '/');
  if (EXTERNAL_MODEL_PATHS.has(cleanPath)) {
    return EXTERNAL_MODELS_ORIGIN + '/' + cleanPath.slice('/models/'.length);
  }
  return UPSTREAM_ORIGIN + UPSTREAM_PREFIX + cleanPath;
}

/** Política de caché por tipo de recurso: inmutable en assets con hash y pesos externos, larga en modelos ONNX, fresca en shell/SW. */
export function cachePolicy(pathname) {
  if (pathname.startsWith('/assets/') || EXTERNAL_MODEL_PATHS.has(pathname)) {
    return {edgeTtl: 31536000, cacheControl: 'public, max-age=31536000, immutable'};
  }
  if (
    pathname.endsWith('.onnx') ||
    /\.onnx\.part\d+$/.test(pathname) || // partes de 15 MB de los ONNX grandes (se verifican por SHA-256 al unirlas)
    pathname.endsWith('.tflite') ||
    pathname.endsWith('.wasm') ||
    pathname.endsWith('.traineddata.gz') ||
    pathname.startsWith('/vendor/')
  ) {
    return {edgeTtl: 86400, cacheControl: 'public, max-age=86400, stale-while-revalidate=604800'};
  }
  if (pathname.startsWith('/models/') || pathname.startsWith('/icons/')) {
    return {edgeTtl: 3600, cacheControl: 'public, max-age=3600, stale-while-revalidate=86400'};
  }
  return {edgeTtl: 60, cacheControl: 'no-cache'};
}

/** Cabeceras de seguridad y CORS opcional para modelos/recursos estáticos. */
export function buildResponseHeaders(upstreamHeaders, pathname, requestOrigin) {
  const headers = new Headers();
  for (const key of ['content-type', 'content-length', 'etag', 'last-modified', 'accept-ranges', 'content-range']) {
    const v = upstreamHeaders.get(key);
    if (v) headers.set(key, v);
  }
  const {cacheControl} = cachePolicy(pathname);
  headers.set('Cache-Control', cacheControl);
  headers.set('X-Content-Type-Options', 'nosniff');
  headers.set('Referrer-Policy', 'no-referrer');
  headers.set('Permissions-Policy', 'camera=(self), microphone=(), geolocation=()');
  headers.set('X-Frame-Options', 'DENY');
  headers.set('Strict-Transport-Security', 'max-age=31536000; includeSubDomains');
  headers.set('X-Axiom-Edge', 'cloudflare');

  const isPublicAsset =
    pathname.startsWith('/models/') ||
    pathname.startsWith('/depth/') ||
    pathname.startsWith('/vendor/') ||
    pathname.startsWith('/assets/');
  if (isPublicAsset && requestOrigin === GITHUB_PAGES_ORIGIN) {
    headers.set('Access-Control-Allow-Origin', GITHUB_PAGES_ORIGIN);
    headers.set('Timing-Allow-Origin', GITHUB_PAGES_ORIGIN);
    headers.set('Vary', 'Origin');
  }
  return headers;
}

export async function handleRequest(request, fetcher = fetch) {
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    return new Response('Método no permitido.', {
      status: 405,
      headers: {Allow: 'GET, HEAD', 'Content-Type': 'text/plain; charset=utf-8', 'X-Axiom-Edge': 'cloudflare'},
    });
  }

  const url = new URL(request.url);
  const target = upstreamUrl(url.pathname);
  if (!target) {
    return new Response('Ruta inválida.', {
      status: 400,
      headers: {'Content-Type': 'text/plain; charset=utf-8', 'X-Axiom-Edge': 'cloudflare'},
    });
  }

  const {edgeTtl} = cachePolicy(url.pathname);
  const forwardHeaders = new Headers();
  const range = request.headers.get('range');
  if (range) forwardHeaders.set('range', range);

  const upstream = await fetcher(target, {
    method: request.method,
    headers: forwardHeaders,
    redirect: 'follow',
    cf: {cacheEverything: true, cacheTtl: edgeTtl},
  });

  const headers = buildResponseHeaders(upstream.headers, url.pathname, request.headers.get('origin'));
  return new Response(request.method === 'HEAD' ? null : upstream.body, {
    status: upstream.status,
    headers,
  });
}

export default {
  fetch(request) {
    return handleRequest(request);
  },
};
