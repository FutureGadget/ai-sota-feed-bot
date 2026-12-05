// The home feed's item-level impressions (ui/templates/index.html): which
// sightings count as seen, and how queued sightings become `impression_batch`
// properties. Runs the template's own functions and constants.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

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

const constants = ['IMPRESSION_MIN_VISIBLE', 'IMPRESSION_BATCH_MAX'].map((name) => {
  const m = source.match(new RegExp(`const ${name} = [^;]+;`));
  assert.ok(m, `missing ${name}`);
  return m[0];
});
const context = vm.createContext({});
vm.runInContext(
  `${constants.join('\n')}\n${extractFunction('cardInView')}\n${extractFunction('impressionBatches')}\n`
  + 'globalThis.cardInView = cardInView; globalThis.impressionBatches = impressionBatches;',
  context,
);
const plain = (value) => JSON.parse(JSON.stringify(value));

const sighting = (ratio, height, viewport = 800, isIntersecting = ratio > 0) => ({
  isIntersecting,
  intersectionRatio: ratio,
  intersectionRect: { height },
  rootBounds: { height: viewport },
});

test('half of a card on screen counts as in view, less does not', () => {
  assert.equal(context.cardInView(sighting(0.5, 100)), true);
  assert.equal(context.cardInView(sighting(0.49, 98)), false);
  assert.equal(context.cardInView(sighting(1, 0, 800, false)), false);
});

test('a card taller than the viewport counts once it fills half the viewport', () => {
  assert.equal(context.cardInView(sighting(0.3, 400)), true);
  assert.equal(context.cardInView(sighting(0.3, 399)), false);
});

const brief = { key: 'brief|1|false', view: 'brief', range: '1', searching: false };
const all = { key: 'all|7|false', view: 'all', range: '7', searching: false };
const fields = (rank) => ({ item_id: `id${rank}`, source: 'openai_blog', rank_position: rank, run_id: 'run-1' });

test('one event per lens, carrying each card under the click event field names', () => {
  const batches = plain(context.impressionBatches([
    { lens: brief, fields: fields(1) },
    { lens: all, fields: fields(1) },
    { lens: brief, fields: fields(2) },
  ]));
  assert.deepEqual(batches, [
    { view: 'brief', range: '1', searching: false, count: 2, items: [fields(1), fields(2)] },
    { view: 'all', range: '7', searching: false, count: 1, items: [fields(1)] },
  ]);
});

test('a lens with more cards than the batch limit splits into several events', () => {
  const queue = Array.from({ length: 45 }, (_, i) => ({ lens: brief, fields: fields(i + 1) }));
  const batches = plain(context.impressionBatches(queue));
  assert.deepEqual(batches.map((b) => b.count), [20, 20, 5]);
  assert.deepEqual(
    batches.flatMap((b) => b.items.map((it) => it.rank_position)),
    queue.map((q) => q.fields.rank_position),
  );
});

test('an empty queue sends nothing', () => {
  assert.deepEqual(plain(context.impressionBatches([])), []);
});
