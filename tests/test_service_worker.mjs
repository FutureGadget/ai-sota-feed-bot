import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// web/sw.js must be invisible while the network works: the site deploys every
// two hours, so a stale page or data file would reach readers. These tests run
// the real worker in a sandbox with a fake network and cache storage.

const SOURCE = fs.readFileSync(new URL('../web/sw.js', import.meta.url), 'utf8');
const CACHE_NAME = `ld-offline-${/const VERSION = '([^']+)'/.exec(SOURCE)[1]}`;
const ORIGIN = 'https://www.llm-digest.com';

function boot({ offline = false } = {}) {
  const listeners = {};
  const stores = new Map();
  const network = [];
  const state = { claimed: false, skipped: false, preload: false };
  const store = (name) => {
    if (!stores.has(name)) stores.set(name, new Map());
    return stores.get(name);
  };
  const cacheFor = (name) => ({
    addAll: async (requests) => {
      for (const request of requests) {
        const response = await sandbox.fetch(request);
        store(name).set(new URL(request.url, ORIGIN).pathname, response);
      }
    },
  });
  const sandbox = {
    URL,
    Response,
    // A worker resolves a relative request URL against its own location.
    Request: class extends Request { constructor(input, init) { super(typeof input === 'string' ? new URL(input, ORIGIN).href : input, init); } },
    self: {
      location: new URL(`${ORIGIN}/sw.js`),
      addEventListener: (type, fn) => { listeners[type] = fn; },
      skipWaiting: async () => { state.skipped = true; },
      clients: { claim: async () => { state.claimed = true; } },
      registration: { navigationPreload: { enable: async () => { state.preload = true; } } },
    },
    caches: {
      open: async (name) => cacheFor(name),
      keys: async () => [...stores.keys()],
      delete: async (name) => stores.delete(name),
      match: async (path, { cacheName }) => stores.get(cacheName)?.get(path)?.clone(),
    },
    fetch: async (request) => {
      const url = new URL(typeof request === 'string' ? request : request.url, ORIGIN);
      network.push(url.pathname);
      if (offline) throw new TypeError('Failed to fetch');
      return new Response(`network:${url.pathname}`, { status: url.pathname === '/boom' ? 500 : 200 });
    },
  };
  sandbox.globalThis = sandbox;
  vm.runInNewContext(SOURCE, sandbox);
  const dispatch = async (type, extra = {}) => {
    let pending;
    listeners[type]({ ...extra, waitUntil: (p) => { pending = p; }, respondWith: (p) => { pending = p; } });
    return pending === undefined ? undefined : pending;
  };
  return { sandbox, stores, network, state, dispatch, listeners };
}

const navigation = (path) => ({ request: { mode: 'navigate', url: `${ORIGIN}${path}` }, preloadResponse: Promise.resolve(undefined) });
const text = async (response) => response.text();

async function installed(options) {
  const worker = boot();
  await worker.dispatch('install');
  worker.network.length = 0;
  if (options?.offline) {
    const offline = boot({ offline: true });
    offline.stores.set([...worker.stores.keys()][0], worker.stores.values().next().value);
    return offline;
  }
  return worker;
}

test('install precaches the four offline pages and takes over', async () => {
  const worker = boot();
  await worker.dispatch('install');
  assert.deepEqual([...worker.stores.get(CACHE_NAME).keys()].sort(), ['/ko/offline', '/offline', '/ru/offline', '/zh-tw/offline']);
  assert.equal(worker.state.skipped, true);
});

test('activate drops every other cache, enables preload and claims clients', async () => {
  const worker = boot();
  worker.stores.set('ld-offline-0', new Map());
  worker.stores.set('something-else', new Map());
  await worker.dispatch('install');
  await worker.dispatch('activate');
  assert.deepEqual([...worker.stores.keys()], [CACHE_NAME]);
  assert.equal(worker.state.claimed, true);
  assert.equal(worker.state.preload, true);
});

test('an online navigation comes from the network, every time, and nothing is cached', async () => {
  const worker = await installed();
  const before = JSON.stringify([...worker.stores.get(CACHE_NAME).keys()]);
  const first = await text(await worker.dispatch('fetch', navigation('/daily')));
  const second = await text(await worker.dispatch('fetch', navigation('/daily')));
  assert.equal(first, 'network:/daily');
  assert.equal(second, 'network:/daily');
  assert.deepEqual(worker.network, ['/daily', '/daily']);
  assert.equal(JSON.stringify([...worker.stores.get(CACHE_NAME).keys()]), before);
});

test('navigation preload is used when the browser started one', async () => {
  const worker = await installed();
  const event = { ...navigation('/'), preloadResponse: Promise.resolve(new Response('preloaded')) };
  assert.equal(await text(await worker.dispatch('fetch', event)), 'preloaded');
  assert.deepEqual(worker.network, []);
});

test('a non-OK response is returned as it came, not replaced by the offline page', async () => {
  const worker = await installed();
  const response = await worker.dispatch('fetch', navigation('/boom'));
  assert.equal(response.status, 500);
  assert.equal(await text(response), 'network:/boom');
});

test('a network error serves the offline page of the path language', async () => {
  const worker = await installed({ offline: true });
  for (const [path, expected] of [
    ['/', '/offline'],
    ['/daily/2026-12-03', '/offline'],
    ['/ko', '/ko/offline'],
    ['/ko/daily', '/ko/offline'],
    ['/ru/weekly', '/ru/offline'],
    ['/zh-tw/', '/zh-tw/offline'],
    ['/korea', '/offline'],
  ]) {
    assert.equal(await text(await worker.dispatch('fetch', navigation(path))), `network:${expected}`, path);
  }
});

test('only same-origin navigations are intercepted', async () => {
  const worker = await installed();
  const calls = [];
  worker.listeners.fetch({ request: { mode: 'cors', url: `${ORIGIN}/api/feed` }, respondWith: () => calls.push('api') });
  worker.listeners.fetch({ request: { mode: 'no-cors', url: `${ORIGIN}/ui.css` }, respondWith: () => calls.push('css') });
  worker.listeners.fetch({ request: { mode: 'navigate', url: 'https://example.com/' }, respondWith: () => calls.push('other-origin') });
  assert.deepEqual(calls, []);
});
