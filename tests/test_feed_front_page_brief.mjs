// Opening a story in the short list: a row sends `row_open` and its brief
// `brief_open`, never `click`, because auto_tune.py turns `click` into
// per-source CTR. Closing a brief, or leaving the page with it open, sends
// `brief_close` with how long it was open. One row is open at a time.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const html = fs.readFileSync(path.join(ROOT, 'web', 'index.html'), 'utf8');

function grab(name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `missing ${name} in web/index.html`);
  let depth = 0;
  for (let k = html.indexOf('{', start); k < html.length; k++) {
    if (html[k] === '{') depth++;
    else if (html[k] === '}' && --depth === 0) return html.slice(start, k + 1);
  }
  throw new Error(`unterminated ${name}`);
}

const sent = [];
const trackItemLink = new Function(
  'posthogCapture',
  ['itemLinkFields', 'trackItemLink'].map(grab).join('\n') + '\nreturn trackItemLink;'
)((event, props) => sent.push({ event, props }));
const link = {
  dataset: { itemId: 'a1', title: 'T', source: 'openai_blog', rank: '2', runId: 'r1' },
  getAttribute: (name) => (name === 'href' ? 'https://example.com/a' : null),
};

trackItemLink(link, 'row_open');
trackItemLink(link, 'click');
assert.deepEqual(sent.map((s) => s.event), ['row_open', 'click']);
assert.deepEqual(sent[0].props, sent[1].props);
assert.deepEqual(sent[0].props, { item_id: 'a1', source: 'openai_blog', rank_position: 2, run_id: 'r1', url: 'https://example.com/a' });


// brief_close: opening then closing a brief sends its open time once; leaving
// the page counts as closing, and the time away is not counted.
let now = 1000;
const closeSent = [];
const briefApi = new Function(
  'posthogCapture', 'performance',
  'const briefOpenedAt = new Map();\n'
    + ['itemLinkFields', 'trackItemLink', 'sendBriefClose', 'trackBriefToggle', 'closeBriefsOnLeave'].map(grab).join('\n')
    + '\nreturn { trackBriefToggle, closeBriefsOnLeave, briefOpenedAt };'
)((event, props) => closeSent.push({ event, props }), { now: () => now });
const briefLink = { ...link, closest: () => ({ dataset: { itemKey: 'a1' } }) };

briefApi.trackBriefToggle(briefLink, true);
now = 4200;
briefApi.trackBriefToggle(briefLink, false);
briefApi.trackBriefToggle(briefLink, false);
assert.deepEqual(closeSent.map((s) => s.event), ['brief_open', 'brief_close']);
assert.equal(closeSent[1].props.open_ms, 3200);
assert.equal(closeSent[1].props.closed_by, 'reader');
assert.equal(closeSent[1].props.item_id, 'a1');

briefApi.trackBriefToggle(briefLink, true);
now = 5200;
briefApi.closeBriefsOnLeave();
briefApi.closeBriefsOnLeave();
assert.deepEqual(closeSent.slice(2).map((s) => [s.event, s.props.open_ms, s.props.closed_by]), [
  ['brief_open', undefined, undefined],
  ['brief_close', 1000, 'leave'],
]);

// The brief's button has no href, so it carries the article's URL itself.
trackItemLink({ dataset: { ...link.dataset, url: 'https://example.com/a' }, getAttribute: () => null }, 'brief_open');
assert.equal(sent.at(-1).props.url, 'https://example.com/a');

// Rows: opening one closes the other and its brief, and the pressed row stays
// where it was on screen.
const calls = [];
function fakeRow(key, open, briefOpen) {
  const classes = new Set(open ? ['is-open'] : []);
  const toggle = { expanded: String(open), setAttribute(_, value) { this.expanded = value; } };
  const panel = { hidden: !open };
  return {
    key, toggle, panel, tops: [0],
    dataset: { itemKey: key },
    classList: { contains: (c) => classes.has(c), toggle: (c, on) => (on ? classes.add(c) : classes.delete(c)) },
    getBoundingClientRect() { return { top: this.tops.length > 1 ? this.tops.shift() : this.tops[0] }; },
    querySelector: (sel) => (sel.startsWith('button') ? (briefOpen ? { key } : null) : sel.startsWith('a[') ? toggle : panel),
  };
}
const first = fakeRow('a', true, true);
const second = fakeRow('b', false, false);
second.tops = [500, 300];
const rows = new Function('document', 'window', 'toggleBrief', 'trackBriefToggle',
  `let openRowKey;\n${grab('toggleRow')}\nreturn { toggleRow, open: () => openRowKey };`)(
  { querySelectorAll: () => [first, second] },
  { scrollBy: (x, y) => calls.push(['scroll', y]) },
  (brief) => { calls.push(['close brief', brief.key]); return false; },
  () => {},
);
assert.equal(rows.toggleRow(second), true);
assert.equal(rows.open(), 'b');
assert.deepEqual([first.panel.hidden, first.toggle.expanded, second.panel.hidden, second.toggle.expanded], [true, 'false', false, 'true']);
assert.deepEqual(calls, [['close brief', 'a'], ['scroll', -200]]);
assert.equal(rows.toggleRow(second), false);
assert.equal(rows.open(), null, 'a closed row stays closed on the next render');
assert.equal(second.panel.hidden, true);

console.log('feed short-list rows OK');
