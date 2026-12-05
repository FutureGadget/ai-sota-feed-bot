import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// web/site-chrome.js decides which language links in the site bar show, and
// whether to suggest this page in the reader's language. A link to another
// language shows when the browser prefers it; the link back to English always
// shows, so a reader on a /ko/ page can leave it. These tests run the real
// script against a stub page whose bar holds the given language links.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');
const dictionary = (code) => JSON.parse(fs.readFileSync(new URL(`../config/ui/${code}.json`, import.meta.url), 'utf8'));
const OFFERS = Object.fromEntries(['en', 'ko', 'ru', 'zh-tw'].map((code) => {
  const ui = dictionary(code);
  return [code, { languageOffer: ui['language.offer'], languageRead: ui['language.read'] }];
}));

function element(tag) {
  const listeners = {};
  return {
    tag, children: [], attributes: {}, dataset: {}, removed: false,
    append(...nodes) { this.children.push(...nodes); },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name] ?? null; },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    click() { (listeners.click || []).forEach((fn) => fn({})); },
    remove() { this.removed = true; },
  };
}

function runChrome({ links, languages, ui, storage = {}, offers = true }) {
  const anchors = links.map((locale) => {
    const a = element('a');
    a.dataset = { languageLocale: locale, ...(offers ? OFFERS[locale] : {}) };
    a.attributes.href = locale === 'en' ? '/' : `/${locale}/`;
    a.hidden = true;
    return a;
  });
  const inserted = [];
  const bar = { after: (node) => inserted.push(node) };
  const actions = { querySelector: () => null, querySelectorAll: () => anchors };
  const chrome = { querySelector: (selector) => (selector === '.site-actions-fallback' ? actions : selector === '.site-bar' ? bar : null) };
  const events = [];
  const context = vm.createContext({
    navigator: { languages, language: languages[0] },
    localStorage: { getItem: (key) => (key in storage ? storage[key] : null), setItem: (key, value) => { storage[key] = String(value); } },
    aiFeedPostHog: { capture: (event, props) => events.push([event, JSON.parse(JSON.stringify(props))]) },
    document: {
      documentElement: { lang: ui?.locale || 'en', classList: { contains: () => false, add() {} } },
      querySelector: (selector) => (selector === '.site-chrome' ? chrome : null),
      createElement: element,
    },
    ...(ui ? { UI: ui, t: (key) => dictionary(ui.locale)[key] ?? key } : {}),
  });
  vm.runInContext(SCRIPT, context);
  const note = inserted.find((node) => node.attributes?.role === 'region');
  return {
    shown: Object.fromEntries(anchors.map((a) => [a.dataset.languageLocale, !a.hidden])),
    anchors,
    events,
    storage,
    note: note && {
      lang: note.lang,
      text: note.children[0].textContent,
      link: [note.children[1].href, note.children[1].textContent],
      keep: note.children[2].textContent,
      element: note,
      accept: () => note.children[1].click(),
      keepClick: () => note.children[2].click(),
    },
  };
}

const english = { locale: 'en', defaultLocale: 'en' };
const korean = { locale: 'ko', defaultLocale: 'en' };

test('a Korean page shows the EN link to a reader whose browser lists only Korean', () => {
  for (const ui of [korean, undefined]) {
    assert.deepEqual(runChrome({ links: ['en'], languages: ['ko-KR', 'ko'], ui }).shown, { en: true });
  }
});

test('an English page shows the KO link only to a reader whose browser prefers Korean', () => {
  assert.deepEqual(runChrome({ links: ['ko'], languages: ['en-US', 'en'], ui: english }).shown, { ko: false });
  assert.deepEqual(runChrome({ links: ['ko'], languages: ['en-US', 'ko-KR'], ui: english }).shown, { ko: true });
});

test('a region language link matches the browser by language and region, not simplified Chinese', () => {
  assert.deepEqual(runChrome({ links: ['zh-tw'], languages: ['zh-TW'], ui: english }).shown, { 'zh-tw': true });
  assert.deepEqual(runChrome({ links: ['zh-tw'], languages: ['zh-Hant-TW'], ui: english }).shown, { 'zh-tw': true });
  assert.deepEqual(runChrome({ links: ['zh-tw'], languages: ['zh-CN', 'zh'], ui: english }).shown, { 'zh-tw': false });
});

test('an English page suggests the Korean edition, in Korean, with a keep button in English', () => {
  const page = runChrome({ links: ['ko', 'ru', 'zh-tw'], languages: ['ko-KR', 'ko', 'en-US', 'en'], ui: english });
  assert.deepEqual(
    { lang: page.note.lang, text: page.note.text, link: page.note.link, keep: page.note.keep },
    { lang: 'ko', text: '이 페이지는 한국어로도 볼 수 있습니다.', link: ['/ko/', '한국어로 읽기 →'], keep: 'Keep English' },
  );
  assert.deepEqual(page.events, [['language_suggestion_shown', { suggested: 'ko', page_locale: 'en' }]]);
});

test('a static English page without a dictionary suggests too', () => {
  const page = runChrome({ links: ['ko'], languages: ['ko-KR'], ui: undefined });
  assert.equal(page.note.link[0], '/ko/');
  assert.equal(page.note.keep, 'Keep English');
});

test('a Korean page suggests English to an English browser, keeping Korean in Korean', () => {
  const page = runChrome({ links: ['en', 'ru'], languages: ['en-US'], ui: korean });
  assert.deepEqual(
    { text: page.note.text, link: page.note.link, keep: page.note.keep },
    { text: 'This page is also available in English.', link: ['/', 'Read in English →'], keep: '한국어로 계속 보기' },
  );
});

test('no suggestion when the page is already in the reader’s first available language', () => {
  assert.equal(runChrome({ links: ['ko'], languages: ['en-US', 'ko-KR'], ui: english }).note, undefined);
  assert.equal(runChrome({ links: ['en'], languages: ['ko-KR', 'en-US'], ui: korean }).note, undefined);
  assert.equal(runChrome({ links: ['zh-tw'], languages: ['zh-CN', 'zh'], ui: english }).note, undefined, 'no edition for the reader');
  assert.equal(runChrome({ links: ['ko'], languages: ['ko-KR'], ui: english, offers: false }).note, undefined, 'a page built before the suggestion');
});

test('keeping the language hides the line and it is never offered again', () => {
  const storage = {};
  const page = runChrome({ links: ['ko'], languages: ['ko-KR'], ui: english, storage });
  page.note.keepClick();
  assert.equal(page.note.element.removed, true);
  assert.equal(storage.ai_feed_language_choice_v1, 'en');
  assert.deepEqual(page.events.at(-1), ['language_suggestion_kept', { suggested: 'ko', page_locale: 'en' }]);
  assert.equal(runChrome({ links: ['ko'], languages: ['ko-KR'], ui: english, storage }).note, undefined);
});

test('accepting, or picking a language in the menu, is remembered', () => {
  const accepted = {};
  const page = runChrome({ links: ['ko'], languages: ['ko-KR'], ui: english, storage: accepted });
  page.note.accept();
  assert.equal(accepted.ai_feed_language_choice_v1, 'ko');
  assert.deepEqual(page.events.at(-1), ['language_suggestion_accepted', { suggested: 'ko', page_locale: 'en' }]);

  const picked = {};
  runChrome({ links: ['ru'], languages: ['en-US'], ui: english, storage: picked }).anchors[0].click();
  assert.equal(picked.ai_feed_language_choice_v1, 'ru');
  assert.equal(runChrome({ links: ['ko'], languages: ['ko-KR'], ui: english, storage: picked }).note, undefined);
});
