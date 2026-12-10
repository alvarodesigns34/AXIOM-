// Pruebas unitarias del Cloudflare Edge Worker (origen dedicado, política de caché, seguridad y validación de rutas).
import test from 'node:test';
import assert from 'node:assert/strict';
import {upstreamUrl, cachePolicy, handleRequest} from '../cloudflare/axiom-edge/worker.js';

test('cloudflare edge: mapea rutas a GitHub Pages y bloquea traversal o rutas corruptas', () => {
  assert.equal(upstreamUrl('/'), 'https://alvarodesigns34.github.io/AXIOM-/');
  assert.equal(upstreamUrl('/models/dinov2s-q8.onnx'), 'https://alvarodesigns34.github.io/AXIOM-/models/dinov2s-q8.onnx');
  assert.equal(
    upstreamUrl('/models/siglip2-b16-vision-q4.onnx.part0'),
    'https://waywemumfoperzdxzmxm.supabase.co/storage/v1/object/public/models/siglip2-b16-vision-q4.onnx.part0',
  );
  assert.equal(upstreamUrl('/depth/model.onnx'), 'https://alvarodesigns34.github.io/AXIOM-/depth/model.onnx');
  assert.equal(upstreamUrl('/../otro-repo/secreto'), null);
  assert.equal(upstreamUrl('/%2e%2e/secreto'), null);
  assert.equal(upstreamUrl('/%E0%A4%A'), null);
});

test('cloudflare edge: aplica caché inmutable en assets, larga en ONNX y fresca en shell/SW', () => {
  assert.equal(cachePolicy('/assets/index-abc123.js').edgeTtl, 31536000);
  assert.match(cachePolicy('/assets/index-abc123.js').cacheControl, /immutable/);
  assert.equal(cachePolicy('/models/siglip2-b16-vision-q4.onnx.part0').edgeTtl, 31536000);
  assert.match(cachePolicy('/models/siglip2-b16-vision-q4.onnx.part0').cacheControl, /immutable/);
  assert.equal(cachePolicy('/depth/model.onnx').edgeTtl, 86400);
  assert.equal(cachePolicy('/models/dinov2s-t3-q8.onnx').edgeTtl, 86400);
  assert.equal(cachePolicy('/models/dinov2s-t3-q8.onnx.part1').edgeTtl, 86400);
  assert.equal(cachePolicy('/depth/model.onnx.part0').edgeTtl, 86400);
  assert.equal(cachePolicy('/models/cabezas/t4-cabeza-v2-2.0.0.json').edgeTtl, 3600);
  assert.equal(cachePolicy('/').cacheControl, 'no-cache');
  assert.equal(cachePolicy('/sw.js').cacheControl, 'no-cache');
});

test('cloudflare edge: añade cabeceras de seguridad, rechaza POST y propaga CORS solo en recursos públicos', async () => {
  const post = await handleRequest(new Request('https://axiom.alvarodesigns34.workers.dev/', {method: 'POST'}));
  assert.equal(post.status, 405);

  const noNet = async () => { throw new Error('no debe salir a red'); };
  const bad = await handleRequest(new Request('https://axiom.alvarodesigns34.workers.dev/%E0%A4%A'), noNet);
  assert.equal(bad.status, 400);

  let seenUrl = '';
  const fakeFetch = async (url) => {
    seenUrl = url;
    return new Response('ok', {status: 200, headers: {'content-type': 'application/octet-stream', 'content-length': '2'}});
  };
  const res = await handleRequest(new Request('https://axiom.alvarodesigns34.workers.dev/depth/model.onnx', {
    headers: {origin: 'https://alvarodesigns34.github.io'},
  }), fakeFetch);

  assert.equal(seenUrl, 'https://alvarodesigns34.github.io/AXIOM-/depth/model.onnx');
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('x-axiom-edge'), 'cloudflare');
  assert.equal(res.headers.get('x-content-type-options'), 'nosniff');
  assert.equal(res.headers.get('x-frame-options'), 'DENY');
  assert.equal(res.headers.get('permissions-policy'), 'camera=(self), microphone=(), geolocation=()');
  assert.equal(res.headers.get('access-control-allow-origin'), 'https://alvarodesigns34.github.io');
});
