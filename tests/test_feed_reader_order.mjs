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

// Five Hacker News stories (one more than the community source cap) and two
// first-party stories. Each is admitted a minute after the one before it.
const ROWS = [
  ['hn1', 'hackernews_ai'],
  ['hn2', 'hackernews_ai'],
  ['blog1', 'openai_blog'],
  ['hn3', 'hackernews_ai'],
  ['hn4', 'hackernews_ai'],
  ['hn5', 'hackernews_ai'],
  ['blog2', 'openai_blog'],
];

function ledgerCards(labels = {}) {
  return ROWS.map(([id, source], i) => {
    const at = `2026-10-24T09:0${i}:00Z`;
    const label = labels[id];
    return {
      story_key: `story:${id}`,
      id,
      url: `https://example.com/${id}`,
      title: `Story ${id}`,
      source,
      type: 'news',
      llm_category: 'platform',
      v2_slot: 'community_signal',
      published: '2026-10-24T00:00:00Z',
      admitted_at: at,
      first_seen: at,
      last_seen: at,
      utility: label ? label[1] : 0,
      judge_score: 0.8,
      ...(label
        ? {
            reader: { job: label[0], distance: 'core', measured: 0.9, actionable: 0.6, rubric: 'r1' },
            reader_score: label[1],
          }
        : {}),
    };
  });
}

function withLedger(t, cards, extraFiles = {}) {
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
    { run_at: '2026-10-24T09:00:00Z', path: '2026/10/run.json', item_count: cards.length },
  ]);
  for (const [rel, payload] of Object.entries(extraFiles)) writeJson(path.join(tmp, 'data', rel), payload);
  process.chdir(tmp);
}

const ids = (body) => body.items.map((it) => it.id);
const NEWEST_FIRST = ['blog2', 'hn5', 'hn4', 'hn3', 'blog1', 'hn2', 'hn1'];

test('with no labelled card the Brief is every card, newest first, with no caps', async (t) => {
  withLedger(t, ledgerCards());
  const { status, body } = await invoke(BRIEF_QUERY);
  assert.equal(status, 200);
  assert.deepEqual(ids(body), NEWEST_FIRST);
  assert.equal(body.reader_labelled, 0);
  assert.equal(body.total_items, 7);
  for (const it of body.items) {
    assert.equal(it.reader_seat, 'unlabelled');
    assert.ok(!('beyond_cap' in it) && !('cap_reason' in it), 'the Brief has no fold flag');
  }
});

test('with some labelled cards the seated lead, then the unlabelled newest first, then the noise', async (t) => {
  withLedger(t, ledgerCards({ hn5: ['proven', 0.9], blog2: ['changed', 0.8], hn1: ['noise', 0.01] }));
  const { body } = await invoke(BRIEF_QUERY);
  assert.deepEqual(ids(body), ['hn5', 'blog2', 'hn4', 'hn3', 'blog1', 'hn2', 'hn1']);
  assert.equal(body.reader_labelled, 3);
  assert.deepEqual(body.items.map((it) => it.reader_seat), ['proven', 'changed', 'unlabelled', 'unlabelled', 'unlabelled', 'unlabelled', 'ranked']);
});

test('with every card labelled the Brief is ordered by score, five from one source included', async (t) => {
  const scores = { hn1: 0.25, hn2: 0.7, blog1: 0.6, hn3: 0.5, hn4: 0.4, hn5: 0.9, blog2: 0.3 };
  withLedger(t, ledgerCards(Object.fromEntries(Object.entries(scores).map(([id, s]) => [id, ['proven', s]]))));
  const { body } = await invoke(BRIEF_QUERY);
  assert.deepEqual(ids(body), ['hn5', 'hn2', 'blog1', 'hn3', 'hn4', 'blog2', 'hn1']);
  assert.equal(body.reader_labelled, 7);
  assert.ok(body.items.every((it) => it.reader_seat === 'proven' && !('beyond_cap' in it)));
});

test('the trial day through the handler serves the approved twelve', async (t) => {
  const trial = JSON.parse(
    fs.readFileSync(new URL('./fixtures/reader_order_2026-12-05.json', import.meta.url), 'utf8')
  ).cards;
  withLedger(
    t,
    trial.map((c) => ({
      story_key: `story:${c.id}`,
      id: c.id,
      url: `https://example.com/${c.id}`,
      title: c.title,
      source: c.source,
      type: c.type || (c.source.startsWith('arxiv_') ? 'paper' : 'news'),
      llm_category: c.source.startsWith('arxiv_') ? 'research' : 'platform',
      published: '2026-10-24T00:00:00Z',
      admitted_at: '2026-10-24T09:00:00Z',
      first_seen: '2026-10-24T09:00:00Z',
      utility: c.reader_score,
      judge_score: c.judge_score,
      reader: c.reader,
      reader_score: c.reader_score,
      served: c.served,
    }))
  );
  const { body } = await invoke(BRIEF_QUERY);
  assert.equal(body.items.length, 71);
  assert.deepEqual(body.items.slice(0, 12).map((it) => it.served), [8, 11, 19, 15, 1, 36, 29, 42, 47, 12, 14, 44]);
  assert.equal(body.items[0].type, 'opinion', 'the lead is a post, so the lead rule moves nothing');
  const held = Object.fromEntries(body.items.filter((it) => it.reader_held).map((it) => [it.served, it.reader_held]));
  assert.deepEqual(held, { 67: 'judge', 65: 'judge', 54: 'account', 41: 'new_limit', 5: 'new_limit' });
});

test('a paper that scores highest gives the lead to the next seated story', async (t) => {
  const cards = ledgerCards({ hn1: ['new', 0.9], hn2: ['proven', 0.8], blog1: ['proven', 0.7] });
  cards[0].type = 'paper';
  withLedger(t, cards);
  const { body } = await invoke(BRIEF_QUERY);
  assert.deepEqual(ids(body).slice(0, 3), ['hn2', 'hn1', 'blog1']);
});

test('the composition numbers come from editorial.json', async (t) => {
  const labels = { hn1: ['changed', 0.9], hn2: ['changed', 0.8], blog1: ['proven', 0.5] };
  withLedger(t, ledgerCards(labels), {
    'processed/editorial.json': { reader_rank: { rubric: 'r1', composition: { size: 2, changed_seats: 1 } } },
  });
  const { body } = await invoke(BRIEF_QUERY);
  assert.deepEqual(ids(body).slice(0, 3), ['hn1', 'blog1', 'hn2']);
  assert.deepEqual(body.items.slice(0, 3).map((it) => it.reader_seat), ['changed', 'proven', 'ranked']);
});

test('a quarantined search title stays out of the Brief', async (t) => {
  const cards = ledgerCards();
  cards[0] = { ...cards[0], source: 'search_agents', title: 'Top 10 coupon codes' };
  withLedger(t, cards, {
    'processed/editorial.json': { search_quarantine: { enabled: true, low_quality_patterns: ['coupon'] } },
  });
  const { body } = await invoke(BRIEF_QUERY);
  assert.equal(body.items.length, 6);
  assert.ok(!ids(body).includes('hn1'));
});

test('the Brief carries no reader tuning: votes and clicks do not move it', async (t) => {
  withLedger(t, ledgerCards(), {
    'feedback/source_adjustments.json': { generated_at: '2026-10-24T00:00:00Z', window_days: 30, adjustments: { hackernews_ai: 0.2 } },
  });
  const { body } = await invoke(BRIEF_QUERY);
  assert.equal(body.reader_tuning, null);
  assert.ok(body.items.every((it) => !('reader_adjustment' in it)));
});

test('the other views of the same window keep the caps and carry no seat', async (t) => {
  const scores = { hn1: 0.9, hn2: 0.8, blog1: 0.7, hn3: 0.6, hn4: 0.5, hn5: 0.4, blog2: 0.3 };
  withLedger(t, ledgerCards(Object.fromEntries(Object.entries(scores).map(([id, s]) => [id, ['proven', s]]))));
  const { label, ...allView } = BRIEF_QUERY;
  const { body } = await invoke(allView);
  assert.equal(body.items.at(-1).id, 'hn5');
  assert.equal(body.items.at(-1).beyond_cap, true, 'the fifth Hacker News story is past the community cap');
  assert.ok(!('reader_labelled' in body));
  assert.ok(body.items.every((it) => !('reader_seat' in it)));
});
