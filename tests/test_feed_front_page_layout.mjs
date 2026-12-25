// The home page's short list: which stories it holds, where it ends, and the
// link to the rest. Runs the page's own functions, with its dictionary, from
// each language's generated page.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { uiRuntime } from './ui_runtime.mjs';

const ROOT = new URL('../', import.meta.url);

function extractFunction(source, name) {
  const start = source.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `missing ${name}`);
  let depth = 0;
  for (let i = source.indexOf(') {', start) + 2; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}

function extractConst(source, name) {
  const start = source.indexOf(`const ${name} = `);
  assert.notEqual(start, -1, `missing const ${name}`);
  return source.slice(start, source.indexOf(';\n', start) + 1);
}

function page(file) {
  const source = fs.readFileSync(new URL(file, ROOT), 'utf8');
  const context = vm.createContext({ URLSearchParams });
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['BRIEF_STORIES', 'ALL_VIEW_LABEL'].map((name) => extractConst(source, name)).join('\n')}
    let customRangeState = { from: '', to: '' };
    let presetDaysState = '1';
    ${['esc', 'presetRangeLabel', 'briefPlaces', 'briefLayout', 'viewQuery', 'moreStoriesHtml'].map((name) => extractFunction(source, name)).join('\n')}
    globalThis.api = { briefLayout, more: (n, days, range) => { presetDaysState = days; customRangeState = range; return moreStoriesHtml(n); } };
  `, context);
  const { api } = context;
  return {
    layout: (visible, briefLens) => JSON.parse(JSON.stringify(api.briefLayout(visible, briefLens))),
    more: (n, days = '1', range = { from: '', to: '' }) => api.more(n, days, range),
  };
}

const stories = (compliant, overCap = 0) => [
  ...Array.from({ length: compliant }, (_, i) => ({ id: `c${i}` })),
  ...Array.from({ length: overCap }, (_, i) => ({ id: `o${i}`, beyond_cap: true })),
];

// The 24-hour Brief as the API serves it: seated cards, the unlabelled ones on free places, then ranked.
const reader = (seated, fill = 0, ranked = 0) => [
  ...Array.from({ length: seated }, (_, i) => ({ id: `s${i}`, reader_seat: 'proven' })),
  ...Array.from({ length: fill }, (_, i) => ({ id: `u${i}`, reader_seat: 'unlabelled' })),
  ...Array.from({ length: ranked }, (_, i) => ({ id: `r${i}`, reader_seat: 'ranked' })),
];

test('the short list holds twelve stories at most', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(stories(40, 16), true), { shortList: true, shown: 12 });
  assert.deepEqual(home.layout([...reader(12), ...reader(3, 0, 20)], true), { shortList: true, shown: 12 });
});

test('it ends with its last seated story, and an over-cap or ranked card never fills a place', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(reader(7, 0, 30), true), { shortList: true, shown: 7 });
  assert.deepEqual(home.layout(stories(8, 4), true), { shortList: true, shown: 8 });
  assert.deepEqual(home.layout(reader(2, 0, 9), true), { shortList: true, shown: 2 });
});

test('unlabelled stories on free places join the seated ones', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(reader(5, 3, 10), true), { shortList: true, shown: 8 });
  assert.deepEqual(home.layout(reader(0, 30), true), { shortList: true, shown: 12 }, 'with no labels it is the newest twelve');
});

test('search, the other views and a Brief with no placed story show every story as a card', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(stories(40, 16), false), { shortList: false, shown: 56 });
  assert.deepEqual(home.layout(reader(0, 0, 9), true), { shortList: false, shown: 9 });
});

test('the link after the list opens every story of the same window, in the page’s language', () => {
  const home = page('web/index.html');
  assert.match(home.more(73), /<a href="\/\?label=all">73 more stories from the past 24 hours →<\/a>/);
  assert.match(home.more(1), />1 more story from/);
  assert.match(home.more(5, '7'), /href="\/\?label=all&amp;days=7">5 more stories from the last 7 days/);
  assert.match(home.more(5, 'all', { from: '2026-12-01', to: '' }), /href="\/\?label=all&amp;from=2026-12-01">/);
  assert.match(page('web/ko/index.html').more(73), /<a href="\/ko\/\?label=all">최근 24시간 기사 73건 더 보기 →<\/a>/);
});

test('the row of problems and the lesson show on the 24-hour Brief only', () => {
  const source = fs.readFileSync(new URL('web/index.html', ROOT), 'utf8');
  const shown = (state) => {
    const context = vm.createContext({ ...state });
    vm.runInContext(`${extractFunction(source, 'onHomeDefaultView')}\nglobalThis.result = onHomeDefaultView();`, context);
    return context.result;
  };
  const brief = { viewState: 'feed', activeSection: () => 'brief', presetDaysState: '1', customRangeState: { from: '', to: '' }, searchQueryState: '' };
  assert.equal(shown(brief), true);
  assert.equal(shown({ ...brief, activeSection: () => '' }), false, 'All');
  assert.equal(shown({ ...brief, activeSection: () => 'research' }), false, 'a view behind More');
  assert.equal(shown({ ...brief, viewState: 'saved' }), false, 'Saved');
  assert.equal(shown({ ...brief, presetDaysState: '7' }), false, 'a 7-day range');
  assert.equal(shown({ ...brief, presetDaysState: 'all', customRangeState: { from: '2026-12-01', to: '' } }), false, 'a custom range');
  assert.equal(shown({ ...brief, searchQueryState: 'agent ' }), false, 'a search');
});
