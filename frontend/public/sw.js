/*
 * TaskFlow service worker.
 *
 * Hand-written on purpose (no bundler plugin, no extra dependencies). It is
 * copied verbatim into `dist/` by Vite's `public/` handling and registered by
 * `src/pwa/useServiceWorker.ts` in production builds only, so the dev server
 * and Playwright e2e runs never load it.
 *
 * Responsibilities:
 * - Precache the app shell (index.html, offline.html, manifest, icons).
 * - Keep the cache self-maintained: hashed build assets are added at runtime
 *   through stale-while-revalidate, and every deploy bumps CACHE_VERSION so
 *   stale caches are deleted on activate.
 * - Never touch API calls: only same-origin static GET requests.
 * - Fall back to offline.html when a navigation fails while the browser is
 *   offline.
 */

const CACHE_VERSION = 'v1';
const SHELL_CACHE = `taskflow-shell-${CACHE_VERSION}`;
const OFFLINE_URL = '/offline.html';

const PRECACHE_URLS = [
  '/',
  '/index.html',
  OFFLINE_URL,
  '/manifest.webmanifest',
  '/icons/icon-192.svg',
  '/icons/icon-512.svg',
  '/icons/icon-maskable-192.svg',
  '/icons/icon-maskable-512.svg',
];

/* Anything that talks to the backend must never be cached here. */
const API_PATTERN = /\/api\//;

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(SHELL_CACHE);
      await cache.addAll(PRECACHE_URLS);
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const keys = await caches.keys();
      await Promise.all(keys.filter((key) => key !== SHELL_CACHE).map((key) => caches.delete(key)));
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;

  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);

  // Same-origin static assets only: API traffic goes straight to the network.
  if (url.origin !== self.location.origin || API_PATTERN.test(url.pathname)) {
    return;
  }

  if (request.mode === 'navigate') {
    event.respondWith(handleNavigation(request));
    return;
  }

  event.respondWith(staleWhileRevalidate(request));
});

async function handleNavigation(request) {
  try {
    const response = await fetch(request);
    if (response.ok) {
      const cache = await caches.open(SHELL_CACHE);
      // Refresh the shell entry so revisits keep the latest markup.
      await cache.put('/index.html', response.clone());
    }
    return response;
  } catch (error) {
    if (self.navigator.onLine) {
      throw error;
    }
    return offlineFallback();
  }
}

async function offlineFallback() {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(OFFLINE_URL, { ignoreSearch: true });
  if (cached) {
    return cached;
  }
  return new Response(
    '<!doctype html><meta charset="utf-8"><title>TaskFlow</title><p>You are offline.</p>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' }, status: 503 },
  );
}

async function staleWhileRevalidate(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request, { ignoreVary: true });

  const network = fetch(request)
    .then((response) => {
      if (response.ok) {
        // Self-maintained cache: remember hashed build assets as they are
        // requested so the next offline visit can serve them.
        cache.put(request, response.clone()).catch(() => {});
      }
      return response;
    })
    .catch(() => undefined);

  if (cached) {
    return cached;
  }

  const fresh = await network;
  if (fresh) {
    return fresh;
  }
  return new Response('', { status: 504, statusText: 'Offline' });
}
