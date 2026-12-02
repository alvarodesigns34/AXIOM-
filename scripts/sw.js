const prefix = 'axiom:' + self.registration.scope + ':';
const version = prefix + '__VERSION__';
const assets = __ASSETS__;
const optional = new Set(__OPTIONAL__.map(path=>new URL(path,self.registration.scope).href));
self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll(assets)));
});
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith(prefix) && key !== version)
    .map(key => caches.delete(key)))));
});
self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.method !== 'GET' || !request.url.startsWith(self.registration.scope)) return;
  event.respondWith(caches.open(version).then(async cache => {
    const key = request.mode === 'navigate' ? './index.html' : request;
    const cached = await cache.match(key);
    if (cached) return cached;
    const response = await fetch(request);
    if (optional.has(request.url) && response.ok) {
      await cache.put(request,response.clone()).catch(()=>{});
    }
    return response;
  }));
});
