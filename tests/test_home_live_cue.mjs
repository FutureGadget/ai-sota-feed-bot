// The masthead's live cue: when the dot counts as fresh, how the age reads in
// each language, and which poll replies raise the new-stories chip. Runs the
// page's own functions and constants from each generated home page.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { uiRuntime } from './ui_runtime.mjs';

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

function page(file, onScreen = []) {
  const source = fs.readFileSync(new URL(`../web/${file}`, import.meta.url), 'utf8');
  const context = vm.createContext({});
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['LIVE_FRESH_MS', 'FEED_POLL_MS', 'BRIEF_STORIES'].map((name) => extractConst(source, name)).join('\n')}
    ${['itemKey', 'fmtRelTime', 'liveCueState', 'liveChipText', 'unseenStories'].map((name) => extractFunction(source, name)).join('\n')}
    const itemsByKey = new Map(${JSON.stringify(onScreen)}.map((id) => [id, {}]));
    globalThis.api = { liveCueState, liveChipText, unseenStories, LIVE_FRESH_MS, FEED_POLL_MS };
  `, context);
  return context.api;
}

const MIN = 60 * 1000;
const NOW = Date.parse('2026-12-05T08:00:00Z');
const ago = (minutes) => new Date(NOW - minutes * MIN).toISOString();

test('the dot is fresh for a build under 90 minutes old, and still after that', () => {
  const home = page('index.html');
  assert.equal(home.LIVE_FRESH_MS, 90 * MIN);
  assert.equal(home.liveCueState(ago(12), NOW).fresh, true);
  assert.equal(home.liveCueState(ago(89), NOW).fresh, true);
  assert.equal(home.liveCueState(ago(90), NOW).fresh, false);
  assert.equal(home.liveCueState(ago(240), NOW).fresh, false);
  assert.equal(home.liveCueState('', NOW), null, 'no build time, no cue');
});

test('the cue states the age in the page language', () => {
  // fmtRelTime reads the real clock, so measure against it here.
  const now = Date.now();
  const twelve = new Date(now - 12 * MIN).toISOString();
  assert.equal(page('index.html').liveCueState(twelve, now).when, '12m ago');
  assert.equal(page('ko/index.html').liveCueState(twelve, now).when, '12분 전');
});

test('the feed is polled every ten minutes', () => {
  assert.equal(page('index.html').FEED_POLL_MS, 10 * MIN);
});

test('only a story the page lacks, in the reply’s top twelve, counts as new', () => {
  const shown = Array.from({ length: 20 }, (_, i) => `s${i}`);
  const home = page('index.html', shown);
  const reply = (ids) => ids.map((id) => ({ id }));
  assert.equal(home.unseenStories(reply([...shown].reverse()), 12), 0, 'a reorder is not news');
  assert.equal(home.unseenStories(reply(['n1', 'n2', ...shown]), 12), 2);
  assert.equal(home.unseenStories(reply([...shown.slice(0, 12), 'n1']), 12), 0, 'below the twelfth story');
});

test('the chip names the count and the action in every language', () => {
  assert.equal(page('index.html').liveChipText(1), '1 new story · Refresh');
  assert.equal(page('index.html').liveChipText(3), '3 new stories · Refresh');
  assert.equal(page('ko/index.html').liveChipText(3), '새 기사 3건 · 새로고침');
  assert.match(page('ru/index.html').liveChipText(3), /3 · Обновить/);
  assert.match(page('zh-tw/index.html').liveChipText(3), /3 則新報導/);
});
