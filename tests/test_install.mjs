import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { PREVIEW, safariVersion, sheetSteps } from '../web/install.js';

// The install controller lives in web/site-chrome.js. These tests run the real
// script against a stub page and read window.aiFeedInstall.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');

function boot({ userAgent = '', maxTouchPoints = 0, standalone, displayMode = '', storage = {}, clipboard, ClipboardItem } = {}) {
  const listeners = {};
  const events = [];  // plain copies: objects made inside the vm are another realm
  const context = vm.createContext({
    navigator: { userAgent, maxTouchPoints, standalone, languages: ['en'], language: 'en', clipboard },
    ClipboardItem,
    Blob,
    document: {
      documentElement: { classList: { contains: () => false, add() {} } },
      querySelector: () => null,
    },
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
      setItem: (key, value) => {
        storage[key] = String(value);
      },
    },
    matchMedia: (query) => ({ matches: query === `(display-mode: ${displayMode})` }),
    addEventListener: (name, fn) => (listeners[name] = fn),
    aiFeedPostHog: { capture: (name, props) => events.push([name, JSON.parse(JSON.stringify(props))]) },
  });
  vm.runInContext(SCRIPT, context);
  return { install: context.aiFeedInstall, transfer: context.aiFeedTransfer, listeners, events, storage };
}

const UA = {
  androidChrome: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36',
  iphoneSafari: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
  // iOS 26 and later freeze the OS token at 18_6; only Version/ moves.
  iphoneSafari26: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1',
  iphoneSafari27: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.0 Mobile/15E148 Safari/604.1',
  ipadDesktop: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15',
  iphoneChrome: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0.6478.153 Mobile/15E148 Safari/604.1',
  iphoneFirefox: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) FxiOS/127.0 Mobile/15E148 Safari/605.1.15',
  kakao: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KAKAOTALK 10.4.0',
  kakaoAndroid: 'Mozilla/5.0 (Linux; Android 14; SM-S911N; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/126.0.0.0 Mobile Safari/537.36 KAKAOTALK/10.4.0',
  naver: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1 NAVER(inapp; search; 1000; 12.0.0)',
  instagram: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 Instagram 330.0.0.0',
  desktopChrome: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
};

const stateOf = (detect, input) => detect(input);

test('detection table', () => {
  const { detect } = boot().install;
  const rows = [
    ['Android Chrome with prompt', { userAgent: UA.androidChrome, hasPrompt: true }, 'prompt'],
    ['Android Chrome before the prompt', { userAgent: UA.androidChrome }, 'none'],
    ['iPhone Safari', { userAgent: UA.iphoneSafari }, 'ios'],
    ['iPadOS desktop UA with touch', { userAgent: UA.ipadDesktop, maxTouchPoints: 5 }, 'ios'],
    ['Mac Safari without touch', { userAgent: UA.ipadDesktop, maxTouchPoints: 0 }, 'none'],
    ['Chrome on iOS', { userAgent: UA.iphoneChrome }, 'ios'],
    ['Firefox on iOS', { userAgent: UA.iphoneFirefox }, 'none'],
    ['KakaoTalk on iOS', { userAgent: UA.kakao }, 'none'],
    ['KakaoTalk on Android, even with a prompt', { userAgent: UA.kakaoAndroid, hasPrompt: true }, 'none'],
    ['NAVER app on iOS (names Safari)', { userAgent: UA.naver }, 'none'],
    ['Instagram', { userAgent: UA.instagram }, 'none'],
    ['desktop Chrome with prompt', { userAgent: UA.desktopChrome, hasPrompt: true }, 'prompt'],
    ['desktop Chrome without prompt', { userAgent: UA.desktopChrome }, 'none'],
    ['display-mode standalone', { userAgent: UA.androidChrome, displayModeStandalone: true }, 'installed'],
    ['iPhone navigator.standalone', { userAgent: UA.iphoneSafari, standalone: true }, 'installed'],
  ];
  for (const [name, input, expected] of rows) assert.equal(stateOf(detect, input), expected, name);
});

test('the controller reads the page and follows beforeinstallprompt and appinstalled', () => {
  const { install, listeners, events } = boot({ userAgent: UA.androidChrome });
  const changes = [];
  install.onChange((state) => changes.push(state));
  assert.equal(install.state(), 'none');
  let prevented = false;
  let prompted = 0;
  const event = {
    preventDefault: () => (prevented = true),
    prompt: () => ++prompted,
    userChoice: Promise.resolve({ outcome: 'accepted' }),
  };
  listeners.beforeinstallprompt(event);
  assert.ok(prevented);
  assert.equal(install.state(), 'prompt');
  const done = install.start('desk');
  assert.equal(prompted, 1, 'prompt() runs inside the tap');
  assert.equal(install.state(), 'none', 'the event is single use');
  return done.then(() => {
    listeners.appinstalled();
    assert.equal(install.state(), 'installed');
    assert.deepEqual([...changes], ['prompt', 'none', 'installed']);
    assert.deepEqual(events.map(([name]) => name), ['install_cta_clicked', 'install_prompt_result', 'app_installed']);
    assert.deepEqual(events[0][1], { surface: 'desk', state: 'prompt' });
    assert.deepEqual(events[1][1], { surface: 'desk', outcome: 'accepted' });
  });
});

test('the installed app records its first launch once', () => {
  const storage = {};
  const first = boot({ userAgent: UA.androidChrome, displayMode: 'standalone', storage });
  assert.equal(first.install.state(), 'installed');
  assert.deepEqual(first.events, [['standalone_first_launch', {}]]);
  assert.equal(boot({ userAgent: UA.androidChrome, displayMode: 'standalone', storage }).events.length, 0);
});

test('a page records each local day once, keeping the last five', () => {
  const storage = { ai_feed_visit_days_v1: JSON.stringify(['2026-01-01', '2026-01-02', '2026-01-03', '2026-01-04', '2026-01-05']) };
  boot({ storage });
  const days = JSON.parse(storage.ai_feed_visit_days_v1);
  assert.equal(days.length, 5);
  assert.ok(!days.includes('2026-01-01'));
  boot({ storage });
  assert.equal(JSON.parse(storage.ai_feed_visit_days_v1).length, 5);
});

test('card eligibility', () => {
  const { cardEligible } = boot().install;
  const now = Date.UTC(2026, 11, 3);
  const base = { state: 'ios', coarse: true, width: 390, visitDays: 3, hasSaves: false, hasWatch: false, dismissedAt: 0, now };
  assert.equal(cardEligible(base), true);
  assert.equal(cardEligible({ ...base, state: 'prompt' }), true);
  for (const state of ['none', 'installed']) assert.equal(cardEligible({ ...base, state }), false, state);
  assert.equal(cardEligible({ ...base, coarse: false }), false, 'mouse pointer');
  assert.equal(cardEligible({ ...base, width: 768 }), false, 'tablet width');
  assert.equal(cardEligible({ ...base, visitDays: 2 }), false, 'two days is not enough');
  assert.equal(cardEligible({ ...base, visitDays: 1, hasSaves: true }), true, 'a saved story is enough');
  assert.equal(cardEligible({ ...base, visitDays: 1, hasWatch: true }), true, 'a Watchlist entry is enough');
  const day = 24 * 60 * 60 * 1000;
  assert.equal(cardEligible({ ...base, dismissedAt: now - 89 * day }), false, 'dismissed 89 days ago');
  assert.equal(cardEligible({ ...base, dismissedAt: now - 91 * day }), true, 'dismissed 91 days ago');
});

test('showCard reads storage, pointer and width', () => {
  const days = ['2026-01-01', '2026-01-02'];
  const storage = { ai_feed_visit_days_v1: JSON.stringify(days), ai_feed_saved_items_v1: JSON.stringify({ a: {} }) };
  const { install, listeners } = boot({ userAgent: UA.androidChrome, storage });
  assert.equal(install.showCard(), false, 'no install path yet');
  listeners.beforeinstallprompt({ preventDefault() {}, prompt() {}, userChoice: Promise.resolve({}) });
  // The stub has no (pointer: coarse) match and no innerWidth.
  assert.equal(install.showCard(), false);
});

test('Safari version comes from the Version token, not the frozen OS token', () => {
  assert.equal(safariVersion(UA.iphoneSafari27), 27);
  assert.equal(safariVersion(UA.iphoneSafari26), 26);
  assert.equal(safariVersion(UA.iphoneSafari), 17);
  assert.equal(safariVersion(UA.iphoneChrome), 0);
  assert.equal(safariVersion(''), 0);
});

test('sheet steps per browser and Safari version', () => {
  const ids = (input) => sheetSteps(input).map((step) => step.id);
  assert.deepEqual(ids({ browser: 'safari', version: 27 }), ['menu', 'shareViewMore', 'addWebApp']);
  assert.deepEqual(ids({ browser: 'safari', version: 28 }), ['menu', 'shareViewMore', 'addWebApp'], 'later Safari keeps the 27 path');
  assert.deepEqual(ids({ browser: 'safari', version: 26 }), ['shareCompact', 'viewMoreAdd']);
  assert.deepEqual(ids({ browser: 'safari', version: 18 }), ['shareSafari', 'add']);
  assert.deepEqual(ids({ browser: 'safari', version: 0 }), ['shareSafari', 'add'], 'no Version token');
  assert.deepEqual(ids({ browser: 'chromium', version: 27 }), ['shareChromium', 'addWebApp']);
});

test('each step names the glyphs the sheet draws, and its English fallback is the dictionary text', () => {
  const english = JSON.parse(fs.readFileSync(new URL('../config/ui/en.json', import.meta.url), 'utf8'));
  const glyphs = new Set(['share', 'menu', 'more', 'viewMore', 'add']);
  const seen = new Set();
  for (const browser of ['safari', 'chromium']) {
    for (const version of [0, 26, 27]) {
      for (const step of sheetSteps({ browser, version })) {
        seen.add(step.id);
        assert.equal(step.fallback, english[step.key], step.key);
        for (const [, name] of step.fallback.matchAll(/\{(\w+)\}/g)) assert.ok(glyphs.has(name), `${step.key} names {${name}}`);
      }
    }
  }
  assert.equal(seen.size, 8);
  assert.match(english['install.stepMenu'], /\{menu\}/);
  assert.match(english['install.stepShareCompact'], /\{more\}/);
});

test('the preview text falls back to the dictionary and its banner carries the real notification title', () => {
  const english = JSON.parse(fs.readFileSync(new URL('../config/ui/en.json', import.meta.url), 'utf8'));
  assert.deepEqual(Object.keys(PREVIEW).sort(), ['app', 'headline', 'noteTitle', 'now', 'push']);
  for (const { key, fallback } of Object.values(PREVIEW)) assert.equal(fallback, english[key], key);
  // pipeline/push_notify.py titles a front-page push with this key.
  assert.equal(PREVIEW.noteTitle.key, 'push.noteFront');
  const sender = fs.readFileSync(new URL('../pipeline/push_notify.py', import.meta.url), 'utf8');
  assert.match(sender, /"front": "push\.noteFront"/);
});

function fakeClipboard({ refuse = false } = {}) {
  const writes = [];
  return {
    writes,
    clipboard: {
      write: (items) => {
        writes.push(items);
        return refuse ? Promise.reject(new Error('NotAllowedError')) : Promise.resolve();
      },
    },
    ClipboardItem: class {
      constructor(data) {
        this.data = data;
      }
    },
  };
}

test('the iPhone install tap starts the clipboard write inside the tap when there is reading data', async () => {
  const fake = fakeClipboard();
  const storage = { ai_feed_watchlist_v1: JSON.stringify({ mcp: { added_at: 't' } }) };
  const { install, events } = boot({ userAgent: UA.iphoneSafari27, storage, ...fake });
  assert.equal(install.state(), 'ios');
  const done = install.start('desk');
  assert.equal(fake.writes.length, 1, 'the write is called before the tap handler returns');
  const item = fake.writes[0][0];
  assert.equal(typeof item.data['text/plain'].then, 'function', 'the item holds a promise of the code');
  await done.catch(() => {});
  assert.deepEqual(events[0], ['install_cta_clicked', { surface: 'desk', state: 'ios' }]);
});

test('the install tap copies nothing when there is nothing to move', async () => {
  for (const storage of [{}, { ai_feed_saved_items_v1: '{}', ai_feed_onboarding_done_v1: '1', theme: 'dark' }]) {
    const fake = fakeClipboard();
    const { install } = boot({ userAgent: UA.iphoneSafari26, storage, ...fake });
    await install.start('card').catch(() => {});
    assert.equal(fake.writes.length, 0, JSON.stringify(storage));
  }
});

test('the reading-data check counts saved stories, the Watchlist and follows', () => {
  const has = (storage) => boot({ storage }).transfer.hasData();
  assert.equal(has({}), false);
  assert.equal(has({ ai_feed_pinned_labels_v1: JSON.stringify(['agents']) }), false);
  assert.equal(has({ ai_feed_saved_items_v1: JSON.stringify({ a: {} }) }), true);
  assert.equal(has({ ai_feed_watchlist_v1: JSON.stringify({ mcp: {} }) }), true);
  assert.equal(has({ ai_feed_storyline_follows_v1: JSON.stringify({ loom: {} }) }), true);
  assert.equal(has({ ai_feed_saved_items_v1: '{broken' }), false);
});

test('a refused or impossible copy reports not copied instead of throwing', async () => {
  const storage = { ai_feed_saved_items_v1: JSON.stringify({ a: {} }) };
  const refused = boot({ storage, ...fakeClipboard({ refuse: true }) }).transfer.copy();
  assert.equal(await refused.copied, false);
  const missing = boot({ storage }).transfer.copy();
  assert.equal(await missing.copied, false);
});
