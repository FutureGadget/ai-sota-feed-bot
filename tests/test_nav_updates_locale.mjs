import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import * as reader from '../web/editorial-state.js';
import { uiRuntime } from './ui_runtime.mjs';

// web/nav-updates.js draws the Editor's Desk updates panels on every page. On a
// localized home page it asks /api/updates for that page's language, and it
// marks an item that kept its English text. These tests
// run the real script in a sandbox against each generated page's own dictionary.

const read = (path) => fs.readFileSync(new URL(path, import.meta.url), 'utf8');
// The sandbox cannot resolve the script's dynamic import; hand it the same module.
const SCRIPT = read('../web/nav-updates.js').replace(/import\('\/editorial-state\.js[^']*'\)/, 'Promise.resolve(globalThis.__reader)');

class Element {
  constructor(tag) { Object.assign(this, { tag, children: [], dataset: {}, className: '', textContent: '', attrs: {}, listeners: {} }); }
  appendChild(child) { this.children.push(child); return child; }
  append(...kids) { this.children.push(...kids); }
  prepend(child) { this.children.unshift(child); }
  replaceChildren(...kids) { this.children = kids; }
  setAttribute(key, value) { this.attrs[key] = String(value); }
  // Only the [data-*] selectors the script asks its own panels for.
  querySelector(selector) {
    const match = /^\[data-([a-z-]+)\]$/.exec(selector);
    if (!match) return null;
    const key = match[1].replace(/-([a-z])/g, (_, c) => c.toUpperCase());
    return this.find((el) => el !== this && key in el.dataset)[0] || null;
  }
  querySelectorAll() { return []; }
  addEventListener(type, fn) { (this.listeners[type] ||= []).push(fn); }
  fire(type) { (this.listeners[type] || []).forEach((fn) => fn({ type, target: this })); }
  before(sibling) { this.inserted = sibling; }
  after(sibling) { this.placed = [...(this.placed || []), sibling]; }
  get classList() { return { add: () => {} }; }
  find(predicate, out = []) {
    if (predicate(this)) out.push(this);
    this.children.forEach((child) => child.find(predicate, out));
    return out;
  }
}

const item = (slug, extra = {}) => ({
  id: `storylines:${slug}`, section: 'storylines', section_label: 'Storylines', href: `/storyline/${slug}`,
  title: `Title ${slug}`, summary: `Summary ${slug}`, published_at: null, updated_at: '2026-11-22T00:00:00Z',
  date_precision: 'time', version: 'a'.repeat(24), kind: 'article', period: null, ...extra,
});

// Run the script as one page would: `dictionary` is that page's runtime source
// (or none), `catalog` what /api/updates returns. Resolves with the URLs the
// script fetched and the rows it drew into the desk's Latest updates panel.
// `pathname` is the page's path, `opened` the data-editorial-opened attribute its
// HTML carries, `storage` the browser's localStorage (shared across runs to model
// another tab or a later visit). `search` is the page's query string, and
// `archive` gives the page the /updates collection host, and `entry` its
// history entry's state.
async function runPage({ dictionary = '', catalog, pathname = '/', search = '', archive = null, entry = null, opened, storage = new Map() }) {
  const fetched = [];
  const chrome = new Element('header');
  let placedAtFetch = null;
  const dispatched = [];
  const nav = new Element('nav');
  const listeners = { document: {}, window: {} };
  const on = (target) => (type, fn) => { (listeners[target][type] ||= []).push(fn); };
  const replaced = [];
  const scrolled = [];
  const context = vm.createContext({
    URL, URLSearchParams, setTimeout, __reader: reader,
    CustomEvent: class { constructor(type, init = {}) { this.type = type; this.detail = init.detail; } },
    fetch: (url) => { fetched.push(url); placedAtFetch = (chrome.placed || []).slice(); return Promise.resolve({ ok: true, json: async () => catalog }); },
    location: { pathname, search },
    history: { state: entry, replaceState: (state, title, url) => replaced.push(url) },
    scrollY: 0,
    scrollTo: (x, y) => scrolled.push(y),
    matchMedia: () => ({ matches: false }),
    sessionStorage: { getItem: () => null, setItem() {} },
    localStorage: { getItem: (key) => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, String(value)) },
    addEventListener: on('window'),
    document: {
      readyState: 'complete', head: new Element('head'), documentElement: { dataset: opened ? { editorialOpened: opened } : {} },
      createElement: (tag) => new Element(tag),
      querySelector: (selector) => (selector.startsWith('link[') ? new Element('link') : selector === '.site-nav-fallback' ? nav : selector === '.site-chrome' ? chrome : null),
      querySelectorAll: () => [],
      getElementById: (id) => (id === 'editorialUpdates' ? archive : null),
      addEventListener: on('document'),
      dispatchEvent: (event) => { dispatched.push(event.type); (listeners.document[event.type] || []).forEach((fn) => fn(event)); return true; },
    },
  });
  vm.runInContext(dictionary || 'globalThis.window = globalThis;', context);
  vm.runInContext(SCRIPT, context);
  const loaded = context.llmDigestUpdates.promise;
  await loaded;
  await new Promise((resolve) => setTimeout(resolve, 0));
  const rows = nav.inserted ? nav.inserted.find((el) => el.tag === 'li') : [];
  const fire = (target, type, event = {}) => (listeners[target][type] || []).forEach((fn) => fn({ type, ...event }));
  return { fetched, rows, storage, dispatched, api: context.llmDigestUpdates, fire, chrome, placedAtFetch, replaced, scrolled };
}

const STATE_KEY = 'ai_feed_editorial_state_v2';
const seen = (storage, entry) => JSON.parse(storage.get(STATE_KEY) || '{"seen":{}}').seen[entry.id] === entry.version;

const catalog = (...items) => ({ catalog_version: 1, now: '2026-11-23T00:00:00Z', items });
const korean = uiRuntime(read('../web/ko/index.html'));
const english = uiRuntime(read('../web/index.html'));
const titleOf = (row) => row.find((el) => el.className === 'editorial-title')[0];
const summaryOf = (row) => row.find((el) => el.className === 'editorial-summary')[0];

test('the Korean home page asks /api/updates for Korean', async () => {
  const { fetched } = await runPage({ dictionary: korean, catalog: catalog(item('a')) });
  assert.deepEqual(fetched, ['/api/updates?locale=ko']);
});

test('the English home page and a page with no dictionary ask for the plain catalog', async () => {
  for (const dictionary of [english, '']) {
    const { fetched } = await runPage({ dictionary, catalog: catalog(item('a')) });
    assert.deepEqual(fetched, ['/api/updates']);
  }
});

test('an item the translator skipped is marked as English on the Korean page', async () => {
  const { rows } = await runPage({
    dictionary: korean,
    catalog: catalog(item('kept', { i18n: { locale: 'ko', translated: false } })),
  });
  assert.equal(rows.length, 1);
  assert.equal(titleOf(rows[0]).lang, 'en');
  assert.equal(summaryOf(rows[0]).lang, 'en');
  const tags = rows[0].find((el) => el.tag === 'span' && el.textContent === '영문');
  assert.equal(tags.length, 1);
  assert.equal(tags[0].title, '아직 번역되지 않아 영문으로 표시됩니다');
});

test('a translated item, or one with no language data, carries no mark', async () => {
  for (const [dictionary, extra] of [
    [korean, { i18n: { locale: 'ko', translated: true } }],
    [english, {}],
  ]) {
    const { rows } = await runPage({ dictionary, catalog: catalog(item('a', extra)) });
    assert.equal(rows.length, 1);
    assert.equal(titleOf(rows[0]).lang, undefined);
    assert.equal(summaryOf(rows[0]).lang, undefined);
    assert.equal(rows[0].find((el) => el.textContent === '영문' || el.textContent === 'English').length, 0);
  }
});

test('on the Korean page a desk link opens the Korean page when the item has one', async () => {
  const { rows } = await runPage({
    dictionary: korean,
    catalog: catalog(
      item('ko', { localized_href: '/ko/storyline/ko', i18n: { locale: 'ko', translated: true } }),
      item('en', { i18n: { locale: 'ko', translated: false } }),
      item('bad', { localized_href: '/ko/storyline/elsewhere' }),
    ),
  });
  const hrefs = Object.fromEntries(rows.map((row) => [titleOf(row).textContent, titleOf(row).href]));
  assert.deepEqual(hrefs, {
    'Title ko': '/ko/storyline/ko',
    'Title en': '/storyline/en',
    'Title bad': '/storyline/bad',
  });
});

const thread = (edition) => item('x', { id: `community:daily:${edition}`, section: 'community', section_label: 'Community', href: `/community/daily/${edition}` });

test('opening a community thread marks it read', async () => {
  const entry = thread('2026-12-05');
  const { storage } = await runPage({ catalog: catalog(entry, thread('2026-12-04')), pathname: '/community/daily/2026-12-05' });
  assert.equal(seen(storage, entry), true);
  assert.equal(seen(storage, thread('2026-12-04')), false, 'its sibling stays unread');
});

test('a translated page marks its English item read only when the renderer marked it current', async () => {
  const entry = item('kimi');
  const current = await runPage({ dictionary: korean, catalog: catalog(entry), pathname: '/ko/storyline/kimi', opened: '/storyline/kimi' });
  assert.equal(seen(current.storage, entry), true, 'a current translation acknowledges the English version');
  const lagging = await runPage({ dictionary: korean, catalog: catalog(entry), pathname: '/ko/storyline/kimi' });
  assert.equal(seen(lagging.storage, entry), false, 'a lagging translation carries no mark and acknowledges nothing');
  const zh = await runPage({ catalog: catalog(entry), pathname: '/zh-tw/storyline/kimi' });
  assert.equal(seen(zh.storage, entry), false, 'a zh-tw path is a localized path too');
});

test('a localized playbook shell marks the edition only by its own event, never by its path', async () => {
  // The shell sends the event once it has shown the edition's current content
  // (ui/templates/playbook.html checks the reply's translation_current).
  const entry = item('pb', { id: 'playbook:2026-12-01', section: 'playbook', href: '/playbook/2026-12-01' });
  for (const pathname of ['/ko/playbook', '/zh-tw/playbook']) {
    const page = await runPage({ catalog: catalog(entry), pathname });
    assert.equal(seen(page.storage, entry), false, `${pathname}: opening the page marks nothing`);
    page.fire('document', 'editorial:opened', { detail: { href: '/playbook/2026-12-01' } });
    assert.equal(seen(page.storage, entry), true, `${pathname}: the shell's event marks the edition`);
  }
});

test('status() answers each catalog id and announces every change', async () => {
  const a = item('a');
  const b = item('b');
  const storage = new Map();
  await runPage({ catalog: catalog(a, b), storage }); // the first visit sets a quiet baseline
  const added = item('c');
  const page = await runPage({ catalog: catalog({ ...a, version: 'b'.repeat(24) }, b, added), storage });
  assert.deepEqual(page.dispatched, ['editorial:state'], 'loading the catalog announces once');
  assert.equal(page.api.status(a.id), 'updated', 'a changed version since the baseline');
  assert.equal(page.api.status(b.id), 'unread');
  assert.equal(page.api.status(added.id), 'new');
  assert.equal(page.api.status('storylines:missing'), null, 'an unknown id');

  page.fire('document', 'editorial:opened', { detail: { href: b.href } });
  assert.equal(page.api.status(b.id), 'seen', 'opening an item makes it seen at once');
  assert.equal(page.api.status(added.id), 'new', 'opening one item leaves the others');
  assert.deepEqual(page.dispatched, ['editorial:state', 'editorial:state']);

  // Another tab opened the new item.
  const other = JSON.parse(storage.get(STATE_KEY));
  other.seen[added.id] = added.version;
  storage.set(STATE_KEY, JSON.stringify(other));
  page.fire('window', 'storage', { key: STATE_KEY });
  assert.equal(page.api.status(added.id), 'seen');
  assert.equal(page.dispatched.length, 3, 'a write from another tab announces');
  page.fire('window', 'storage', { key: 'something_else' });
  assert.equal(page.dispatched.length, 3, 'an unrelated key does not');
});

test('status() is null until the catalog loads', async () => {
  const page = await runPage({ catalog: null });
  assert.equal(page.api.status(item('a').id), null);
  assert.deepEqual(page.dispatched, []);
});

const recap = (date) => item('r', { id: `daily:${date}`, section: 'daily', section_label: 'Daily recap', href: `/daily/${date}` });

test('a section page mounts its Latest panel before the catalog loads and fills it in place', async () => {
  // The page below the panel must not move when /api/updates answers.
  const page = await runPage({ catalog: catalog(recap('2026-12-07'), item('other')), pathname: '/daily' });
  assert.equal(page.placedAtFetch.length, 1, 'the panel is under the chrome before the catalog is asked for');
  const [panel] = page.placedAtFetch;
  assert.deepEqual(page.chrome.placed, [panel], 'the catalog fills that panel; nothing else is inserted');
  assert.equal(panel.tag, 'details');
  assert.equal(panel.children[0].textContent, 'Latest in Daily recap');
  assert.deepEqual(panel.find((el) => el.className === 'editorial-title').map((el) => el.href), ['/daily/2026-12-07']);
  assert.equal(panel.find((el) => el.className === 'editorial-all')[0].href, '/updates?section=daily');
});

test('when the catalog fails, the mounted panel stays and says so', async () => {
  const page = await runPage({ catalog: null, pathname: '/daily' });
  const [panel] = page.chrome.placed;
  assert.equal(page.chrome.placed.length, 1);
  assert.equal(panel.find((el) => el.className === 'editorial-empty')[0].textContent,
    'Updates are temporarily unavailable. Browse the Editor’s Desk sections or reload to try again.');
});

test('a page outside the section roots gets no panel', async () => {
  for (const pathname of ['/', '/daily/2026-12-07', '/story/0001057cafdd5edc']) {
    const page = await runPage({ catalog: catalog(recap('2026-12-07')), pathname });
    assert.equal(page.chrome.placed, undefined, pathname);
  }
});

test('the /updates filters live in the URL, so Back, reload and a shared link keep them', async () => {
  const entries = [recap('2026-12-07'), item('kimi'), item('glm')];
  const titles = (host) => host.find((el) => el.className === 'editorial-title').map((el) => el.href);
  const controlsOf = (host) => {
    const [filter, sections] = host.find((el) => el.tag === 'select');
    return { filter, sections, bar: host.find((el) => el.className === 'editorial-controls')[0] };
  };

  const archive = new Element('section');
  const restored = await runPage({ catalog: catalog(...entries), pathname: '/updates', search: '?section=storylines&show=unread', archive });
  const { filter, sections } = controlsOf(archive);
  assert.equal(sections.value, 'storylines');
  assert.equal(filter.value, 'unread');
  assert.deepEqual(titles(archive), ['/storyline/kimi', '/storyline/glm']);
  assert.deepEqual(restored.replaced, [], 'opening the page rewrites nothing');

  const fresh = new Element('section');
  const page = await runPage({ catalog: catalog(...entries), pathname: '/updates', archive: fresh });
  const picked = controlsOf(fresh);
  assert.equal(picked.filter.value, 'latest');
  assert.equal(picked.sections.value, '');
  picked.sections.value = 'daily';
  picked.bar.fire('change');
  picked.filter.value = 'unread';
  picked.bar.fire('change');
  assert.deepEqual(titles(fresh), ['/daily/2026-12-07']);
  picked.sections.value = '';
  picked.filter.value = 'latest';
  picked.bar.fire('change');
  assert.deepEqual(page.replaced, ['/updates?section=daily', '/updates?section=daily&show=unread', '/updates'],
    'each choice replaces the entry, and the defaults leave a bare /updates');
});

test('a section panel never writes the URL', async () => {
  const page = await runPage({ catalog: catalog(recap('2026-12-07')), pathname: '/daily' });
  const [panel] = page.chrome.placed;
  panel.find((el) => el.className === 'editorial-controls')[0].fire('change');
  assert.deepEqual(page.replaced, []);
});

test('Back to /updates returns to the place the reader left from', async () => {
  const back = await runPage({ catalog: catalog(item('a')), pathname: '/updates', archive: new Element('section'), entry: { updatesScrollY: 2400 } });
  assert.deepEqual(back.scrolled, [2400], 'the list is drawn, then the page returns to the saved place');
  const first = await runPage({ catalog: catalog(item('a')), pathname: '/updates', archive: new Element('section') });
  assert.deepEqual(first.scrolled, [], 'a first visit stays at the top');
});
