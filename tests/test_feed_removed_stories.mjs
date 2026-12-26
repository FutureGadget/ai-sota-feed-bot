import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

import { GET } from '../api/feed.js';
import { GET as rssGET } from '../api/rss.js';

const GONE = 'https://github.com/Copy/litellm';
const KEPT = 'https://github.com/real/project';

test('a removed story leaves the Brief, the other views, calendar ranges and RSS', async (t) => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'feed-removed-'));
  const oldCwd = process.cwd();
  t.after(() => {
    process.chdir(oldCwd);
    fs.rmSync(tmp, { recursive: true, force: true });
  });
  const now = new Date();
  const stamp = new Date(now - 60_000).toISOString();
  const day = stamp.slice(0, 10);
  const cards = [GONE, KEPT].map((url) => ({
    id: url, url, title: `Agent project at ${url}`, source: 'skill_radar_launches', type: 'news',
    llm_category: 'platform', published: stamp, admitted_at: stamp, first_seen: stamp, last_seen: stamp, utility: 0.5,
  }));
  const write = (file, payload) => {
    fs.mkdirSync(path.dirname(path.join(tmp, 'data', file)), { recursive: true });
    fs.writeFileSync(path.join(tmp, 'data', file), JSON.stringify(payload));
  };
  write(`brief/${day}.json`, { date: day, updated_at: stamp, items: Object.fromEntries(cards.map((c) => [c.id, c])) });
  write('processed/latest.json', cards);
  write('processed/runs_index.json', []);
  write('processed/editorial.json', { removed_urls: [GONE] });
  process.chdir(tmp);

  const from = new Date(now - 24 * 3600_000).toISOString();
  for (const query of [
    `window=arrival&label=brief&from=${from}&to=${now.toISOString()}`,
    `window=arrival&from=${from}&to=${now.toISOString()}`,
    'label=brief',
  ]) {
    const body = await (await GET(new Request(`https://example.test/api/feed?${query}`))).json();
    assert.deepEqual(body.items.map((it) => it.url), [KEPT], query);
  }
  const rss = await (await rssGET(new Request('https://example.test/api/rss'))).text();
  assert.ok(rss.includes(KEPT) && !rss.includes(GONE));
});
