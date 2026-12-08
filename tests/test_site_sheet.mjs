import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// web/site-chrome.js builds the one modal the Editor's Desk and the iPhone
// install sheet share (globalThis.aiFeedSheet). These tests run the real script
// against a stub page with no site bar, which defines the sheet and stops, then
// drive the sheet the way a reader on a phone does.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');

function element(tag, page) {
  const listeners = {};
  const classes = new Set();
  const node = {
    tag, children: [], attributes: {}, dataset: {}, style: {}, parent: null, scrollTop: 0, offsetHeight: 800,
    scrollHeight: 2000, clientHeight: 800, open: false,
    classList: {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
      contains: (name) => classes.has(name),
    },
    set className(value) { classes.clear(); value.split(/\s+/).filter(Boolean).forEach((name) => classes.add(name)); },
    get className() { return [...classes].join(' '); },
    append(...nodes) { nodes.forEach((child) => { child.parent = node; node.children.push(child); }); },
    setAttribute(name, value) { node.attributes[name] = String(value); },
    getAttribute(name) { return node.attributes[name] ?? null; },
    contains(other) { for (let n = other; n; n = n.parent) if (n === node) return true; return false; },
    addEventListener(type, fn) { (listeners[type] ||= []).push(fn); },
    removeEventListener(type, fn) { listeners[type] = (listeners[type] || []).filter((f) => f !== fn); },
    dispatch(type, event = {}) {
      const full = { type, target: node, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...event };
      for (let n = full.target; n; n = n.parent) (n.listeners[type] || []).slice().forEach((fn) => fn(full));
      return full;
    },
    focus() { page.active = node; },
    showModal() { node.open = true; },
    close() { if (!node.open) return; node.open = false; node.dispatch('close'); },
    listeners,
  };
  node.style.removeProperty = (name) => { delete node.style[name]; };
  return node;
}

function page({ width = 393, reduceMotion = false } = {}) {
  const state = { active: null, timers: new Map(), nextTimer: 1, windowListeners: new Set() };
  const body = element('body', state);
  const media = (query) => ({
    matches: query.includes('max-width: 640px') ? width <= 640 : query.includes('reduced-motion') ? reduceMotion : false,
  });
  const context = vm.createContext({
    navigator: { languages: ['en'], language: 'en' },
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: media,
    addEventListener: (type, fn) => state.windowListeners.add(fn),
    removeEventListener: (type, fn) => state.windowListeners.delete(fn),
    requestAnimationFrame: (fn) => fn(),
    setTimeout: (fn) => { state.timers.set(state.nextTimer, fn); return state.nextTimer++; },
    clearTimeout: (id) => state.timers.delete(id),
    scrollY: 0,
    scrollTo() {},
    document: {
      body,
      documentElement: { lang: 'en', classList: element('html', state).classList },
      querySelector: () => null,
      createElement: (tag) => element(tag, state),
    },
  });
  context.window = context;
  vm.runInContext(SCRIPT, context);
  const sheet = context.aiFeedSheet({ className: 'site-browse-dialog', title: "Editor's Desk" });
  const [head] = sheet.panel.children;
  const close = head.children.find((child) => child.className === 'site-dialog-close');
  const heading = head.children.find((child) => child.tag === 'h2');
  const runTimers = () => {
    const due = [...state.timers.values()];
    state.timers.clear();
    due.forEach((fn) => fn());
  };
  return { ...sheet, head, close, heading, state, runTimers };
}

const touch = (sheet, type, y, target, timeStamp, fingers = 1) =>
  sheet.dialog.dispatch(type, { target, timeStamp, cancelable: true, touches: type === 'touchend' ? [] : Array(fingers).fill({ clientY: y }) });

// A finger moving from y0 by dy over steps, one frame (16ms) a step.
function drag(sheet, target, y0, dy, steps = 10) {
  touch(sheet, 'touchstart', y0, target, 0);
  const moves = [];
  for (let i = 1; i <= steps; i++) moves.push(touch(sheet, 'touchmove', y0 + (dy * i) / steps, target, i * 16));
  touch(sheet, 'touchend', y0 + dy, target, steps * 16);
  return moves;
}

test('opening moves focus to the title, not to Close', () => {
  const sheet = page();
  sheet.open();
  assert.equal(sheet.dialog.open, true);
  assert.equal(sheet.state.active, sheet.heading);
  assert.equal(sheet.heading.tabIndex, -1);
  assert.equal(sheet.close.getAttribute('aria-label'), 'Close');
});

test('Close slides the phone sheet down before the dialog closes', async () => {
  const sheet = page();
  sheet.open();
  sheet.close.dispatch('click');
  assert.equal(sheet.dialog.open, true);
  assert.equal(sheet.dialog.classList.contains('is-closing'), true);
  sheet.dialog.dispatch('animationend', { animationName: 'site-fade-out' });
  assert.equal(sheet.dialog.open, true, 'the backdrop fading out does not close the sheet');
  sheet.dialog.dispatch('animationend', { animationName: 'site-sheet-out' });
  assert.equal(sheet.dialog.open, false);
  assert.equal(sheet.dialog.classList.contains('is-closing'), false);
  await sheet.shut();
});

test('a close without the slide leaves nothing to close the sheet reopened', () => {
  const sheet = page();
  sheet.open();
  sheet.dialog.dispatch('cancel');
  sheet.dialog.close();
  sheet.open();
  sheet.runTimers();
  sheet.dialog.dispatch('animationend', { animationName: 'site-sheet-out' });
  assert.equal(sheet.dialog.open, true);
});

test('Escape closes the sheet through the same slide', () => {
  const sheet = page();
  sheet.open();
  const event = sheet.dialog.dispatch('cancel');
  assert.equal(event.defaultPrevented, true);
  assert.equal(sheet.dialog.classList.contains('is-closing'), true);
  sheet.runTimers();
  assert.equal(sheet.dialog.open, false);
});

test('a closed sheet leaves no listener on the window', () => {
  const sheet = page();
  const before = sheet.state.windowListeners.size;
  sheet.open();
  assert.ok(sheet.state.windowListeners.size > before);
  sheet.dialog.close();
  assert.equal(sheet.state.windowListeners.size, before);
});

test('with reduced motion, or on a wide screen, Close closes at once', () => {
  for (const options of [{ reduceMotion: true }, { width: 1280 }]) {
    const sheet = page(options);
    sheet.open();
    sheet.close.dispatch('click');
    assert.equal(sheet.dialog.open, false, JSON.stringify(options));
  }
});

test('dragging the head down far enough closes the sheet', () => {
  const sheet = page();
  sheet.open();
  const moves = drag(sheet, sheet.heading, 100, 300);
  assert.ok(moves.every((move) => move.defaultPrevented));
  assert.equal(sheet.dialog.classList.contains('is-closing'), true);
  sheet.runTimers();
  assert.equal(sheet.dialog.open, false);
});

test('a short slow drag puts the sheet back', () => {
  const sheet = page();
  sheet.open();
  touch(sheet, 'touchstart', 100, sheet.heading, 0);
  touch(sheet, 'touchmove', 110, sheet.heading, 16);
  touch(sheet, 'touchmove', 150, sheet.heading, 32);
  assert.equal(sheet.dialog.style.transform, 'translateY(40px)');
  touch(sheet, 'touchmove', 151, sheet.heading, 400);
  touch(sheet, 'touchend', 151, sheet.heading, 416);
  assert.equal(sheet.dialog.open, true);
  assert.equal(sheet.dialog.classList.contains('is-closing'), false);
  assert.equal(sheet.dialog.style.transform, undefined);
});

test('a tap that drifts a few pixels leaves the sheet in place', () => {
  const sheet = page();
  sheet.open();
  touch(sheet, 'touchstart', 100, sheet.heading, 0);
  touch(sheet, 'touchmove', 104, sheet.heading, 16);
  touch(sheet, 'touchend', 104, sheet.heading, 32);
  assert.equal(sheet.dialog.style.transform, undefined);
  assert.equal(sheet.dialog.classList.contains('is-dragging'), false);
});

test('a second finger puts a dragged sheet back', () => {
  const sheet = page();
  sheet.open();
  touch(sheet, 'touchstart', 100, sheet.heading, 0);
  touch(sheet, 'touchmove', 110, sheet.heading, 16);
  touch(sheet, 'touchmove', 210, sheet.heading, 32);
  touch(sheet, 'touchstart', 210, sheet.heading, 48, 2);
  touch(sheet, 'touchmove', 400, sheet.heading, 64, 2);
  touch(sheet, 'touchend', 400, sheet.heading, 80);
  assert.equal(sheet.dialog.open, true);
  assert.equal(sheet.dialog.style.transform, undefined);
  assert.equal(sheet.dialog.classList.contains('is-dragging'), false);
});

test('a quick flick down from the top of the content closes the sheet', () => {
  const sheet = page();
  sheet.open();
  const row = element('a', sheet.state);
  sheet.panel.append(row);
  drag(sheet, row, 400, 60, 3);
  assert.equal(sheet.dialog.classList.contains('is-closing'), true);
});

test('dragging scrolled content scrolls it instead of moving the sheet', () => {
  const sheet = page();
  sheet.open();
  const row = element('a', sheet.state);
  sheet.panel.append(row);
  sheet.panel.scrollTop = 300;
  const moves = drag(sheet, row, 400, 300);
  assert.ok(moves.every((move) => !move.defaultPrevented));
  assert.equal(sheet.dialog.style.transform, undefined);
  assert.equal(sheet.dialog.open, true);
});

test('pushing the content up at its top scrolls it', () => {
  const sheet = page();
  sheet.open();
  const row = element('a', sheet.state);
  sheet.panel.append(row);
  const moves = drag(sheet, row, 400, -200);
  assert.ok(moves.every((move) => !move.defaultPrevented));
  assert.equal(sheet.dialog.open, true);
});

test('a finger that drifts down before pushing up still scrolls', () => {
  const sheet = page();
  sheet.open();
  const row = element('a', sheet.state);
  sheet.panel.append(row);
  touch(sheet, 'touchstart', 400, row, 0);
  touch(sheet, 'touchmove', 401, row, 16);
  const up = [2, 3, 4, 5].map((i) => touch(sheet, 'touchmove', 401 - i * 40, row, i * 16));
  assert.ok(up.every((move) => !move.defaultPrevented));
  assert.equal(sheet.dialog.style.transform, undefined);
});
