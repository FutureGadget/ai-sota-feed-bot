// web/posthog-client.js turns the mascot's `bubblebuddy` usage events
// (web/mascot/mascot.js USAGE_EVENT) into mascot_poke, mascot_drop and
// mascot_dismiss, with a fixed set of short string properties.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = fs.readFileSync(new URL('../web/posthog-client.js', import.meta.url), 'utf8');

function makeTarget() {
  const listeners = {};
  return {
    addEventListener(type, fn) {
      (listeners[type] ||= []).push(fn);
    },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter((f) => f !== fn);
    },
    dispatch(type, event = {}) {
      for (const fn of [...(listeners[type] || [])]) fn({ type, ...event });
    },
  };
}

// Loads the client with a PostHog stub. `beforeReady` runs before the SDK
// has loaded, while captures still queue.
async function load(beforeReady = () => {}) {
  const captured = [];
  const win = makeTarget();
  const doc = makeTarget();
  doc.visibilityState = 'visible';
  Object.assign(win, {
    location: new URL('https://www.llm-digest.com/ko/'),
    history: { state: null, replaceState() {} },
    crypto: { randomUUID: () => '11111111-2222-4333-8444-555555555555' },
    document: doc,
    innerHeight: 800,
    requestAnimationFrame() {},
    setTimeout: () => 0,
    clearTimeout() {},
    posthog: {
      __SV: 1,
      init: (_key, config) => config.loaded(win.posthog),
      register() {},
      identify() {},
      capture: (event, props) => captured.push([event, props]),
    },
  });
  const context = vm.createContext({
    URL,
    window: win,
    document: doc,
    localStorage: { getItem: () => null, setItem() {} },
    fetch: async () => ({
      ok: true,
      json: async () => ({ posthog: { enabled: true, project_api_key: 'phc_test' } }),
    }),
    console: { debug() {} },
    Date,
  });
  vm.runInContext(source, context);
  const buddy = (detail) => doc.dispatch('bubblebuddy', { detail });
  beforeReady(buddy);
  await new Promise((resolve) => setImmediate(resolve));
  return {
    buddy,
    mascot: () =>
      JSON.parse(JSON.stringify(captured.filter(([e]) => e.startsWith('mascot_')))),
  };
}

test('a drop reaches mascot_drop with exactly the four properties', async () => {
  const h = await load();
  h.buddy({ type: 'drop', placement: 'perched', pointerType: 'touch', perch: 'article' });
  assert.deepEqual(h.mascot(), [
    ['mascot_drop', { placement: 'perched', pointer_type: 'touch', perch: 'article', path: '/ko/' }],
  ]);
});

test('poke and dismiss map to their own events, with a missing perch as null', async () => {
  const h = await load();
  h.buddy({ type: 'poke', placement: 'home', pointerType: 'keyboard', perch: null });
  h.buddy({ type: 'dismiss', placement: null, pointerType: 'mouse' });
  assert.deepEqual(h.mascot(), [
    ['mascot_poke', { placement: 'home', pointer_type: 'keyboard', perch: null, path: '/ko/' }],
    ['mascot_dismiss', { placement: null, pointer_type: 'mouse', perch: null, path: '/ko/' }],
  ]);
});

test('an unknown type, an inherited name or a missing detail captures nothing', async () => {
  const h = await load();
  for (const detail of [{ type: 'appear' }, { type: 'toString' }, { type: 'constructor' }, null, 'drop']) {
    h.buddy(detail);
  }
  assert.deepEqual(h.mascot(), []);
});

test('an object or a long string in a property is never forwarded raw', async () => {
  const h = await load();
  const long = 'x'.repeat(500);
  h.buddy({ type: 'drop', placement: { kind: 'perched' }, pointerType: long, perch: { id: 'secret', text: 'page text' } });
  const [[, props]] = h.mascot();
  assert.equal(props.placement, null);
  assert.equal(props.perch, null);
  assert.ok(props.pointer_type.length <= 32, 'long strings are cut short');
  assert.deepEqual(Object.keys(props).sort(), ['path', 'perch', 'placement', 'pointer_type']);
});

test('an event before PostHog loads is queued and sent once it does', async () => {
  const h = await load((buddy) => buddy({ type: 'poke', placement: 'home', pointerType: 'mouse', perch: null }));
  assert.deepEqual(h.mascot().map(([e]) => e), ['mascot_poke']);
});
