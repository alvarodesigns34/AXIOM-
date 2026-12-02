const prefix = 'axiom:' + self.registration.scope + ':';
const version = prefix + '__VERSION__';
const assets = __ASSETS__;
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
    return (await cache.match(key)) || fetch(request);
  }));
});
