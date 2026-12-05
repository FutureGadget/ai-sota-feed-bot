import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

import { uiRuntime } from './ui_runtime.mjs';

// rankedBecauseText exists twice - here in the feed shell and as _ranked_because
// in pipeline/render_static_pages.py for the crawler seed. Both are pinned to
// the same fixture so the two implementations cannot drift apart silently.
const readJson = (rel) => JSON.parse(fs.readFileSync(new URL(rel, import.meta.url), 'utf8'));
const samples = readJson('./fixtures/ranked_because_samples.json');

function extractBlock(source, header) {
  const start = source.indexOf(header);
  assert.notEqual(start, -1, `missing ${header}`);
  const brace = source.indexOf('{', start);
  let depth = 0;
  for (let i = brace; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') depth -= 1;
    if (depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${header}`);
}

function pageContext(pagePath) {
  const source = fs.readFileSync(new URL(pagePath, import.meta.url), 'utf8');
  const ctx = vm.createContext({});
  vm.runInContext(uiRuntime(source), ctx);
  vm.runInContext(extractBlock(source, 'function cleanText('), ctx);
  vm.runInContext(source.match(/const MECHANICAL_WHY = .*;\n/)[0], ctx);
  vm.runInContext(extractBlock(source, 'function isMechanicalWhy('), ctx);
  vm.runInContext(extractBlock(source, 'const SLOT_LABELS'), ctx);
  vm.runInContext(extractBlock(source, 'function rankedBecauseText('), ctx);
  return ctx;
}

const context = pageContext('../web/index.html');

test('ranking rationale matches the shared fixture', () => {
  for (const { item, expected } of samples) {
    assert.equal(context.rankedBecauseText(item), expected, JSON.stringify(item));
  }
});

test('missing items yield no rationale', () => {
  assert.equal(context.rankedBecauseText(null), '');
  assert.equal(context.rankedBecauseText(undefined), '');
});

test('a Brief ledger card states no ranking rationale: its order is the reader score', () => {
  const card = { matched_topics: ['agents'], time_decay_factor: 0.9, score_at_first_seen: 0.55 };
  assert.notEqual(context.rankedBecauseText(card), '');
  assert.equal(context.rankedBecauseText({ ...card, admitted_at: '2026-12-05T09:00:00Z' }), '');
});

test('non-finite scores and decay are skipped', () => {
  assert.equal(
    context.rankedBecauseText({ final_score: Number.NaN, time_decay_factor: Infinity }),
    '',
  );
});

// tests/test_slot_labels.py keeps SLOT_LABELS equal to the slots in
// config/ranking.yaml; this checks each edition names them in its language.
for (const { code, path_prefix: prefix } of readJson('../config/locales.json').locales) {
  test(`${code} names every slot from its dictionary`, () => {
    const ctx = pageContext(`../web${prefix}/index.html`);
    const ui = readJson(`../config/ui/${code}.json`);
    const slots = vm.runInContext('Object.keys(SLOT_LABELS)', ctx);
    assert.ok(slots.length > 0);
    for (const slot of slots) {
      assert.ok(ui[`slot.${slot}`], `config/ui/${code}.json has slot.${slot}`);
      assert.equal(
        ctx.rankedBecauseText({ slot }),
        ui['ranked.prefix'].replace('{parts}', ui[`slot.${slot}`]),
        `${code} ${slot}`,
      );
    }
  });
}
