import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The edition picker on a static recap page names the edition on screen after
// Back. Chrome restores the option the reader picked to leave the page, and
// picking that option again fires no change, so the picker lied and stuck.

const source = fs.readFileSync(new URL('../pipeline/render_static_pages.py', import.meta.url), 'utf8');
const start = source.indexOf('PAGE_JS = """\\\n') + 'PAGE_JS = """\\\n'.length;
const PAGE_JS = source.slice(start, source.indexOf('"""', start));

function loadPage(values, current) {
  const options = values.map((value) => ({ value, defaultSelected: value === current }));
  const select = {
    options,
    selectedIndex: values.indexOf(current),
    listeners: {},
    addEventListener(type, fn) { this.listeners[type] = fn; },
    get value() { return options[this.selectedIndex].value; },
  };
  const windowListeners = {};
  const window = {
    location: { href: current },
    addEventListener(type, fn) { (windowListeners[type] ||= []).push(fn); },
  };
  const context = vm.createContext({
    window,
    location: window.location,
    localStorage: { setItem() {} },
    document: {
      documentElement: { getAttribute: () => null, setAttribute() {} },
      getElementById: (id) => (id === 'archive' ? select : null),
      querySelector: () => null,
    },
  });
  vm.runInContext(PAGE_JS, context);
  const fire = (type) => (windowListeners[type] || []).forEach((fn) => fn({ persisted: true }));
  return { select, window, fire };
}

const EDITIONS = ['/ko/daily/2026-12-07', '/ko/daily/2026-12-06', '/ko/daily/2026-12-05'];

test('Back to a recap page names its own edition in the picker again', () => {
  const page = loadPage(EDITIONS, '/ko/daily/2026-12-06');
  page.select.selectedIndex = 2; // the restored choice the reader left with
  page.fire('pageshow');
  assert.equal(page.select.value, '/ko/daily/2026-12-06');
});

test('picking an edition still opens it', () => {
  const page = loadPage(EDITIONS, '/ko/daily/2026-12-07');
  page.select.selectedIndex = 2;
  page.select.listeners.change();
  assert.equal(page.window.location.href, '/ko/daily/2026-12-05');
});
