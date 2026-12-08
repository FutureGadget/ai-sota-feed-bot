import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// When the site bar turns fixed it spans the viewport, but its content must
// stay in the page column the in-flow bar sat in, or the brand jumps sideways
// on scroll. site-chrome.js measures the in-flow edges into two custom
// properties and site-chrome.css pads the fixed bar with them.

const SCRIPT = fs.readFileSync(new URL('../web/site-chrome.js', import.meta.url), 'utf8');
const CSS = fs.readFileSync(new URL('../web/site-chrome.css', import.meta.url), 'utf8');

function keepFlowColumn() {
  const start = SCRIPT.indexOf('const keepFlowColumn = () => {');
  assert.notEqual(start, -1, 'site-chrome.js measures the in-flow column');
  const end = SCRIPT.indexOf('\n    };\n', start) + '\n    };'.length;
  return SCRIPT.slice(start, end);
}

function measure({ left, right, viewport, paddingLeft = '0px', paddingRight = '0px' }) {
  const props = {};
  const bar = {
    getBoundingClientRect: () => ({ left, right }),
    style: { setProperty: (name, value) => { props[name] = value; } },
  };
  const context = vm.createContext({
    bar,
    getComputedStyle: () => ({ paddingLeft, paddingRight }),
    document: { documentElement: { clientWidth: viewport } },
  });
  vm.runInContext(`${keepFlowColumn()}\nkeepFlowColumn();`, context);
  return props;
}

test('the fixed bar is padded to the in-flow bar content edges', () => {
  // A 936px home column centered in a 1280px viewport (with a 15px scrollbar).
  assert.deepEqual(measure({ left: 164.5, right: 1100.5, viewport: 1265 }), {
    '--site-bar-inset-left': '164.5px',
    '--site-bar-inset-right': '164.5px',
  });
  assert.deepEqual(measure({ left: 16, right: 374, viewport: 390, paddingLeft: '4px', paddingRight: '6px' }), {
    '--site-bar-inset-left': '20px',
    '--site-bar-inset-right': '22px',
  });
});

test('the fixed bar pads both sides from the measured column', () => {
  const rule = CSS.split('.site-bar.site-bar-fixed {', 2)[1].split('}', 1)[0];
  const padding = rule.match(/padding:([^;]+);/)[1].replace(/\s+/g, ' ').trim();
  assert.match(padding, /^calc\(0\.45rem \+ env\(safe-area-inset-top, 0px\)\) var\(--site-bar-inset-right, [^)]+\)\) 0\.55rem var\(--site-bar-inset-left, [^)]+\)\)$/);
});

test('the column is measured before every switch to fixed', () => {
  // fixBar is the one switch to fixed: engage, resize and the height probe use it.
  assert.equal(SCRIPT.split('classList.add("site-bar-fixed")').length - 1, 1);
  const start = SCRIPT.indexOf('const fixBar = () => {');
  const fixBar = SCRIPT.slice(start, SCRIPT.indexOf('\n    };\n', start));
  assert.ok(fixBar.indexOf('keepFlowColumn()') < fixBar.indexOf('classList.add("site-bar-fixed")'));
  const refresh = SCRIPT.slice(SCRIPT.indexOf('const refreshFixedSpacer'), SCRIPT.indexOf('window.addEventListener("resize", refreshFixedSpacer'));
  assert.ok(refresh.indexOf('unfixBar();') < refresh.search(/(?<!un)fixBar\(\);/));
});
