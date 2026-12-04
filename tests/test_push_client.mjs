import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The client half of Web Push: where it can work (web/site-chrome.js,
// window.aiFeedPush) and the opt-in flow against a mocked PushManager,
// Notification and /api/push (web/push.js).

const CHROME = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');
const P256DH = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 7)]).toString('base64url');
const AUTH = Buffer.alloc(16, 9).toString('base64url');
const VAPID = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 3)]).toString('base64url');

function bootChrome({ standalone = false, displayMode = '', userAgent = '', storage = {}, push = true, href = 'https://www.llm-digest.com/', events = [], replaced = [] } = {}) {
  const context = vm.createContext({
    navigator: { userAgent, maxTouchPoints: 0, standalone, languages: ['en'], language: 'en', ...(push ? { serviceWorker: {} } : {}) },
    isSecureContext: true,
    URL,
    performance: { getEntriesByType: () => [{ name: href }] },
    location: { href, pathname: new URL(href).pathname },
    history: { state: null, replaceState: (state, title, url) => replaced.push(url) },
    aiFeedPostHog: { capture: (name, props) => events.push([name, JSON.parse(JSON.stringify(props))]) },
    ...(push ? { PushManager: function PushManager() {}, Notification: { permission: 'default' } } : {}),
    document: {
      documentElement: { classList: { contains: () => false, add() {} } },
      querySelector: () => null,
      readyState: 'loading',
    },
    localStorage: {
      getItem: (key) => (key in storage ? storage[key] : null),
      setItem: (key, value) => (storage[key] = String(value)),
    },
    matchMedia: (query) => ({ matches: query === `(display-mode: ${displayMode})` }),
    addEventListener() {},
  });
  context.window = context;
  vm.runInContext(CHROME, context);
  return context.aiFeedPush;
}

const UA = {
  iphoneSafari: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1',
  androidChrome: 'Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36',
};

test('push works where the browser has it, and iPhone Safari is sent to the app', () => {
  assert.equal(bootChrome({ userAgent: UA.androidChrome }).support(), 'ready');
  assert.equal(bootChrome({ userAgent: UA.iphoneSafari, standalone: true }).support(), 'ready');
  assert.equal(bootChrome({ userAgent: UA.iphoneSafari, push: false }).support(), 'needs-app');
  assert.equal(bootChrome({ userAgent: UA.iphoneSafari }).support(), 'needs-app', 'a Safari tab never subscribes, even where the API shows');
  assert.equal(bootChrome({ userAgent: UA.androidChrome, push: false }).support(), 'none');
  const { detect } = bootChrome();
  assert.equal(detect({ secure: false, hasWorker: true, hasPush: true, hasNotification: true }), 'none');
});

test('the app card shows only in the installed app, after the Paste card, before an answer', () => {
  const { cardEligible } = bootChrome();
  const base = { support: 'ready', install: 'installed', permission: 'default' };
  assert.equal(cardEligible(base), true);
  assert.equal(cardEligible({ ...base, pasteOffered: true }), false);
  assert.equal(cardEligible({ ...base, install: 'prompt' }), false);
  assert.equal(cardEligible({ ...base, permission: 'granted' }), false);
  assert.equal(cardEligible({ ...base, permission: 'denied' }), false);
  assert.equal(cardEligible({ ...base, on: true }), false);
  assert.equal(cardEligible({ ...base, dismissed: true }), false);
  assert.equal(cardEligible({ ...base, support: 'needs-app' }), false);
});

test('opening a tapped push is counted once and the marker leaves the address', () => {
  const events = [];
  const replaced = [];
  bootChrome({ href: 'https://www.llm-digest.com/ko/story/aaaa?from=push', events, replaced });
  assert.deepEqual(events.filter(([name]) => name === 'push_open'), [['push_open', {}]]);
  assert.deepEqual(replaced, ['/ko/story/aaaa']);
  const quiet = [];
  bootChrome({ href: 'https://www.llm-digest.com/ko/story/aaaa', events: quiet });
  assert.deepEqual(quiet.filter(([name]) => name === 'push_open'), []);
});

// ------------------------------------------------------------- web/push.js
const store = {};
const posts = [];
const events = [];
const calls = [];
let permission = 'default';
let answer = 'granted';
let browserSub = null;
let postStatus = 200;
let subGate = null; // a promise getSubscription waits for

const subscriptionFor = (endpoint, key = VAPID) => ({
  endpoint,
  options: { applicationServerKey: Uint8Array.from(Buffer.from(key, 'base64url')).buffer },
  toJSON: () => ({ endpoint, keys: { p256dh: P256DH, auth: AUTH } }),
  unsubscribe: async () => {
    calls.push('unsubscribe');
    browserSub = null;
    return true;
  },
});
const registration = {
  pushManager: {
    getSubscription: async () => {
      const wait = subGate;
      subGate = null; // only the first caller waits
      if (wait) await wait;
      return browserSub;
    },
    subscribe: async (options) => {
      calls.push(['subscribe', options.userVisibleOnly, Buffer.from(options.applicationServerKey).toString('base64url')]);
      browserSub = subscriptionFor('https://fcm.googleapis.com/fcm/send/new');
      return browserSub;
    },
  },
};
Object.defineProperty(globalThis, 'navigator', {
  configurable: true,
  value: { serviceWorker: { getRegistration: async () => registration, register: async () => registration, ready: Promise.resolve(registration) } },
});
globalThis.localStorage = {
  getItem: (key) => (key in store ? store[key] : null),
  setItem: (key, value) => (store[key] = String(value)),
};
globalThis.Notification = {
  get permission() {
    return permission;
  },
  requestPermission: () => {
    calls.push('requestPermission');
    permission = answer;
    return Promise.resolve(answer);
  },
};
let serverKey = VAPID;
let configStatus = 200;
let gate = null; // a promise the next /api/push response waits for
globalThis.fetch = async (url, options = {}) => {
  if (url === '/api/client-config') return new Response(JSON.stringify({ push: { vapid_public_key: serverKey } }), { status: configStatus });
  posts.push(JSON.parse(options.body));
  if (gate) await gate;
  return new Response('{}', { status: postStatus });
};
globalThis.aiFeedPostHog = { capture: (name, props) => events.push([name, props]) };
globalThis.UI = { locale: 'ko' };

const push = await import('../web/push.js');

function reset() {
  for (const key of Object.keys(store)) delete store[key];
  posts.length = 0;
  events.length = 0;
  calls.length = 0;
  permission = 'default';
  answer = 'granted';
  browserSub = null;
  postStatus = 200;
  serverKey = VAPID;
  configStatus = 200;
  gate = null;
  subGate = null;
  globalThis.UI = { locale: 'ko' };
}

// These two run first: a key, once fetched, is kept for the page's life.
test('without a server key the app card never mounts', async () => {
  reset();
  serverKey = null;
  assert.equal(await push.mountPushCard(), null);
});

test('a failed config fetch is asked again next time', async () => {
  reset();
  configStatus = 503;
  assert.equal(await push.vapidKey(), null);
  configStatus = 200;
  assert.equal(await push.vapidKey(), VAPID);
});

test('a switch flipped while a sync is in flight is what the server ends up with', async () => {
  reset();
  await push.turnOn('desk');
  store.ai_feed_watchlist_v1 = JSON.stringify({ gemini: {} });
  let open;
  gate = new Promise((resolve) => (open = resolve));
  const loading = push.sync();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const flipped = push.setPref('front', false);
  gate = null;
  open();
  await loading;
  assert.equal(await flipped, true);
  assert.equal(push.readState().prefs.front, false);
  assert.equal(posts.at(-1).prefs.front, false);
});

test('turning off while a sync is in flight leaves no record behind', async () => {
  reset();
  await push.turnOn('desk');
  store.ai_feed_watchlist_v1 = JSON.stringify({ gemini: {} });
  let open;
  subGate = new Promise((resolve) => (open = resolve));
  const loading = push.sync();
  await new Promise((resolve) => setTimeout(resolve, 0));
  const off = push.turnOff();
  await new Promise((resolve) => setTimeout(resolve, 0));
  open();
  await Promise.all([loading, off]);
  assert.equal(posts.at(-1).action, 'unsubscribe');
  assert.equal(await push.sync(), 'off');
});

test('turning on asks first, subscribes with the server key, and saves the whole record', async () => {
  reset();
  store.ai_feed_watchlist_v1 = JSON.stringify({ 'claude-code': {}, gemini: {} });
  store.ai_feed_storyline_follows_v1 = JSON.stringify({ 'deepseek-flash': {} });
  const pending = push.turnOn('card');
  assert.deepEqual(calls, ['requestPermission'], 'the prompt starts inside the tap, before any await');
  assert.equal(await pending, 'on');
  assert.deepEqual(calls[1], ['subscribe', true, VAPID]);
  assert.equal(posts.length, 1);
  const { time_zone: timeZone, ...body } = posts[0];
  assert.ok(timeZone);
  assert.deepEqual(body, {
    action: 'subscribe',
    subscription: { endpoint: 'https://fcm.googleapis.com/fcm/send/new', keys: { p256dh: P256DH, auth: AUTH } },
    locale: 'ko',
    prefs: { paused: false, front: true, watch: true, storylines: true, recaps: true },
    watch: ['claude-code', 'gemini'],
    follows: ['deepseek-flash'],
  });
  assert.equal(push.readState().on, true);
  assert.deepEqual(events, [['push_enabled', { surface: 'card' }]]);
});

test('turning on announces itself so the app card can leave, and a failed save does not', async () => {
  // The card listens for this to go away when notifications are turned on
  // from Editor's Desk; before, it stayed until the app restarted.
  const target = new EventTarget();
  const heard = [];
  globalThis.addEventListener = target.addEventListener.bind(target);
  globalThis.removeEventListener = target.removeEventListener.bind(target);
  globalThis.dispatchEvent = target.dispatchEvent.bind(target);
  globalThis.addEventListener(push.PUSH_ON_EVENT, (event) => heard.push(event.detail.surface));
  try {
    reset();
    assert.equal(await push.turnOn('desk'), 'on');
    assert.deepEqual(heard, ['desk']);
    reset();
    postStatus = 500;
    assert.equal(await push.turnOn('card'), 'failed');
    assert.deepEqual(heard, ['desk'], 'nothing is announced when notifications did not turn on');
  } finally {
    delete globalThis.addEventListener;
    delete globalThis.removeEventListener;
    delete globalThis.dispatchEvent;
  }
});

test('a refused prompt saves nothing', async () => {
  reset();
  answer = 'denied';
  assert.equal(await push.turnOn('desk'), 'blocked');
  answer = 'default';
  permission = 'default';
  assert.equal(await push.turnOn('desk'), 'dismissed');
  assert.equal(posts.length, 0);
  assert.equal(push.readState().on, false);
  assert.deepEqual(events, []);
});

test('a failed save leaves notifications off', async () => {
  reset();
  postStatus = 503;
  assert.equal(await push.turnOn('desk'), 'failed');
  assert.equal(push.readState().on, false);
  assert.deepEqual(events, []);
});

test('sync sends only when the record changed', async () => {
  reset();
  await push.turnOn('desk');
  assert.equal(await push.sync(), 'current');
  assert.equal(posts.length, 1);
  store.ai_feed_watchlist_v1 = JSON.stringify({ 'claude-code': {} });
  assert.equal(await push.sync(), 'synced');
  assert.equal(posts.length, 2);
  assert.deepEqual(posts[1].watch, ['claude-code']);
});

test('an English-only page keeps the language notifications were turned on in', async () => {
  reset();
  await push.turnOn('desk');
  globalThis.UI = undefined;
  assert.equal(await push.sync(), 'current');
  assert.equal(push.readerLocale(push.readState(), { ui: undefined, pathname: '/story/abc' }), 'ko');
  assert.equal(push.readerLocale({ locale: '' }, { ui: undefined, pathname: '/zh-tw/daily/2026-12-04' }), 'zh-tw');
});

test('a subscription the browser dropped is made again on the next sync', async () => {
  reset();
  await push.turnOn('desk');
  browserSub = null;
  assert.equal(await push.sync(), 'current');
  assert.equal(calls.filter((c) => c[0] === 'subscribe').length, 2);
});

test('a subscription made with a rotated-out key is replaced', async () => {
  reset();
  await push.turnOn('desk');
  const oldKey = Buffer.concat([Buffer.from([4]), Buffer.alloc(64, 1)]).toString('base64url');
  browserSub = { ...subscriptionFor('https://fcm.googleapis.com/fcm/send/old', oldKey), unsubscribe: async () => calls.push('unsubscribe old') };
  push.writeState({ ...push.readState(), synced: '' });
  assert.equal(await push.sync(), 'synced');
  assert.ok(calls.includes('unsubscribe old'));
  assert.equal(calls.filter((c) => c[0] === 'subscribe').length, 2);
  assert.equal(posts.at(-1).subscription.endpoint, 'https://fcm.googleapis.com/fcm/send/new');
  assert.equal(await push.sync(), 'current', 'a subscription made with the current key is kept');
  assert.equal(calls.filter((c) => c[0] === 'subscribe').length, 2);
});

test('permission revoked in Settings turns notifications off here', async () => {
  reset();
  await push.turnOn('desk');
  permission = 'denied';
  assert.equal(await push.sync(), 'revoked');
  assert.equal(push.readState().on, false);
  assert.equal(posts.length, 1);
});

test('turning off deletes the record and the browser subscription', async () => {
  reset();
  await push.turnOn('desk');
  assert.equal(await push.turnOff(), true);
  assert.deepEqual(posts[1], { action: 'unsubscribe', endpoint: 'https://fcm.googleapis.com/fcm/send/new' });
  assert.ok(calls.includes('unsubscribe'));
  assert.equal(push.readState().on, false);
  assert.deepEqual(events.at(-1), ['push_disabled', {}]);
});

test('a switch saves the record, and a failed save puts the switch back', async () => {
  reset();
  await push.turnOn('desk');
  assert.equal(await push.setPref('front', false), true);
  assert.equal(posts.at(-1).prefs.front, false);
  assert.deepEqual(events.at(-1), ['push_prefs_changed', { pref: 'front', value: false }]);
  postStatus = 500;
  assert.equal(await push.setPref('paused', true), false);
  assert.equal(push.readState().prefs.paused, false);
});
