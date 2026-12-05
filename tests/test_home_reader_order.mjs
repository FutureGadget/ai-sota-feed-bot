// The home page's ?order=reader preview (ui/templates/index.html): the feed
// request asks for the reader order and every event says which order it saw.
// Runs the template's own functions with the page state stubbed.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../ui/templates/index.html', import.meta.url), 'utf8');

function extractFunction(name) {
  const start = source.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `missing ${name}`);
  const brace = source.indexOf(') {', start) + 2;
  let depth = 0;
  for (let i = brace; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') depth -= 1;
    if (depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}

function page(search) {
  const stateLine = source.match(/const briefOrderState = [^;]+;/);
  assert.ok(stateLine, 'the page reads the order from its URL');
  const captured = [];
  const context = vm.createContext({
    URL,
    URLSearchParams,
    console,
    window: {
      location: { search, origin: 'https://example.test' },
      aiFeedPostHog: { capture: (event, props) => captured.push([event, props]) },
    },
    customRangeState: { from: '', to: '' },
    presetDaysState: '1',
    limitState: '200',
    getSelectedLabels: () => ['brief'],
    localDateBoundaryUtc: () => '',
    localeParam: () => '',
  });
  vm.runInContext(
    `${stateLine[0]}\n${extractFunction('posthogCapture')}\n${extractFunction('buildFeedUrl')}\n`
    + 'globalThis.posthogCapture = posthogCapture; globalThis.buildFeedUrl = buildFeedUrl;',
    context,
  );
  return { context, captured };
}

test('the default home page asks for the served order and tags nothing', () => {
  const { context, captured } = page('');
  const url = new URL(context.buildFeedUrl(), 'https://example.test');
  assert.equal(url.searchParams.get('order'), null);
  assert.equal(url.searchParams.get('label'), 'brief');
  context.posthogCapture('click', { item_id: 'a', rank_position: 1 });
  assert.deepEqual(JSON.parse(JSON.stringify(captured)), [['click', { item_id: 'a', rank_position: 1 }]]);
});

test('?order=reader asks for the reader order and tags clicks and impressions', () => {
  const { context, captured } = page('?order=reader');
  const url = new URL(context.buildFeedUrl(), 'https://example.test');
  assert.equal(url.searchParams.get('order'), 'reader');
  context.posthogCapture('click', { item_id: 'a', rank_position: 1 });
  context.posthogCapture('impression_batch', { count: 1, items: [] });
  assert.deepEqual(JSON.parse(JSON.stringify(captured)), [
    ['click', { item_id: 'a', rank_position: 1, brief_order: 'reader' }],
    ['impression_batch', { count: 1, items: [], brief_order: 'reader' }],
  ]);
});

test('the URL the page rewrites keeps the order', () => {
  const sync = extractFunction('syncUrlFromFilters');
  assert.match(sync, /if \(briefOrderState\) p\.set\('order', briefOrderState\);/);
});
