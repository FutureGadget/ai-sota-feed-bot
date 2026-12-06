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

function page(file, storylines = []) {
  const source = fs.readFileSync(new URL(file, ROOT), 'utf8');
  const context = vm.createContext({ storylineIndex: storylines });
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['FRONT_PAGE_STORIES', 'FRONT_PAGE_MIN_STORIES', 'BRIEF_STORIES', 'RAIL_STORYLINES'].map((name) => extractConst(source, name)).join('\n')}
    const customRangeState = { from: '', to: '' };
    const presetDaysState = '1';
    ${['esc', 'cleanText', 'presetRangeLabel', 'briefPlaces', 'briefLayout', 'frontPageRole', 'frontPageRailHtml', 'endMarkerHtml'].map((name) => extractFunction(source, name)).join('\n')}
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

const storyline = (slug, lastUpdated, extra = {}) => ({
  slug, label: slug.toUpperCase(), day_count: 3, item_count: 4, last_updated: lastUpdated, latest_title: `${slug} latest`, ...extra,
});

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

test('the rail shows the three most recently updated storylines, newest first', () => {
  const rail = page('web/index.html', [
    storyline('old', '2026-12-01T00:00:00Z'),
    storyline('newest', '2026-12-04T20:00:00Z', { editorial: { whats_new: 'What changed today.' } }),
    storyline('middle', '2026-12-03T00:00:00Z'),
    storyline('newer', '2026-12-04T04:00:00Z'),
  ]).rail();
  const slugs = [...rail.matchAll(/data-storyline-rail="([^"]+)"/g)].map((m) => m[1]);
  assert.deepEqual(slugs, ['newest', 'newer', 'middle']);
  assert.match(rail, /Still developing/);
  assert.match(rail, /day 3 · 4 stories/);
  assert.match(rail, /What changed today\./, 'the narrative’s what’s-new line');
  assert.match(rail, /newer latest/, 'the latest title when there is no narrative');
  assert.match(rail, /href="\/storyline\/newest"/);
});

test('the rail links a storyline to its page in the reader’s language', () => {
  const source = fs.readFileSync(new URL('web/ko/index.html', ROOT), 'utf8');
  const slug = source.match(/"\/storyline\/([a-z0-9-]+)": "\/ko\/storyline\//)[1];
  const rail = page('web/ko/index.html', [storyline(slug, '2026-12-04T00:00:00Z')]).rail();
  assert.match(rail, new RegExp(`href="/ko/storyline/${slug}"`));
  assert.match(rail, /계속 전개 중/);
});

test('without storylines the rail has no storyline heading, but keeps the recap and the signup', () => {
  const rail = page('web/index.html', []).rail();
  assert.doesNotMatch(rail, /Still developing/);
  assert.match(rail, /class="fp-recap" href="\/daily"/);
  assert.match(rail, /data-subscribe-placement="feed_rail" data-subscribe-inline/);
});
