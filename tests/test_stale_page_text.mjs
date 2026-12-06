import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { uiRuntime } from './ui_runtime.mjs';

// A browser can show an older copy of a page with today's scripts: the server
// answers every script URL with the current file, whatever ?v= the page asks
// for. That page's dictionary lacks the keys added since it was built. These
// tests run each external script's real tr() against the Korean home page's
// real t() and dictionary, with one key removed the way an older page lacks it.

const SCRIPTS = ['home-sections', 'install', 'nav-updates', 'push', 'reader-transfer', 'site-chrome', 'subscribe-inline', 'watchlist'];
const KEY = 'install.hint';
const ENGLISH = 'Open LLM Digest from your Home Screen like an app';
const KOREAN_PAGE = fs.readFileSync(new URL('../web/ko/index.html', import.meta.url), 'utf8');

function trSource(script) {
  const source = fs.readFileSync(new URL(`../web/${script}.js`, import.meta.url), 'utf8');
  const start = source.search(/(?:const tr = \(|function tr\()/);
  assert.notEqual(start, -1, `${script}.js has no tr()`);
  const brace = source.indexOf('{', start);
  let depth = 0;
  for (let i = brace; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') depth -= 1;
    if (depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated tr() in ${script}.js`);
}

function trOnPage(script, { withoutKey } = {}) {
  const context = vm.createContext({});
  vm.runInContext(uiRuntime(KOREAN_PAGE), context);
  if (withoutKey) vm.runInContext(`delete window.UI.strings[${JSON.stringify(withoutKey)}];`, context);
  return vm.runInContext(`${trSource(script)}\ntr;`, context);
}

for (const script of SCRIPTS) {
  test(`${script}.js shows the English text for a key the page's dictionary lacks`, () => {
    const tr = trOnPage(script, { withoutKey: KEY });
    assert.equal(tr(KEY, ENGLISH), ENGLISH);
    assert.equal(tr(KEY, 'Copied {n}', { n: 3 }), 'Copied 3');
  });

  test(`${script}.js still reads a key the page's dictionary has`, () => {
    const tr = trOnPage(script);
    const korean = tr(KEY, ENGLISH);
    assert.notEqual(korean, ENGLISH);
    assert.notEqual(korean, KEY);
  });
}

test('every script that reads the page dictionary is covered', () => {
  const readers = fs
    .readdirSync(new URL('../web/', import.meta.url))
    .filter((name) => name.endsWith('.js') && /globalThis\.t\b/.test(fs.readFileSync(new URL(`../web/${name}`, import.meta.url), 'utf8')))
    .map((name) => name.slice(0, -3))
    .sort();
  assert.deepEqual(readers, SCRIPTS);
});
