// The site Worker asks the asset layer for each routed page by the path that
// html_handling "auto-trailing-slash" serves it at. Asking for /web/X.html
// would get a redirect to /web/X, which the Worker would pass to the reader.
import assert from 'node:assert/strict';

const worker = (await import('../worker/src/index.js')).default;

const asked = [];
const env = {
  ASSETS: {
    async fetch(request) {
      const url = new URL(request.url);
      asked.push(`${url.pathname}${url.search}`);
      return new Response('page', { status: 200, headers: { 'Content-Type': 'text/html' } });
    },
  },
};

async function assetFor(path) {
  asked.length = 0;
  const response = await worker.fetch(new Request(`https://www.llm-digest.com${path}`), env, { waitUntil() {} });
  assert.equal(response.status, 200, path);
  assert.equal(asked.length, 1, path);
  return asked[0];
}

// X/index.html is served at X/.
assert.equal(await assetFor('/'), '/web/');
assert.equal(await assetFor('/ko'), '/web/ko/');
assert.equal(await assetFor('/ko/'), '/web/ko/');
assert.equal(await assetFor('/daily'), '/web/daily/');
assert.equal(await assetFor('/skills'), '/web/skills/');
// X.html is served at X, also where X/index.html exists (daily.html, daily/).
assert.equal(await assetFor('/daily/latest'), '/web/daily');
assert.equal(await assetFor('/weekly/latest'), '/web/weekly');
assert.equal(await assetFor('/models/compare'), '/web/models-compare');
assert.equal(await assetFor('/storylines'), '/web/storyline');
assert.equal(await assetFor('/playbook/lab/some-record'), '/web/playbook-lab');
// A leaf page normally never reaches the Worker; when its file is missing the
// row still asks for it, and the asset layer answers 404.
assert.equal(await assetFor('/story/0001057cafdd5edc'), '/web/story/0001057cafdd5edc');
// Files that are not HTML keep their names, and the query is passed on.
assert.equal(await assetFor('/sitemap.xml'), '/web/sitemap.xml');
assert.equal(await assetFor('/robots.txt'), '/web/robots.txt');
assert.equal(await assetFor('/?item=x&utm_source=story'), '/web/?item=x&utm_source=story');

console.log('test_worker_page_routes: ok');
