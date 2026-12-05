import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { GET } from '../api/feed.js';

// The Brief ledger stamps `reader` and `reader_score` on a card (pipeline/
// brief_ledger.py). The feed serves them as they are and orders the Brief
// exactly as it does without them.

const READER = { job: 'changed', distance: 'core', measured: 0.2, actionable: 0.9, rubric: 'reader-v1' };

function card(n, extra = {}) {
  const url = `https://example.com/${n}`;
  return {
    story_key: `story:${url}`,
    id: url,
    url,
    title: `Story ${n}`,
    source: `blog_${n}`,
    source_role: 'practitioner',
    type: 'news',
    llm_category: 'platform',
    v2_slot: 'practitioner_analysis',
    published: '2026-10-24T00:00:00Z',
    admitted_at: '2026-10-24T09:00:00Z',
    first_seen: '2026-10-24T09:00:00Z',
    last_seen: '2026-10-24T09:00:00Z',
    utility: 10 - n,
    judge_score: 0.9,
    summary_1line: '',
    why_it_matters: '',
    also_covered: [],
    ...extra,
  };
}

async function brief(root, cards) {
  fs.rmSync(path.join(root, 'data'), { recursive: true, force: true });
  const file = path.join(root, 'data', 'brief', '2026-10-24.json');
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({ date: '2026-10-24', updated_at: '2026-10-24T10:00:00Z', items: Object.fromEntries(cards.map((c) => [c.story_key, c])) })
  );
  const url = new URL('https://example.test/api/feed');
  url.searchParams.set('from', '2026-10-24T00:00:00Z');
  url.searchParams.set('to', '2026-10-24T23:59:59Z');
  url.searchParams.set('window', 'arrival');
  url.searchParams.set('label', 'brief');
  const res = await GET(new Request(url));
  assert.equal(res.status, 200);
  const body = await res.json();
  assert.ok(body.ledger, 'served from the ledger');
  return body.items;
}

test('a ledger card reaches /api/feed with its reader labels and reader_score', async (t) => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'feed-reader-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  process.chdir(tmp);

  const items = await brief(tmp, [
    card(1, { reader: READER, reader_score: 0.9025 }),
    card(2, { reader: { ...READER, job: 'noise', stale: 0.5 }, reader_score: 0.0113 }),
    card(3),
  ]);
  const byTitle = Object.fromEntries(items.map((it) => [it.title, it]));
  assert.deepEqual(byTitle['Story 1'].reader, READER);
  assert.equal(byTitle['Story 1'].reader_score, 0.9025);
  assert.equal(byTitle['Story 2'].reader.stale, 0.5);
  assert.equal(byTitle['Story 2'].reader_score, 0.0113);
  assert.equal('reader' in byTitle['Story 3'], false);
  assert.equal('reader_score' in byTitle['Story 3'], false);
});

test('reader fields do not move the served order', async (t) => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'feed-reader-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  process.chdir(tmp);

  const plain = [1, 2, 3, 4, 5, 6].map((n) => card(n));
  // The reader score runs against the served order: the last card scores highest.
  const labelled = plain.map((c, i) => ({
    ...c,
    reader: { ...READER, job: i % 2 ? 'proven' : 'noise' },
    reader_score: (i + 1) / 10,
  }));
  const before = (await brief(tmp, plain)).map((it) => it.title);
  const after = (await brief(tmp, labelled)).map((it) => it.title);
  assert.equal(before.length, 6);
  assert.deepEqual(after, before);
});
