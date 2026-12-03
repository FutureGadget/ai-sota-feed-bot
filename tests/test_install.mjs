import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { sheetSteps } from '../web/install.js';

// The install controller lives in web/site-chrome.js. These tests run the real
// script against a stub page and read window.aiFeedInstall.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');

function boot({ userAgent = '', maxTouchPoints = 0, standalone, displayMode = '', storage = {} } = {}) {
  const listeners = {};
  const events = [];  // plain copies: objects made inside the vm are another realm
  const context = vm.createContext({
    navigator: { userAgent, maxTouchPoints, standalone, languages: ['en'], language: 'en' },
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
  return { install: context.aiFeedInstall, listeners, events, storage };
}

const UA = {
  androidChrome: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36',
  iphoneSafari: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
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

test('sheet steps', () => {
  const ids = (input) => sheetSteps(input).map((step) => step.id);
  assert.deepEqual(ids({ browser: 'safari', hasData: false }), ['share', 'add']);
  assert.deepEqual(ids({ browser: 'safari', hasData: true }), ['copy', 'share', 'add']);
  assert.equal(sheetSteps({ browser: 'safari' })[0].key, 'install.stepShareSafari');
  assert.equal(sheetSteps({ browser: 'chromium' })[0].key, 'install.stepShareChromium');
});
