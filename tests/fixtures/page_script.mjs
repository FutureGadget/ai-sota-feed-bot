// Runs a page's own script without a browser and prints what it draws.
//
//   node tests/fixtures/page_script.mjs <page.html | model-comparison.mjs> < {"data": ..., "now": ms, "search": "?a=1"}
//
// Prints {element id: HTML}. tests/test_page_seeds.py compares it with the
// HTML pipeline/page_seeds.py writes into the page.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import vm from 'node:vm';

const file = process.argv[2];
const { data, now, search = '' } = JSON.parse(fs.readFileSync(0, 'utf8'));
const elements = new Map();
const element = (id) => {
  if (!elements.has(id)) {
    const classes = new Set();
    elements.set(id, {
      id, innerHTML: '', value: '', dataset: {}, style: {}, hidden: false, clientWidth: 1100,
      addEventListener() {}, setAttribute() {}, getAttribute: () => null, removeAttribute() {}, focus() {},
      contains: () => false, querySelector: () => null, querySelectorAll: () => [],
      classList: { add: (c) => classes.add(c), toggle() {} },
      set textContent(text) { this.innerHTML = String(text).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c])); },
    });
  }
  return elements.get(id);
};
const realNow = Date.now;
if (now) Date.now = () => now;
const document = {
  getElementById: element, querySelector: () => null, querySelectorAll: () => [],
  documentElement: { ...element('html'), dataset: {}, getAttribute: () => 'light' },
  addEventListener() {}, dispatchEvent() {}, activeElement: null, title: '',
};
const location = { search, pathname: '/', hash: '', hostname: 'www.llm-digest.com', origin: 'https://www.llm-digest.com' };
const globals = {
  document, location, history: { replaceState() {} }, localStorage: { getItem: () => null, setItem() {} },
  fetch: async () => ({ ok: true, status: 200, json: async () => data }),
  CustomEvent: class {}, matchMedia: () => ({ matches: false }), addEventListener() {},
};
if (file.endsWith('.mjs')) {
  Object.assign(globalThis, globals, { window: globals });
  element('writeDuration').value = 'default';
  await import(pathToFileURL(path.resolve(file)));
} else {
  const context = vm.createContext({ ...globals, URL, URLSearchParams, console, Date, setTimeout, clearTimeout });
  context.window = context;
  const scripts = [...fs.readFileSync(file, 'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
  for (const script of scripts) vm.runInContext(script, context);
}
await new Promise((resolve) => setTimeout(resolve, 20));
Date.now = realNow;
process.stdout.write(JSON.stringify(Object.fromEntries([...elements].map(([id, el]) => [id, el.innerHTML]))));
