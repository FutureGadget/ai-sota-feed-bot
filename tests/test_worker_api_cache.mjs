// The site Worker's API cache: what a reader's browser is told to keep.
import assert from 'node:assert/strict';

const worker = (await import('../worker/src/index.js')).default;

// Cloudflare's cache, as measured on production on 2026-12-06: a copy served
// from it comes back with the zone's browser lifetime added to Cache-Control.
function edgeCache() {
  const stored = new Map();
  return {
    stored,
    async match(request) {
      const hit = stored.get(request.url);
      if (!hit) return undefined;
      const headers = new Headers(hit.headers);
      headers.set('Cache-Control', `max-age=14400, ${headers.get('Cache-Control')}`);
      headers.set('CF-Cache-Status', 'HIT');
      return new Response(hit.body, { status: hit.status, headers });
    },
    async put(request, response) {
      stored.set(request.url, { body: await response.text(), status: response.status, headers: response.headers });
    },
  };
}

async function get(path) {
  const waits = [];
  const response = await worker.fetch(
    new Request(`https://www.llm-digest.com${path}`),
    {},
    { waitUntil: (promise) => waits.push(promise) },
  );
  await Promise.all(waits);
  return response;
}

globalThis.caches = { default: edgeCache() };

const first = await get('/api/client-config');
const second = await get('/api/client-config');

assert.equal(first.status, 200);
assert.equal(first.headers.get('CF-Cache-Status'), null, 'the first reply is not from the cache');
assert.equal(second.headers.get('CF-Cache-Status'), 'HIT', 'the second reply is from the cache');
assert.equal(first.headers.get('Cache-Control'), 's-maxage=300, stale-while-revalidate=3600');
assert.equal(
  second.headers.get('Cache-Control'),
  first.headers.get('Cache-Control'),
  'a cached reply tells the browser what the first reply did',
);
assert.deepEqual(
  [...second.headers.keys()].filter((name) => name.startsWith('x-')),
  [...first.headers.keys()].filter((name) => name.startsWith('x-')),
  'a cached reply carries no header the first reply lacked',
);
assert.equal(await second.text(), await first.text());

console.log('test_worker_api_cache: ok');
