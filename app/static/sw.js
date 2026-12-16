const CACHE_NAME = "quiron-v4";
const STATIC_ASSETS = [
  "/static/icon-192.png",
  "/static/icon.png",
  "/static/favicon.png",
  "/static/brand/quiron-light-sage.png",
  "/static/brand/quiron-light-sand.png",
  "/static/brand/quiron-dark-graphite.png",
  "/static/brand/quiron-dark-amber.png",
  "/static/manifest.json"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);

  if (url.origin !== self.location.origin || url.pathname === "/api/stream") return;
  if (url.pathname.startsWith("/api/")) return;

  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).catch(
        () =>
          new Response(
            "<!doctype html><html lang='pt-BR'><body style='background:#f7f7f5;color:#141618;font-family:Inter,sans-serif;display:grid;place-items:center;min-height:100vh;text-align:center'><div><h2>Sem conexão com o servidor</h2><p>Verifique sua rede e tente novamente.</p></div></body></html>",
            { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
          )
      )
    );
    return;
  }

  event.respondWith(
    fetch(req).catch(() => caches.match(req))
  );
});
