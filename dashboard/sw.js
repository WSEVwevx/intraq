// INTRAQ service worker: makes the site installable as an app. Network first for everything, so prices and
// levels are always fresh; the last copy of the page and its files is kept only for when there is no
// connection at all.
const CACHE = "gexpro-v4";      // renaming clears the old copies once (v3 still held cockpit.js and heatmap.js uncut: old and new files do not mix)
self.addEventListener("install", e => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const req = e.request, url = new URL(req.url);
  // other sites, live data and the developer dashboard go past it: none of them is stored, and a question the page has ended is over
  if(req.method !== "GET" || url.origin !== location.origin || /\/(api|data|dev)\//.test(url.pathname)) return;
  e.respondWith(fetch(req).then(res => {
    if(res.ok){ const copy = res.clone(); caches.open(CACHE).then(c => c.put(url.origin + url.pathname, copy)); }   // one copy per file, not per deploy
    return res;
  }).catch(() => caches.match(req, {ignoreSearch: true})));
});
