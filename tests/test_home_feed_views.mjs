// The home page's view controls: Brief and All as tabs, every other view
// behind the More select. Runs the page's own view table, view switch and
// control model against each language's generated page.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { uiRuntime } from './ui_runtime.mjs';

const ROOT = new URL('../', import.meta.url);
const { locales } = JSON.parse(fs.readFileSync(new URL('config/locales.json', ROOT), 'utf8'));
const PAGES = locales.map(({ code, path_prefix: prefix }) => [code, `web${prefix ? `/${prefix.replace(/^\/|\/$/g, '')}` : ''}/index.html`]);

// Every view the eight-tab bar offered before the More select.
const VIEWS_BEFORE = ['brief', 'platform', 'research', 'release', 'news', 'opinion', 'all', 'saved'];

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

// The page's view logic with its state behind small stand-ins: the selected
// labels, the saved/feed state, and the saved count.
function pageViews(file) {
  const source = fs.readFileSync(new URL(file, ROOT), 'utf8');
  const context = vm.createContext({});
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['FEED_VIEWS', 'LABEL_VIEWS', 'SECTION_VALUES'].map((name) => extractConst(source, name)).join('\n')}
    let viewState = 'feed';
    let selected = ['brief'];
    let savedCount = 0;
    const labelCounts = { brief: 73, platform: 27, research: 31, release: 14, news: 32, opinion: 9 };
    const getSelectedLabels = () => [...selected];
    const setSelectedLabels = (labels) => { selected = [...labels]; };
    const setFeedStatus = () => {};
    const refreshFeed = ({ exitSaved = false } = {}) => { if (exitSaved) viewState = 'feed'; };
    ${['activeSection', 'currentViewKey', 'viewControlsModel', 'selectView'].map((name) => extractFunction(source, name)).join('\n')}
    const plain = (value) => JSON.stringify(value);
    globalThis.views = {
      choose: (key) => selectView(key),
      shown: () => plain(viewControlsModel(currentViewKey(), labelCounts, savedCount)),
      save: (n) => { savedCount = n; },
      pin: (labels) => setSelectedLabels(labels),
      state: () => plain({ viewState, selected }),
    };
  `, context);
  // Values cross the vm boundary as JSON, so deepEqual compares plain objects.
  const { views } = context;
  return {
    choose: (key) => views.choose(key),
    shown: () => JSON.parse(views.shown()),
    save: (n) => views.save(n),
    pin: (labels) => views.pin(labels),
    state: () => JSON.parse(views.state()),
  };
}

// The page's URL writer and reader with the real view and label functions, so a
// view can be written to the address bar and read back as a reload would.
function pageUrl(file) {
  const source = fs.readFileSync(new URL(file, ROOT), 'utf8');
  const context = vm.createContext({ URLSearchParams });
  vm.runInContext(uiRuntime(source), context);
  vm.runInContext(`
    ${['FEED_VIEWS', 'LABEL_VIEWS', 'SECTION_VALUES', 'DEFAULT_SECTION_LABELS', 'ALL_VIEW_LABEL'].map((name) => extractConst(source, name)).join('\n')}
    const FEEDBACK_SIGNAL_SET = new Set();
    let viewState = 'feed', limitState = '200', searchQueryState = '', presetDaysState = '1';
    let customRangeState = { from: '', to: '' };
    let pendingSharedItemUrl = '', landingUtmSource = '', pendingFeedbackSignal = '';
    let pinnedLabelsState = [];
    let selectedLabelsState = new Set();
    window.location = { search: '', pathname: '/' };
    const history = { replaceState: (_state, _title, url) => { window.location.search = url.startsWith('?') ? url : ''; } };
    const document = { getElementById: () => null };
    const setSearchVisible = () => {}, syncRangeSelect = () => {}, renderSelectedLabelsChips = () => {}, syncViewControls = () => {};
    const setFeedStatus = () => {}, refreshFeed = () => {};
    const setDateRangeDays = (days) => { presetDaysState = String(days); };
    ${['normalizeLabel', 'getSelectedLabels', 'setSelectedLabels', 'activeSection', 'currentViewKey', 'selectView', 'readFiltersFromUrl', 'viewQuery', 'syncUrlFromFilters'].map((name) => extractFunction(source, name)).join('\n')}
    globalThis.url = {
      choose: (key) => { selectView(key); syncUrlFromFilters(); return window.location.search; },
      reload: () => { viewState = 'feed'; selectedLabelsState = new Set(); readFiltersFromUrl(); return currentViewKey(); },
      pin: (labels) => { pinnedLabelsState = labels; },
    };
  `, context);
  return context.url;
}

for (const [code, file] of PAGES) {
  test(`${code}: every view survives a reload of the URL it writes`, () => {
    for (const key of VIEWS_BEFORE) {
      for (const pinned of [[], ['research']]) {
        const url = pageUrl(file);
        url.pin(pinned);
        const search = url.choose(key);
        assert.equal(url.reload(), key, `${key} (pinned ${pinned}) wrote ${search}`);
      }
    }
  });

  test(`${code}: every view the old tab bar offered is a tab or a More option`, () => {
    const views = pageViews(file);
    const shown = views.shown();
    const tabs = shown.tabs.map((tab) => tab.key);
    const options = shown.options.map((option) => option.key);
    assert.deepEqual(tabs, ['brief', 'all']);
    assert.deepEqual(options, ['platform', 'research', 'release', 'news', 'opinion', 'saved']);
    assert.deepEqual([...tabs, ...options].sort(), [...VIEWS_BEFORE].sort());
    for (const option of shown.options) assert.ok(option.text.trim(), `${option.key} has a label`);
  });

  test(`${code}: choosing a More option activates it and un-presses Brief and All`, () => {
    for (const key of ['platform', 'research', 'release', 'news', 'opinion', 'saved']) {
      const views = pageViews(file);
      views.choose(key);
      const shown = views.shown();
      assert.equal(shown.moreValue, key, `${key} is the More select's value`);
      assert.deepEqual(shown.tabs.filter((tab) => tab.pressed), [], `${key}: no tab pressed`);
      const { viewState, selected } = views.state();
      if (key === 'saved') assert.equal(viewState, 'saved');
      else assert.deepEqual({ viewState, selected }, { viewState: 'feed', selected: [key] });
    }
  });

  test(`${code}: choosing Brief or All resets the More select`, () => {
    for (const [tab, labels] of [['brief', ['brief']], ['all', []]]) {
      for (const from of ['research', 'saved']) {
        const views = pageViews(file);
        views.choose(from);
        views.choose(tab);
        const shown = views.shown();
        assert.equal(shown.moreValue, '', `${from} then ${tab}`);
        assert.deepEqual(shown.tabs.filter((t) => t.pressed).map((t) => t.key), [tab]);
        assert.deepEqual(views.state(), { viewState: 'feed', selected: labels });
      }
    }
  });

  test(`${code}: options carry their counts, except the chosen one the closed select shows`, () => {
    const views = pageViews(file);
    views.save(3);
    let byKey = Object.fromEntries(views.shown().options.map((o) => [o.key, o.text]));
    assert.match(byKey.research, /31/);
    assert.match(byKey.saved, /3/);
    assert.deepEqual(views.shown().tabs.map((tab) => Object.keys(tab)), [['key', 'pressed'], ['key', 'pressed']], 'the tabs carry none');
    views.choose('research');
    byKey = Object.fromEntries(views.shown().options.map((o) => [o.key, o.text]));
    assert.doesNotMatch(byKey.research, /\d/);
    assert.match(byKey.platform, /27/);
  });
}

test('pinned topics that name one view open it; several press no tab and leave More on its placeholder', () => {
  const views = pageViews('web/index.html');
  views.pin(['research']);
  assert.equal(views.shown().moreValue, 'research');
  views.pin(['platform', 'news']);
  const shown = views.shown();
  assert.equal(shown.moreValue, '');
  assert.deepEqual(shown.tabs.filter((tab) => tab.pressed), []);
});
