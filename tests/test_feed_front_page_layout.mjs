// The home front page (Today in 30 seconds): which stories open it, where the
// brief ends and the fold starts, and what the rail beside the five shows.
// Runs the page's own functions, with its dictionary, from each language's
// generated page.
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
  const context = vm.createContext({});
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['FRONT_PAGE_STORIES', 'FRONT_PAGE_MIN_STORIES', 'BRIEF_STORIES'].map((name) => extractConst(source, name)).join('\n')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = '1';
    ${['esc', 'presetRangeLabel', 'briefPlaces', 'briefLayout', 'frontPageRole', 'frontPageRailHtml', 'endMarkerHtml'].map((name) => extractFunction(source, name)).join('\n')}
    globalThis.api = { briefLayout, frontPageRole, frontPageRailHtml, endMarkerHtml };
  `, context);
  const { api } = context;
  return {
    layout: (visible, briefLens) => JSON.parse(JSON.stringify(api.briefLayout(visible, briefLens))),
    role: (i) => api.frontPageRole(i),
    rail: () => api.frontPageRailHtml(),
    end: (overflow, brief) => api.endMarkerHtml(overflow, brief),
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

test('a full day: five on the front page, twelve in the brief, the rest under the fold', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(stories(40, 16), true), { frontPage: true, overflowStart: 12, overflowCount: 44 });
  assert.deepEqual(Array.from({ length: 14 }, (_, i) => home.role(i)), [
    'lead', 'second', 'second', 'second', 'second', 'row', 'row', 'row', 'row', 'row', 'row', 'row', '', '',
  ]);
});

test('a thin day folds at the cap, and an over-cap card never fills a front-page slot', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(stories(8, 4), true), { frontPage: true, overflowStart: 8, overflowCount: 4 });
  assert.deepEqual(home.layout(stories(4), true), { frontPage: true, overflowStart: 4, overflowCount: 0 });
  assert.deepEqual(home.layout(stories(3, 9), true), { frontPage: false, overflowStart: 3, overflowCount: 9 });
});

test('the 24-hour Brief ends with its last seated story and folds the ranked ones', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(reader(7, 0, 30), true), { frontPage: true, overflowStart: 7, overflowCount: 30 });
  assert.deepEqual(home.layout(reader(12, 0, 30), true), { frontPage: true, overflowStart: 12, overflowCount: 30 });
  assert.deepEqual(home.layout([...reader(12), ...reader(3, 0, 20)], true), { frontPage: true, overflowStart: 12, overflowCount: 23 }, 'never more than twelve');
});

test('unlabelled stories on free places open with the seated ones', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(reader(5, 3, 10), true), { frontPage: true, overflowStart: 8, overflowCount: 10 });
  assert.deepEqual(home.layout(reader(0, 30), true), { frontPage: true, overflowStart: 12, overflowCount: 18 }, 'with no labels the brief is the newest twelve');
});

test('fewer than four places fall back to rows, with the rest folded', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(reader(3, 0, 9), true), { frontPage: false, overflowStart: 3, overflowCount: 9 });
});

test('search and the other views keep the plain list, with no fold', () => {
  const home = page('web/index.html');
  assert.deepEqual(home.layout(stories(40, 16), false), { frontPage: false, overflowStart: 56, overflowCount: 0 });
  assert.deepEqual(home.layout(reader(7, 0, 30), false), { frontPage: false, overflowStart: 37, overflowCount: 0 });
});

test('the finish line counts the stories in the brief', () => {
  assert.match(page('web/index.html').end(44, 12), /12 stories, read top to bottom/);
  assert.match(page('web/ko/index.html').end(44, 12), /기사 12건/);
});

test('the rail holds the recap link and the signup, and no storylines', () => {
  const rail = page('web/index.html').rail();
  assert.doesNotMatch(rail, /storyline/i, 'storylines live in the home sections, not the rail');
  assert.match(rail, /class="fp-recap" href="\/daily"/);
  assert.match(rail, /data-subscribe-placement="feed_rail" data-subscribe-inline/);
});

test('the rail links the recap in the reader’s language', () => {
  assert.match(page('web/ko/index.html').rail(), /class="fp-recap" href="\/ko\/daily"/);
});

test('the rail opens with an empty, hidden slot for the home sections index, above the recap', () => {
  const rail = page('web/index.html').rail();
  assert.match(rail, /<nav class="fp-index" data-home-index aria-labelledby="fpIndexHead" hidden><\/nav>\s*<a class="fp-recap"/);
});

test('the home sections show on the 24-hour Brief only', () => {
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
