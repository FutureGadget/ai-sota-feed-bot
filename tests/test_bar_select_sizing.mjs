import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// The home lens row's selects show their current option, not a box as wide as
// their longest one: the Russian "24 ч" sat in a box sized for "30 дней".
// CSS field-sizing does it from the first paint; fitSelectToChoice measures
// the option only in a browser without it.

const html = fs.readFileSync(new URL('../web/ru/index.html', import.meta.url), 'utf8');

function grab(name) {
  const start = html.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `missing ${name}`);
  let depth = 0;
  for (let k = html.indexOf('{', start); k < html.length; k++) {
    if (html[k] === '{') depth++;
    else if (html[k] === '}' && --depth === 0) return html.slice(start, k + 1);
  }
  throw new Error(`unterminated ${name}`);
}

function fit({ fieldSizing }) {
  const select = { options: [{ textContent: '24 ч' }, { textContent: '30 дней' }], selectedIndex: 0, style: {} };
  const context = vm.createContext({
    CSS: { supports: (prop, value) => fieldSizing && prop === 'field-sizing' && value === 'content' },
    getComputedStyle: () => ({
      fontStyle: 'normal', fontWeight: '400', fontSize: '13px', fontFamily: 'Geist',
      paddingLeft: '12.8px', paddingRight: '30.4px', borderLeftWidth: '0px', borderRightWidth: '0px',
    }),
    document: {
      createElement: () => ({ getContext: () => ({ measureText: (text) => ({ width: text.length * 7 }) }) }),
    },
  });
  const start = html.indexOf('let selectMeasure;');
  const end = html.indexOf('\n', html.indexOf('const SELECTS_SIZE_TO_CONTENT'));
  vm.runInContext(`${html.slice(start, end)}\n${grab('fitSelectToChoice')}`, context);
  context.fitSelectToChoice(select);
  return select.style.width;
}

test('the lens row selects size to their content in CSS', () => {
  assert.match(html, /\.controls-bar select \{ field-sizing: content; \}/);
});

test('without field-sizing the script sizes a select to the option it shows', () => {
  assert.equal(fit({ fieldSizing: false }), `${Math.ceil(4 * 7 + 12.8 + 30.4) + 1}px`);
});

test('with field-sizing the script leaves the width to CSS', () => {
  assert.equal(fit({ fieldSizing: true }), undefined);
});
