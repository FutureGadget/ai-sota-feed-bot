// Offline fallback for page navigations. Nothing else.
//
// The site deploys every two hours, so this worker never answers from a cache
// while the network works: a navigation always goes to the network (or the
// navigation preload of that same request), and every other request is not
// intercepted at all. Only a thrown network error falls back to the offline
// page for the path's language. A non-OK response is returned as it came.
//
// VERSION is a hash of the four generated offline pages, so a changed page
// changes this file and the browser installs a new worker that re-fetches
// them. tests/test_offline_page.py fails until it matches.
//
// Deploy-side kill switch: ship a sw.js that unregisters itself (see the
// 2026-12-03 decision log entry). Reader-side kill switch: open any page with
// ?sw=off (web/site-chrome.js).

const VERSION = 'f017978c86';
const CACHE = `ld-offline-${VERSION}`;
const OFFLINE_PAGES = ['/offline', '/ko/offline', '/ru/offline', '/zh-tw/offline'];

function offlinePathFor(pathname) {
  const match = /^\/(ko|ru|zh-tw)(?:\/|$)/.exec(pathname);
  return match ? `/${match[1]}/offline` : '/offline';
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(OFFLINE_PAGES.map((path) => new Request(path, { cache: 'reload' }))))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if (name !== CACHE) await caches.delete(name);
      }
      if (self.registration.navigationPreload) await self.registration.navigationPreload.enable();
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.mode !== 'navigate') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  event.respondWith(
    (async () => {
      try {
        return (await event.preloadResponse) || (await fetch(request));
      } catch {
        const page =
          (await caches.match(offlinePathFor(url.pathname), { cacheName: CACHE })) ||
          (await caches.match('/offline', { cacheName: CACHE }));
        return page || Response.error();
      }
    })(),
  );
});
