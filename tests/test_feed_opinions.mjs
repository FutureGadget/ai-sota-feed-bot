import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { GET } from '../api/feed.js';

// Posts from the watched practitioner X accounts are typed `opinion` by the
// collector. They have their own Opinions lens, stay in the Brief, leave News,
// and take their own seats at the top of the Brief instead of the
// practitioner blogs'.

async function invoke(query) {
  const url = new URL('https://example.test/api/feed');
  for (const [key, value] of Object.entries(query)) url.searchParams.set(key, value);
  const res = await GET(new Request(url));
  return res.json();
}

function writeJson(file, payload) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(payload));
}

function card(url, overrides = {}) {
  return {
    story_key: `story:${url}`,
    url,
    title: url,
    source: 'simon_willison',
    source_role: 'practitioner',
    type: 'news',
    llm_category: 'platform',
    published: '2026-12-03T08:00:00Z',
    admitted_at: '2026-12-03T09:00:00Z',
    first_seen: '2026-12-03T09:00:00Z',
    last_seen: '2026-12-03T09:00:00Z',
    utility: 1,
    summary_1line: '',
    also_covered: [],
    ...overrides,
  };
}

function opinion(n, utility) {
  return card(`https://x.com/a${n}/status/${n}`, {
    source: `x_a${n}`,
    type: 'opinion',
    llm_category: 'platform',
    publisher_name: `Author ${n} (@a${n})`,
    summary_1line: `Author ${n} argues a point.`,
    utility,
  });
}

function setup(t, items) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'feed-opinions-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  writeJson(path.join(tmp, 'data', 'brief', '2026-12-03.json'), {
    date: '2026-12-03',
    updated_at: '2026-12-03T10:00:00Z',
    items: Object.fromEntries(items.map((it) => [it.story_key, it])),
  });
  writeJson(path.join(tmp, 'data', 'processed', 'runs_index.json'), [
    { run_at: '2026-12-03T10:00:00Z', path: '2026/12/run.json', item_count: 0 },
  ]);
  process.chdir(tmp);
}

const WINDOW = { window: 'arrival', from: '2026-12-03T00:00:00Z', to: '2026-12-03T12:00:00Z' };

test('opinions have their own lens, stay in the Brief, and leave News and Platform', async (t) => {
  setup(t, [
    card('https://blog.example/post', { utility: 2 }),
    card('https://news.example/story', { source: 'hackernews_ai', source_role: 'community', utility: 1.5 }),
    opinion(1, 1),
    opinion(2, 0.5),
  ]);

  const opinions = await invoke({ ...WINDOW, label: 'opinion' });
  assert.deepEqual(opinions.items.map((it) => it.url), ['https://x.com/a1/status/1', 'https://x.com/a2/status/2']);
  assert.deepEqual(opinions.items.map((it) => it.type), ['opinion', 'opinion']);
  assert.equal(opinions.items[0].publisher_name, 'Author 1 (@a1)');
  assert.equal(opinions.items[0].summary_1line, 'Author 1 argues a point.');

  const news = await invoke({ ...WINDOW, label: 'news' });
  assert.equal(news.items.some((it) => it.type === 'opinion'), false);
  assert.equal(news.items.length, 2);

  const platform = await invoke({ ...WINDOW, label: 'platform' });
  assert.equal(platform.items.some((it) => it.type === 'opinion'), false);

  const brief = await invoke({ ...WINDOW, label: 'brief' });
  assert.equal(brief.items.filter((it) => it.type === 'opinion').length, 2);
  assert.deepEqual(
    { opinion: brief.label_counts.opinion, news: brief.label_counts.news, brief: brief.label_counts.brief },
    { opinion: 2, news: 2, brief: 4 }
  );
});

test('the Brief serves every opinion with no fold flag; the Opinions view keeps its lane cap', async (t) => {
  const blogs = Array.from({ length: 6 }, (_, i) =>
    card(`https://blog${i}.example/post`, { source: `blog_${i}`, utility: 1 - i / 100 })
  );
  setup(t, [...[1, 2, 3, 4].map((n) => opinion(n, 5 - n / 10)), ...blogs]);

  const brief = await invoke({ ...WINDOW, label: 'brief' });
  assert.equal(brief.items.filter((it) => it.type === 'opinion').length, 4);
  assert.equal(brief.items.length, 10);
  assert.ok(brief.items.every((it) => !('beyond_cap' in it)));

  const opinions = await invoke({ ...WINDOW, label: 'opinion' });
  assert.deepEqual(
    opinions.items.filter((it) => it.beyond_cap).map((it) => it.url),
    ['https://x.com/a3/status/3', 'https://x.com/a4/status/4']
  );
});
