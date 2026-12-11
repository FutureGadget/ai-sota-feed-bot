import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The desktop bar's destination links live in web/site-chrome.js. These tests
// run the real script against a stub page and read window.aiFeedChrome.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');

function boot() {
  const context = vm.createContext({
    navigator: { userAgent: '', maxTouchPoints: 0, languages: ['en'], language: 'en' },
    document: {
      documentElement: { classList: { contains: () => false, add() {} } },
      querySelector: () => null,
    },
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false }),
    addEventListener() {},
  });
  vm.runInContext(SCRIPT, context);
  return context.aiFeedChrome.barLinksToShow;
}

// A fresh array, so deepEqual compares values and not the vm realm's Array.
const barLinksToShow = boot();
const show = (input) => Array.from(barLinksToShow(input));

test('shows the links that fit, in order, counting the gap between them', () => {
  const widths = [80, 100, 110, 90, 120];
  assert.deepEqual(show({ widths, gap: 4, available: 1000 }), [0, 1, 2, 3, 4]);
  // 80 + 4 + 100 + 4 + 110 + 4 + 90 = 392
  assert.deepEqual(show({ widths, gap: 4, available: 392 }), [0, 1, 2, 3]);
  assert.deepEqual(show({ widths, gap: 4, available: 391.9 }), [0, 1, 2]);
  // Without the gaps all four would fit in 380.
  assert.deepEqual(show({ widths, gap: 4, available: 380 }), [0, 1, 2]);
});

test('a later short link never jumps ahead of a longer one that does not fit', () => {
  assert.deepEqual(show({ widths: [50, 50, 50, 300, 20], gap: 0, available: 200 }), [0, 1, 2]);
});

test('fewer than three links fit: none are shown', () => {
  const widths = [80, 100, 110];
  assert.deepEqual(show({ widths, gap: 4, available: 298 }), [0, 1, 2]);
  assert.deepEqual(show({ widths, gap: 4, available: 297 }), []);
  assert.deepEqual(show({ widths, gap: 4, available: 0 }), []);
  assert.deepEqual(show({ widths: [10, 10], gap: 0, available: 1000 }), []);
  assert.deepEqual(show({ widths: [], gap: 0, available: 1000 }), []);
});

test('the current page is shown even when it is further down the order', () => {
  const widths = [80, 100, 110, 90, 120, 70];
  // Four fit in 392; the current page (70) takes the last one's place: 80 + 100 + 110 + 70 + 12 = 372.
  assert.deepEqual(show({ widths, gap: 4, available: 392, current: 5 }), [0, 1, 2, 5]);
  // A wide current page costs two leading links: 80 + 100 + 120 + 8 = 308.
  assert.deepEqual(show({ widths, gap: 4, available: 310, current: 4 }), [0, 1, 4]);
  assert.deepEqual(show({ widths, gap: 4, available: 392, current: 1 }), [0, 1, 2, 3]);
  assert.deepEqual(show({ widths, gap: 4, available: 1000, current: 5 }), [0, 1, 2, 3, 4, 5]);
});

test('the current page does not bring the menu back under three links', () => {
  // 80 + 120 + 4 = 204 fits, but two links are not a menu.
  assert.deepEqual(show({ widths: [80, 100, 110, 90, 120], gap: 4, available: 210, current: 4 }), []);
});
