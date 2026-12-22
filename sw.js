// Öffnet die App auch ohne Netz: immer zuerst das Netz, nur bei Ausfall der gemerkte Stand. Spielstände werden nie gemerkt.
const LAGER = "fussball-1";
const DATEIEN = ["./", "spiele.json", "wappen.json", "farben.json", "stadien.json", "fotos.json", "symbol.png", "manifest.webmanifest"];
self.addEventListener("install", e => { self.skipWaiting(); e.waitUntil(caches.open(LAGER).then(c => Promise.all(DATEIEN.map(d => c.add(d).catch(() => {}))))); });
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || (u.origin !== location.origin && !/^fonts\.(googleapis|gstatic)\.com$/.test(u.hostname))) return;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const k = r.clone(); caches.open(LAGER).then(c => c.put(e.request, k)); } return r; })
    .catch(() => caches.match(e.request, { ignoreSearch: true }).then(r => r || Response.error())));
});
