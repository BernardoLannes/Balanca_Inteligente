const CACHE_NAME = "balanca-inteligente-v3";
const STATIC_ASSETS = [
  "/static/icon-192.png",
  "/static/icon.png",
  "/static/favicon.png",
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

  // Nunca intercepta SSE ou requisições fora da origem
  if (url.origin !== self.location.origin || url.pathname === "/api/stream") return;

  // API sempre network-only
  if (url.pathname.startsWith("/api/")) return;

  // Navegação (incluindo start_url "/"): sempre network-first com fallback offline
  // (atende ao requisito obrigatório do Chrome WebAPK sem servir cache desatualizado de auth)
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).catch(
        () =>
          new Response(
            "<!doctype html><html lang='pt-BR'><body style='background:#0b1120;color:#f1f5f9;font-family:sans-serif;display:grid;place-items:center;min-height:100vh;text-align:center'><div><h2>Sem conexão com o CasaOS</h2><p>Verifique sua internet e tente novamente.</p></div></body></html>",
            { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
          )
      )
    );
    return;
  }

  // Demais estáticos: network-first com fallback em cache
  event.respondWith(
    fetch(req).catch(() => caches.match(req))
  );
});
