import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// Runs the real web/sw.js against a stub ServiceWorkerGlobalScope and fires
// push and notificationclick events at it.

const SOURCE = fs.readFileSync(new URL('../web/sw.js', import.meta.url), 'utf8');
const ORIGIN = 'https://www.llm-digest.com';

function boot({ windows = [] } = {}) {
  const listeners = {};
  const shown = [];
  const opened = [];
  const self = {
    location: new URL(`${ORIGIN}/sw.js`),
    addEventListener: (name, fn) => (listeners[name] = fn),
    registration: {
      showNotification: async (title, options) => {
        shown.push({ title, options: JSON.parse(JSON.stringify(options)) });
      },
    },
    clients: {
      matchAll: async () => windows,
      openWindow: async (url) => opened.push(url),
    },
  };
  vm.runInNewContext(SOURCE, { self, URL, caches: {}, Response, fetch });
  const fire = async (name, event) => {
    let pending = Promise.resolve();
    listeners[name]({ ...event, waitUntil: (p) => (pending = p) });
    await pending;
  };
  return { fire, shown, opened };
}

const pushEvent = (payload) => ({
  data: payload === undefined ? null : { json: () => (typeof payload === 'string' ? JSON.parse(payload) : payload) },
});

test('a push shows its title, body and page', async () => {
  const sw = boot();
  await sw.fire('push', pushEvent({ title: '1면에 새로 올라온 기사', body: '제목\n외 1건', url: '/ko/story/aaaa?from=push' }));
  assert.deepEqual(sw.shown, [{
    title: '1면에 새로 올라온 기사',
    options: { body: '제목\n외 1건', icon: '/icon-192.png', data: { url: `${ORIGIN}/ko/story/aaaa?from=push` } },
  }]);
});

test('a push with no or broken data still shows a notification', async () => {
  const sw = boot();
  await sw.fire('push', pushEvent(undefined));
  await sw.fire('push', pushEvent('{not json'));
  assert.equal(sw.shown.length, 2);
  assert.equal(sw.shown[0].title, 'LLM Digest');
  assert.equal(sw.shown[1].options.data.url, `${ORIGIN}/`);
});

test('a push can only open this site', async () => {
  const sw = boot();
  await sw.fire('push', pushEvent({ title: 't', url: 'https://evil.example.com/phish' }));
  assert.equal(sw.shown[0].options.data.url, `${ORIGIN}/`);
});

function clickEvent(url) {
  let closed = false;
  return {
    event: { notification: { data: { url }, close: () => (closed = true) } },
    closed: () => closed,
  };
}

test('a tap opens the page when no app window is open', async () => {
  const sw = boot();
  const click = clickEvent(`${ORIGIN}/daily/2026-12-04?from=push`);
  await sw.fire('notificationclick', click.event);
  assert.equal(click.closed(), true);
  assert.deepEqual(sw.opened, [`${ORIGIN}/daily/2026-12-04?from=push`]);
});

test('a tap brings an open app window to the page instead of opening another', async () => {
  const calls = [];
  const win = {
    url: `${ORIGIN}/`,
    focus: async () => calls.push('focus'),
    navigate: async (url) => {
      calls.push(`navigate ${url}`);
      return win;
    },
  };
  const sw = boot({ windows: [win] });
  await sw.fire('notificationclick', clickEvent(`${ORIGIN}/story/aaaa?from=push`).event);
  assert.deepEqual(calls, ['focus', `navigate ${ORIGIN}/story/aaaa?from=push`]);
  assert.deepEqual(sw.opened, []);
});

test('a window that cannot navigate falls back to opening the page', async () => {
  const win = {
    url: `${ORIGIN}/`,
    focus: async () => {},
    navigate: async () => {
      throw new TypeError('not controlled');
    },
  };
  const sw = boot({ windows: [win] });
  await sw.fire('notificationclick', clickEvent(`${ORIGIN}/story/aaaa?from=push`).event);
  assert.deepEqual(sw.opened, [`${ORIGIN}/story/aaaa?from=push`]);
});
