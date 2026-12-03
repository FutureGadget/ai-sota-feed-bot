import assert from 'node:assert/strict';
import test from 'node:test';

import {
  TRANSFER_KEYS,
  NOT_TRANSFERRED,
  countStore,
  decodeTransfer,
  encodeTransfer,
  importTransfer,
  isFreshStore,
  mergeStores,
  readStore,
} from '../web/reader-transfer.js';

const ID_A = 'anon_11111111-1111-4111-8111-111111111111';
const ID_B = 'anon_22222222-2222-4222-8222-222222222222';
const j = (value) => JSON.stringify(value);

function fakeStorage(initial = {}) {
  const map = new Map(Object.entries(initial));
  return {
    getItem: (key) => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    dump: () => Object.fromEntries(map),
  };
}

const rejects = (promise, code) => assert.rejects(promise, (error) => error.message === code);

test('registry and exclusion table never name the same key', () => {
  for (const key of Object.keys(NOT_TRANSFERRED)) assert.ok(!(key in TRANSFER_KEYS), key);
});

test('round trip with CompressionStream', async () => {
  const store = {
    ai_feed_saved_items_v1: j({ a: { title: 'Ünïcode ✓', url: 'https://x.test/a' } }),
    ai_feed_anon_user_id: ID_A,
    not_in_registry: 'dropped',
  };
  const code = await encodeTransfer(store);
  assert.match(code, /^LDT1\.[A-Za-z0-9_-]+$/);
  const { store: back } = await decodeTransfer(code);
  assert.deepEqual(back, { ai_feed_saved_items_v1: store.ai_feed_saved_items_v1, ai_feed_anon_user_id: ID_A });
});

test('round trip without CompressionStream uses LDT0 and decode accepts both', async () => {
  const saved = globalThis.CompressionStream;
  const store = { ai_feed_watchlist_v1: j({ 'gpt-6': { added_at: 'x' } }) };
  const compressed = await encodeTransfer(store);
  globalThis.CompressionStream = undefined;
  try {
    const plain = await encodeTransfer(store);
    assert.match(plain, /^LDT0\./);
    assert.deepEqual((await decodeTransfer(plain)).store, store);
  } finally {
    globalThis.CompressionStream = saved;
  }
  assert.deepEqual((await decodeTransfer(compressed)).store, store);
});

test('decode tolerates whitespace from wrapped pasted codes', async () => {
  const store = { ai_feed_pinned_labels_v1: j(['agents', 'evals']) };
  const code = await encodeTransfer(store);
  const wrapped = ` \n${code.slice(0, 7)}\r\n ${code.slice(7, 20)}\t${code.slice(20)}\n`;
  assert.deepEqual((await decodeTransfer(wrapped)).store, store);
});

test('every error has its own code', async () => {
  await rejects(decodeTransfer(''), 'not_a_code');
  await rejects(decodeTransfer('hello'), 'not_a_code');
  await rejects(decodeTransfer('LDT9.abcd'), 'not_a_code');
  await rejects(decodeTransfer('LDT0.@@@@'), 'damaged');
  const code = await encodeTransfer({ ai_feed_saved_items_v1: j({ a: 1 }) });
  await rejects(decodeTransfer(code.slice(0, code.length - 6)), 'damaged');
  const plain = (payload) => `LDT0.${Buffer.from(JSON.stringify(payload)).toString('base64url')}`;
  await rejects(decodeTransfer(plain({ v: 2, keys: {} })), 'newer_version');
  await rejects(decodeTransfer(plain({ v: 1, keys: { theme: 5 } })), 'damaged');
  await rejects(decodeTransfer(plain({ v: 1 })), 'damaged');
  await rejects(decodeTransfer(plain({ keys: {} })), 'damaged');
  await rejects(decodeTransfer(plain({ v: 1, keys: { ai_feed_saved_items_v1: 'x'.repeat(1024 * 1024 + 1) } })), 'too_large');
});

test('a small code that inflates past 1 MB is too large', async () => {
  const bomb = j({ v: 1, keys: { ai_feed_saved_items_v1: 'a'.repeat(3 * 1024 * 1024) } });
  const stream = new Blob([bomb]).stream().pipeThrough(new CompressionStream('deflate-raw'));
  const bytes = Buffer.from(await new Response(stream).arrayBuffer());
  assert.ok(bytes.length < 20000);
  await rejects(decodeTransfer(`LDT1.${bytes.toString('base64url')}`), 'too_large');
});

test('keys outside the registry are dropped, not fatal', async () => {
  const payload = { v: 1, keys: { theme: 'dark', evil: 'x', ai_feed_visit_session_at: '5' } };
  const { store } = await decodeTransfer(`LDT0.${Buffer.from(j(payload)).toString('base64url')}`);
  assert.deepEqual(store, { theme: 'dark' });
});

test('json: objects join key by key, local wins a clash, arrays join item by item', () => {
  const local = {
    ai_feed_saved_items_v1: j({ a: { title: 'local A' } }),
    ai_feed_pinned_labels_v1: j(['x', 'y']),
    ai_feed_watch_email_v1: j({ slugs: ['one'], at: 'local' }),
  };
  const incoming = {
    ai_feed_saved_items_v1: j({ a: { title: 'incoming A', extra: 1 }, b: { title: 'B' } }),
    ai_feed_pinned_labels_v1: j(['y', 'z']),
    ai_feed_watch_email_v1: j({ slugs: ['two', 'one'], at: 'incoming' }),
  };
  const { next, counts } = mergeStores(local, incoming);
  assert.deepEqual(JSON.parse(next.ai_feed_saved_items_v1), { a: { title: 'local A', extra: 1 }, b: { title: 'B' } });
  assert.deepEqual(JSON.parse(next.ai_feed_pinned_labels_v1), ['x', 'y', 'z']);
  assert.deepEqual(JSON.parse(next.ai_feed_watch_email_v1), { slugs: ['one', 'two'], at: 'local' });
  assert.equal(counts.saved, 1);
});

test('json: unparseable incoming is skipped, unparseable or missing local takes incoming, mismatch keeps local', () => {
  const { next } = mergeStores(
    { ai_feed_saved_items_v1: j({ a: 1 }), ai_feed_hidden_items_v1: '{broken', ai_feed_feedback_v1: j([1]) },
    { ai_feed_saved_items_v1: '{nope', ai_feed_hidden_items_v1: j({ h: 1 }), ai_feed_feedback_v1: j({ f: 1 }), ai_feed_topic_reads_v1: j({ t: 5 }) }
  );
  assert.equal(next.ai_feed_saved_items_v1, j({ a: 1 }));
  assert.deepEqual(JSON.parse(next.ai_feed_hidden_items_v1), { h: 1 });
  assert.deepEqual(JSON.parse(next.ai_feed_feedback_v1), [1]);
  assert.deepEqual(JSON.parse(next.ai_feed_topic_reads_v1), { t: 5 });
});

test('json: __proto__ never moves', () => {
  const { next } = mergeStores({ ai_feed_saved_items_v1: j({ z: 1 }) }, { ai_feed_saved_items_v1: '{"__proto__":{"polluted":1},"a":1}' });
  assert.deepEqual(JSON.parse(next.ai_feed_saved_items_v1), { z: 1, a: 1 });
  assert.equal({}.polluted, undefined);
});

test('watchlist cap keeps local entries first, then incoming, up to 25', () => {
  const slugs = (prefix, n) => Object.fromEntries(Array.from({ length: n }, (_, i) => [`${prefix}${i}`, { seen: 1 }]));
  const { next, counts } = mergeStores(
    { ai_feed_watchlist_v1: j(slugs('l', 20)) },
    { ai_feed_watchlist_v1: j(slugs('i', 20)) }
  );
  const keys = Object.keys(JSON.parse(next.ai_feed_watchlist_v1));
  assert.equal(keys.length, 25);
  assert.deepEqual(keys.slice(0, 20), Object.keys(slugs('l', 20)));
  assert.deepEqual(keys.slice(20), ['i0', 'i1', 'i2', 'i3', 'i4']);
  assert.equal(counts.watch, 5);
});

test('flag: set when either side is set', () => {
  const { next } = mergeStores(
    { ai_feed_onboarding_done_v1: '1' },
    { ai_feed_email_subscribed_v1: '1', ai_feed_subscribe_nudge_done_v1: '0' }
  );
  assert.equal(next.ai_feed_onboarding_done_v1, '1');
  assert.equal(next.ai_feed_email_subscribed_v1, '1');
  assert.equal(next.ai_feed_subscribe_nudge_done_v1, undefined);
});

test('latest: the larger number wins, either way round', () => {
  assert.equal(mergeStores({ ai_feed_last_visit_at: '100' }, { ai_feed_last_visit_at: '200' }).next.ai_feed_last_visit_at, '200');
  assert.equal(mergeStores({ ai_feed_last_visit_at: '300' }, { ai_feed_last_visit_at: '200' }).next.ai_feed_last_visit_at, '300');
  assert.equal(mergeStores({}, { ai_feed_last_visit_at: '200' }).next.ai_feed_last_visit_at, '200');
  assert.equal(mergeStores({ ai_feed_last_visit_at: '5' }, { ai_feed_last_visit_at: 'x' }).next.ai_feed_last_visit_at, '5');
});

test('identity: adopted only on a fresh browser, and only a real reader id', () => {
  const local = { ai_feed_anon_user_id: ID_A };
  assert.equal(mergeStores(local, { ai_feed_anon_user_id: ID_B }, { fresh: false }).next.ai_feed_anon_user_id, ID_A);
  assert.equal(mergeStores(local, { ai_feed_anon_user_id: ID_B }, { fresh: true }).next.ai_feed_anon_user_id, ID_B);
  assert.equal(mergeStores(local, { ai_feed_anon_user_id: 'not-an-id' }, { fresh: true }).next.ai_feed_anon_user_id, ID_A);
  assert.equal(mergeStores({}, { ai_feed_anon_user_id: ID_B }, { fresh: true }).next.ai_feed_anon_user_id, ID_B);
});

test('keep: local when set, else incoming, and only allowed values', () => {
  assert.equal(mergeStores({ theme: 'light' }, { theme: 'dark' }).next.theme, 'light');
  assert.equal(mergeStores({}, { theme: 'dark' }).next.theme, 'dark');
  assert.equal(mergeStores({}, { theme: '<script>' }).next.theme, undefined);
  assert.equal(mergeStores({}, { weekly_view_mode: 'scan' }).next.weekly_view_mode, 'scan');
});

test('counts report only what this import added', () => {
  const { counts } = mergeStores(
    {
      ai_feed_saved_items_v1: j({ a: 1, b: 2 }),
      ai_feed_storyline_follows_v1: j({ s1: 1 }),
    },
    {
      ai_feed_saved_items_v1: j({ b: 2, c: 3, d: 4 }),
      ai_feed_storyline_follows_v1: j({ s1: 1, s2: 2 }),
      ai_feed_watchlist_v1: j({ w1: {}, w2: {} }),
    }
  );
  assert.deepEqual(counts, { saved: 2, watch: 2, follows: 1 });
  assert.deepEqual(countStore({ ai_feed_saved_items_v1: j({ a: 1 }), ai_feed_watchlist_v1: j({ w: 1, x: 1 }) }), { saved: 1, watch: 2, follows: 0 });
});

test('fresh ignores the reader id, the last visit and keys pages write on load', () => {
  assert.equal(isFreshStore({}), true);
  assert.equal(
    isFreshStore({ ai_feed_anon_user_id: ID_A, ai_feed_last_visit_at: '5', ai_feed_editorial_state_v2: j({ schema: 2 }), theme: 'dark' }),
    true
  );
  assert.equal(isFreshStore({ ai_feed_anon_user_id: ID_A, weekly_view_mode: 'scan' }), false);
  assert.equal(isFreshStore({ ai_feed_saved_items_v1: j({ a: 1 }) }), false);
});

test('import into the empty app storage brings the data and the reader id', async () => {
  const safari = fakeStorage({
    ai_feed_saved_items_v1: j({ a: { title: 'A' }, b: { title: 'B' } }),
    ai_feed_watchlist_v1: j({ 'gpt-6': { added_at: 't', seen: 't' } }),
    ai_feed_storyline_follows_v1: j({ loom: { at: 't' } }),
    ai_feed_anon_user_id: ID_A,
    ai_feed_visit_session_at: '999',
  });
  const code = await encodeTransfer(readStore(safari));
  const app = fakeStorage({ ai_feed_anon_user_id: ID_B, ai_feed_editorial_state_v2: j({ schema: 2, baseline: {}, seen: {} }) });
  const { counts, changed } = await importTransfer(code, app);
  assert.deepEqual(counts, { saved: 2, watch: 1, follows: 1 });
  assert.ok(changed >= 4);
  const after = app.dump();
  assert.equal(after.ai_feed_anon_user_id, ID_A);
  assert.equal(after.ai_feed_visit_session_at, undefined);
  assert.deepEqual(Object.keys(JSON.parse(after.ai_feed_saved_items_v1)), ['a', 'b']);
  // A second import changes nothing.
  assert.equal((await importTransfer(code, app)).changed, 0);
});

test('import into a browser the reader already used keeps its reader id', async () => {
  const code = await encodeTransfer({ ai_feed_anon_user_id: ID_A, ai_feed_saved_items_v1: j({ a: 1 }) });
  const used = fakeStorage({ ai_feed_anon_user_id: ID_B, ai_feed_saved_items_v1: j({ z: 1 }) });
  await importTransfer(code, used);
  assert.equal(used.dump().ai_feed_anon_user_id, ID_B);
  assert.deepEqual(Object.keys(JSON.parse(used.dump().ai_feed_saved_items_v1)), ['z', 'a']);
});
