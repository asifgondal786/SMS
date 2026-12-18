// Unified School app-shell service worker.
//
// Scope:
// - Cache only the public application shell (HTML, hashed assets, icons).
// - Never cache API traffic. Responses under /api/ can contain tenant, student
//   and finance data, so they always go straight to the network.
// - Serve the cached shell for navigations when the network is unavailable.
//
// This worker is registered only in production builds; Vite development keeps
// its normal behaviour without a service worker.

const CACHE_NAME = 'unified-school-shell-v3';
const SHELL_URLS = [
  '/manifest.webmanifest',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/maskable-512.png',
];

const OFFLINE_HTML = `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Unified School — offline</title>
<style>
  body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f5f7fb;color:#172033;font-family:system-ui,-apple-system,'Segoe UI',sans-serif}
  main{max-width:32rem;padding:2.5rem;text-align:center}
  .mark{width:72px;height:72px;border-radius:18px;background:#4169e1;color:#fff;display:grid;place-items:center;font-weight:700;font-size:24px;margin:0 auto 1.25rem}
  h1{font-size:1.35rem;margin:0 0 .5rem}
  p{margin:0;color:#5b6b85;line-height:1.55}
</style>
</head>
<body>
<main>
  <div class="mark">US</div>
  <h1>You are offline</h1>
  <p>Unified School needs a connection for school data. Reconnect and reload to continue.</p>
</main>
</body>
</html>`;

// Precache the shell HTML plus the hashed script/style files it references, so
// a first visit is already offline-capable. Hashed assets from older builds are
// removed from the cache so it does not grow with every deploy.
async function precacheShell() {
  try {
    const cache = await caches.open(CACHE_NAME);
    const shellUrls = new Set(SHELL_URLS);
    const assetUrls = new Set();
    let indexCached = false;

    try {
      const indexResponse = await fetch('/', { cache: 'reload' });
      if (indexResponse.ok) {
        const html = await indexResponse.clone().text();
        await cache.put('/', indexResponse.clone());
        indexCached = true;
        const pattern = /(?:src|href)="(\/assets\/[^"]+)"/g;
        let match;
        while ((match = pattern.exec(html)) !== null) assetUrls.add(match[1]);
      }
    } catch {
      // Offline background update: keep serving the previously cached shell.
    }

    const targets = new Set([...shellUrls, ...assetUrls]);
    if (!indexCached) targets.add('/');

    await Promise.allSettled([...targets].map((url) => cache.add(url)));

    const keep = new Set(
      [...targets].map((url) => new URL(url, self.location.origin).href)
    );
    const cachedRequests = await cache.keys();
    await Promise.all(
      cachedRequests
        .filter(
          (request) =>
            new URL(request.url).pathname.startsWith('/assets/') &&
            !keep.has(request.url)
        )
        .map((request) => cache.delete(request))
    );
  } catch {
    // Never block the install on cache bookkeeping; the app still works online.
  }
}

self.addEventListener('install', (event) => {
  // Build a complete new shell cache before activating. skipWaiting plus the
  // page-side controllerchange reload makes an update replace a stale running
  // shell instead of leaving old JavaScript in control after a deploy.
  event.waitUntil(precacheShell().then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys.filter((key) => key !== CACHE_NAME).map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

function isCacheableAsset(pathname) {
  return (
    pathname.startsWith('/assets/') ||
    pathname.startsWith('/icons/') ||
    pathname === '/manifest.webmanifest'
  );
}

function offlineShellResponse() {
  return new Response(OFFLINE_HTML, {
    status: 200,
    headers: { 'Content-Type': 'text/html; charset=utf-8' },
  });
}

// Navigation fallback used when the network is unreachable or when the edge or
// hosting layer answers with a 5xx. A 5xx is not a usable app shell either, so
// the cached shell is served instead and the app can report its own offline or
// error state once it boots.
// `ignoreVary` matters: hosts and preview servers can answer with `Vary:
// Origin`, while module scripts are requested in CORS mode with an `Origin`
// header. Without it a stored copy would never match the real request.
function shellFallback() {
  return caches
    .match('/', { ignoreVary: true })
    .then((cached) => (cached ? fromCache(cached) : offlineShellResponse()));
}

// Rebuild a cached response with only the headers a browser needs. This drops
// `Vary` and `Content-Encoding` metadata left over from the original network
// response, which would otherwise break module/CORS requests and decoding.
function fromCache(response) {
  const headers = new Headers();
  const contentType = response.headers.get('Content-Type');
  if (contentType) headers.set('Content-Type', contentType);
  const contentLength = response.headers.get('Content-Length');
  if (contentLength) headers.set('Content-Length', contentLength);
  headers.set('Cache-Control', 'no-store');
  return new Response(response.body, {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
}

function networkFirstShell(request) {
  return fetch(request, { cache: 'no-store' })
    .then((response) => {
      if (response.ok && response.type === 'basic') {
        const copy = response.clone();
        caches.open(CACHE_NAME).then((cache) => cache.put('/', copy));
        return response;
      }
      if (response.status >= 500) return shellFallback();
      return response;
    })
    .catch(() => shellFallback());
}

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  // API data, health probes, the worker itself and WebSocket upgrades are never
  // served from the shell cache.
  if (
    url.pathname.startsWith('/api/') ||
    url.pathname === '/health' ||
    url.pathname.startsWith('/health/') ||
    url.pathname === '/sw.js'
  ) {
    return;
  }

  if (request.mode === 'navigate') {
    event.respondWith(networkFirstShell(request));
    return;
  }

  if (!isCacheableAsset(url.pathname)) return;

  event.respondWith(
    caches.match(request, { ignoreVary: true }).then((cached) => {
      if (cached) return fromCache(cached);
      return fetch(request)
        .then((response) => {
          if (response.ok) {
            const copy = response.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(
          () => new Response('', { status: 504, statusText: 'Offline' })
        );
    })
  );
});
