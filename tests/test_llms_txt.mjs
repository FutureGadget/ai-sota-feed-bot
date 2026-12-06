// web/llms.txt and web/llm-guide.txt tell an agent how to read /api/feed.
// Every item field and label filter they name must be one the feed serves.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import { GET } from '../api/feed.js';

const read = (name) => fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8');
const DOCS = { 'llms.txt': read('llms.txt'), 'llm-guide.txt': read('llm-guide.txt') };
const LENSES = ['brief'];

const day = 86400000;
const iso = (ms) => new Date(ms).toISOString();
const now = Date.parse(JSON.parse(fs.readFileSync(new URL('../data/processed/latest.json', import.meta.url), 'utf8')).generated_at
  || iso(Date.now()));
const feed = async (query) => (await GET(new Request(`https://example.com/api/feed?${query}`))).json();
const history = await feed('limit=500');
const brief = await feed(`window=arrival&label=brief&from=${iso(now - day)}&to=${iso(now + day)}&limit=500`);
const fields = new Set([...history.items, ...brief.items].flatMap((item) => Object.keys(item)));
const labels = new Set([...history.available_labels.map((entry) => entry.label), ...LENSES]);

test('the feed serves the committed data these checks read', () => {
  assert.ok(history.items.length > 0 && fields.has('source') && labels.has('platform'));
});

for (const [name, text] of Object.entries(DOCS)) {
  test(`${name} names only item fields the feed serves`, () => {
    const named = [...text.matchAll(/^- `([a-z_0-9]+)`(?: \/ `([a-z_0-9]+)`)?:/gm)].flatMap((m) => [m[1], m[2]]).filter(Boolean);
    const inline = [...text.matchAll(/item fields \(([^)]+)\)/g)].flatMap((m) => [...m[1].matchAll(/`([a-z_0-9]+)`/g)].map((f) => f[1]));
    const top = new Set(Object.keys(history).concat(Object.keys(brief)));
    for (const field of [...named, ...inline]) {
      assert.ok(fields.has(field) || top.has(field) || /^(from|to|limit|label|labels|window|locale)$/.test(field), `${field} is not in a feed reply`);
    }
    assert.doesNotMatch(text, /v2_slot|v2_final_score|tier1|blend/, 'fields and parameters the feed dropped');
  });

  test(`${name} filters only by labels the feed serves`, () => {
    const used = [...text.matchAll(/[?&]labels?=([a-z_,]+)/g)].flatMap((m) => m[1].split(','));
    const listed = [...text.matchAll(/labels?(?: include| are)?: ([a-z_, `]+)\./gi)].flatMap((m) => m[1].replaceAll('`', '').split(',').map((l) => l.trim())).filter(Boolean);
    for (const label of [...used, ...listed]) {
      assert.ok(labels.has(label), `${label} is not a label the feed serves`);
    }
  });
}
