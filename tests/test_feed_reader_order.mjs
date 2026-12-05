import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { GET } from '../api/feed.js';

const BRIEF_QUERY = {
  from: '2026-10-24T00:00:00Z',
  to: '2026-10-24T12:00:00Z',
  window: 'arrival',
  label: 'brief',
  limit: '200',
};

async function invoke(query) {
  const url = new URL('https://example.test/api/feed');
  for (const [key, value] of Object.entries(query)) url.searchParams.set(key, value);
  const res = await GET(new Request(url));
  return { status: res.status, body: await res.json() };
}

function writeJson(file, payload) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(payload));
}

// Five Hacker News stories (the community cap is four, so the fifth is served
// under the fold) and two first-party stories, in utility order.
function ledgerCards(labels = {}) {
  const rows = [
    ['hn1', 'hackernews_ai', 7],
    ['hn2', 'hackernews_ai', 6.5],
    ['blog1', 'openai_blog', 6],
    ['hn3', 'hackernews_ai', 5.5],
    ['hn4', 'hackernews_ai', 5],
    ['hn5', 'hackernews_ai', 4.5],
    ['blog2', 'openai_blog', 4],
  ];
  return rows.map(([id, source, utility]) => ({
    story_key: `story:${id}`,
    id,
    url: `https://example.com/${id}`,
    title: `Story ${id}`,
    source,
    type: 'news',
    llm_category: 'platform',
    v2_slot: 'community_signal',
    published: '2026-10-24T00:00:00Z',
    admitted_at: '2026-10-24T09:00:00Z',
    first_seen: '2026-10-24T09:00:00Z',
    last_seen: '2026-10-24T09:00:00Z',
    utility,
    judge_score: 0.8,
    ...(labels[id]
      ? {
          reader: { job: labels[id][0], distance: 'core', evidence: 'numbers', use: 'apply', rubric: 'r1' },
          reader_score: labels[id][1],
        }
      : {}),
  }));
}

function withLedger(t, cards) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'feed-reader-order-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  writeJson(path.join(tmp, 'data', 'brief', '2026-10-24.json'), {
    schema_version: 1,
    date: '2026-10-24',
    updated_at: '2026-10-24T10:00:00Z',
    items: Object.fromEntries(cards.map((c) => [c.story_key, c])),
  });
  writeJson(path.join(tmp, 'data', 'processed', 'runs_index.json'), [
    { run_at: '2026-10-24T09:00:00Z', path: '2026/10/run.json', item_count: 7 },
  ]);
  process.chdir(tmp);
}

const ids = (body) => body.items.map((it) => it.id);
const SERVED = ['hn1', 'hn2', 'blog1', 'hn3', 'blog2', 'hn4', 'hn5'];

test('the default Brief ignores reader labels and carries no reader fields', async (t) => {
  withLedger(t, ledgerCards({ hn5: ['proven', 0.9], blog2: ['changed', 0.8] }));
  const { status, body } = await invoke(BRIEF_QUERY);
  assert.equal(status, 200);
  assert.deepEqual(ids(body), SERVED);
  assert.equal(body.items.at(-1).beyond_cap, true, 'the fifth Hacker News story is served under the fold');
  assert.ok(!('order' in body) && !('reader_labelled' in body));
  for (const it of body.items) {
    assert.ok(!('served_rank' in it) && !('reader_seat' in it) && !('served_beyond_cap' in it));
  }
});

test('order=reader with no labelled card returns the served order unchanged', async (t) => {
  withLedger(t, ledgerCards());
  const served = await invoke(BRIEF_QUERY);
  const { body } = await invoke({ ...BRIEF_QUERY, order: 'reader' });
  assert.equal(body.order, 'reader');
  assert.equal(body.reader_labelled, 0);
  assert.deepEqual(ids(body), ids(served.body));
  assert.deepEqual(body.items.map((it) => it.beyond_cap), served.body.items.map((it) => it.beyond_cap));
  assert.deepEqual(body.items.map((it) => it.served_rank), [1, 2, 3, 4, 5, 6, 7]);
  assert.ok(body.items.every((it) => it.reader_seat === 'unlabelled'));
});

test('order=reader with some labelled cards lifts them, folded ones included', async (t) => {
  withLedger(t, ledgerCards({ hn5: ['proven', 0.9], blog2: ['changed', 0.8], hn1: ['noise', 0.01] }));
  const { body } = await invoke({ ...BRIEF_QUERY, order: 'reader' });
  assert.deepEqual(ids(body), ['hn5', 'blog2', 'hn1', 'hn2', 'blog1', 'hn3', 'hn4']);
  assert.equal(body.reader_labelled, 3);
  const hn5 = body.items[0];
  assert.equal(hn5.served_rank, 7);
  assert.equal(hn5.served_beyond_cap, true);
  assert.equal(hn5.beyond_cap, false, 'a composed seat is never under the fold');
  assert.equal(hn5.reader_seat, 'proven');
  assert.equal(body.items[2].reader_seat, 'ranked');
  assert.equal(body.total_items, 7);
});

test('order=reader with every card labelled orders all of them by score', async (t) => {
  const scores = { hn1: 0.1, hn2: 0.7, blog1: 0.6, hn3: 0.5, hn4: 0.4, hn5: 0.9, blog2: 0.3 };
  withLedger(t, ledgerCards(Object.fromEntries(Object.entries(scores).map(([id, s]) => [id, ['proven', s]]))));
  const { body } = await invoke({ ...BRIEF_QUERY, order: 'reader' });
  assert.deepEqual(ids(body), ['hn5', 'hn2', 'blog1', 'hn3', 'hn4', 'blog2', 'hn1']);
  assert.equal(body.reader_labelled, 7);
  assert.ok(body.items.every((it) => it.beyond_cap === false));
});

test('order=reader outside the Brief lens is ignored', async (t) => {
  withLedger(t, ledgerCards({ hn5: ['proven', 0.9] }));
  const { label, ...noLens } = BRIEF_QUERY;
  const plain = await invoke(noLens);
  const { body } = await invoke({ ...noLens, order: 'reader' });
  assert.ok(!('order' in body));
  assert.deepEqual(ids(body), ids(plain.body));
});
