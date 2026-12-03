import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

// Runs the page's own resume rule, with its own constants, from the template.
const source = fs.readFileSync(new URL('../ui/templates/index.html', import.meta.url), 'utf8');

function extractFunction(name) {
  const start = source.indexOf(`function ${name}(`);
  assert.notEqual(start, -1, `missing ${name}`);
  const brace = source.indexOf(') {', start) + 2;
  let depth = 0;
  for (let i = brace; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') depth -= 1;
    if (depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${name}`);
}

const constants = ['RESUME_REFRESH_MS', 'RESUME_TOP_PX'].map((name) => {
  const m = source.match(new RegExp(`const ${name} = [^;]+;`));
  assert.ok(m, `missing ${name}`);
  return m[0];
});
const context = vm.createContext({});
vm.runInContext(`${constants.join('\n')}\n${extractFunction('resumeDecision')}\nglobalThis.RESUME_REFRESH_MS = RESUME_REFRESH_MS;`, context);

const MIN = 60 * 1000;
const base = { viewState: 'feed', dialogOpen: false, now: 1_000_000_000, fetchedAt: 1_000_000_000 - 11 * MIN, scrollY: 0 };
const decide = (over) => context.resumeDecision({ ...base, ...over });

test('the refresh threshold is ten minutes', () => {
  assert.equal(context.RESUME_REFRESH_MS, 10 * MIN);
});

test('a page hidden for under ten minutes does nothing', () => {
  assert.equal(decide({ fetchedAt: base.now - 9 * MIN }), 'none');
  assert.equal(decide({ fetchedAt: base.now - 10 * MIN + 1 }), 'none');
});

test('ten minutes or more near the top refreshes the feed', () => {
  assert.equal(decide({ fetchedAt: base.now - 10 * MIN }), 'refresh');
  assert.equal(decide({ scrollY: 199 }), 'refresh');
});

test('further down it only probes, so the reader keeps their place', () => {
  assert.equal(decide({ scrollY: 200 }), 'probe');
  assert.equal(decide({ scrollY: 5000 }), 'probe');
});

test('saved view, open dialog, or a feed that never loaded do nothing', () => {
  assert.equal(decide({ viewState: 'saved' }), 'none');
  assert.equal(decide({ dialogOpen: true }), 'none');
  assert.equal(decide({ fetchedAt: 0 }), 'none');
});
