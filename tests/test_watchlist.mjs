import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

// web/watchlist.js is a browser script; without a document it only publishes
// its pure helpers on globalThis.
await import('../web/watchlist.js');
const { matchEntities, normalize, unseenItems } = globalThis.llmDigestWatch;

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url), 'utf8'));
const { entities } = read('../web/watch-data.json');
const { cases } = read('./fixtures/watch_match_cases.json');

test('browser matcher agrees with pipeline/watch.py on the shared cases', () => {
  for (const c of cases) {
    assert.deepEqual(matchEntities(c.title, c.source, entities), c.expect, c.title);
  }
});

test('normalize keeps inner dots and drops sentence dots', () => {
  assert.equal(normalize('Z.ai ships GLM-5.5.'), ' z.ai ships glm 5.5 ');
});

test('published entities carry what the browser needs', () => {
  assert.ok(entities.length >= 10);
  for (const e of entities) {
    assert.match(e.slug, /^[a-z0-9][a-z0-9-]{0,99}$/);
    assert.ok(e.label && ['tool', 'model', 'topic'].includes(e.kind));
    for (const item of e.items) {
      assert.match(item.sid, /^[0-9a-f]{16}$/);
      assert.equal(item.url, undefined);
    }
  }
});

test('unseen items are those after the seen mark, capped at a week', () => {
  const now = Date.parse('2026-11-10T12:00:00Z');
  const entity = { items: [
    { sid: 'a', first_seen: '2026-11-10T06:00:00+00:00' },
    { sid: 'b', first_seen: '2026-11-08T00:00:00+00:00' },
    { sid: 'c', first_seen: '2026-11-01T00:00:00+00:00' },
  ] };
  assert.deepEqual(unseenItems(entity, '2026-11-09T00:00:00Z', now).map((i) => i.sid), ['a']);
  // A reader away for a month sees the last week, not the whole backlog.
  assert.deepEqual(unseenItems(entity, '2026-10-01T00:00:00Z', now).map((i) => i.sid), ['a', 'b']);
  assert.deepEqual(unseenItems(entity, '', now).map((i) => i.sid), ['a', 'b']);
});

// The home module, run against a stub page: `stored` is the reader's
// ai_feed_watchlist_v1 value. Resolves with the #watchHome element.
async function renderHomeModule(stored) {
  const { runInNewContext } = await import('node:vm');
  const source = readFileSync(new URL('../web/watchlist.js', import.meta.url), 'utf8');
  const slot = { hidden: true, querySelector: () => null, replaceChildren() {} };
  const root = {
    hidden: true,
    innerHTML: '',
    querySelector: (selector) => (selector === '.watch-email-slot' && root.innerHTML ? slot : null),
    replaceChildren() { root.innerHTML = ''; },
  };
  const hour = 3600 * 1000;
  const catalog = { entities: [
    { slug: 'claude-code', label: 'Claude Code', kind: 'tool', count: 2, terms: ['claude code'], items: [
      { sid: 'a'.repeat(16), title: 'Claude Code ships hooks', first_seen: new Date(Date.now() - hour).toISOString() },
    ] },
    { slug: 'vllm', label: 'vLLM', kind: 'tool', count: 1, terms: ['vllm'], items: [] },
  ] };
  const storage = { ai_feed_watchlist_v1: stored === undefined ? null : JSON.stringify(stored) };
  const context = {
    localStorage: { getItem: (key) => storage[key] ?? null, setItem: (key, value) => { storage[key] = value; } },
    fetch: async (url) => (url === '/watch-data.json' ? { ok: true, json: async () => catalog } : { ok: false }),
    document: {
      readyState: 'complete',
      getElementById: (id) => (id === 'watchHome' ? root : null),
      querySelector: () => null,
      querySelectorAll: () => [],
      addEventListener() {},
    },
  };
  context.window = context;
  context.globalThis = context;
  runInNewContext(source, context);
  for (let i = 0; i < 5; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  return root;
}

test('a reader who watches nothing sees no watch module on the home page', async () => {
  for (const stored of [undefined, {}]) {
    const root = await renderHomeModule(stored);
    assert.equal(root.hidden, true);
    assert.equal(root.innerHTML, '');
  }
});

test('a reader with unseen stories sees them with Mark seen and Edit', async () => {
  const root = await renderHomeModule({ 'claude-code': { added_at: '2026-01-01T00:00:00Z', seen: '2026-01-01T00:00:00Z' } });
  assert.equal(root.hidden, false);
  assert.match(root.innerHTML, /Your watchlist/);
  assert.match(root.innerHTML, /1 new/);
  assert.match(root.innerHTML, /Claude Code ships hooks/);
  assert.match(root.innerHTML, /data-watch-seen>Mark seen</);
  assert.match(root.innerHTML, /data-watch-edit aria-expanded="false">Edit</);
});

test('a reader with nothing new sees one quiet line', async () => {
  const root = await renderHomeModule({ vllm: { added_at: '2026-01-01T00:00:00Z', seen: new Date().toISOString() } });
  assert.equal(root.hidden, false);
  assert.match(root.innerHTML, /Nothing new in 1 watched/);
  assert.doesNotMatch(root.innerHTML, /Mark seen/);
  assert.doesNotMatch(root.innerHTML, /watch-row/);
});
