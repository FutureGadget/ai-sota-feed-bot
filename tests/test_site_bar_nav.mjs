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
  return context.aiFeedChrome.barLinksThatFit;
}

const fit = boot();

test('shows the links that fit, in order, counting the gap between them', () => {
  const widths = [80, 100, 110, 90, 120];
  assert.equal(fit({ widths, gap: 4, available: 1000 }), 5);
  // 80 + 4 + 100 + 4 + 110 + 4 + 90 = 392
  assert.equal(fit({ widths, gap: 4, available: 392 }), 4);
  assert.equal(fit({ widths, gap: 4, available: 391.9 }), 3);
  // Without the gaps all four would fit in 380.
  assert.equal(fit({ widths, gap: 4, available: 380 }), 3);
});

test('a later short link never jumps ahead of a longer one that does not fit', () => {
  assert.equal(fit({ widths: [50, 50, 50, 300, 20], gap: 0, available: 200 }), 3);
});

test('fewer than three links fit: none are shown', () => {
  const widths = [80, 100, 110];
  assert.equal(fit({ widths, gap: 4, available: 298 }), 3);
  assert.equal(fit({ widths, gap: 4, available: 297 }), 0);
  assert.equal(fit({ widths, gap: 4, available: 0 }), 0);
  assert.equal(fit({ widths: [10, 10], gap: 0, available: 1000 }), 0);
  assert.equal(fit({ widths: [], gap: 0, available: 1000 }), 0);
});
