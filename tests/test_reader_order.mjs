import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import { READER_ORDER_DEFAULTS, readerOrder } from '../lib/reader-order.js';

const trial = JSON.parse(
  fs.readFileSync(new URL('./fixtures/reader_order_2026-12-05.json', import.meta.url), 'utf8')
).cards;

function card(id, reader, extra = {}) {
  const base = { id, title: id, source: 'src' };
  if (!reader) return { ...base, ...extra };
  const [job, distance, score] = reader;
  return { ...base, reader: { job, distance, measured: 0.8, actionable: 0.5, rubric: 'r' }, reader_score: score, ...extra };
}

const ids = (rows) => rows.map((r) => r.card.id);

test('the owner-approved trial day composes the approved top 12', () => {
  const order = readerOrder(trial);
  const top = order.slice(0, 12).map((r) => r.servedRank);
  assert.deepEqual(top, [8, 11, 19, 15, 1, 36, 29, 42, 47, 12, 14, 44]);
  const second = order.find((r) => r.servedRank === 54);
  assert.equal(second.seat, 'ranked', 'the second post from one X account loses its seat');
  assert.equal(second.held, 'account');
  const why = Object.fromEntries(order.filter((r) => r.held).map((r) => [r.servedRank, r.held]));
  assert.deepEqual(why, { 67: 'judge', 65: 'judge', 54: 'account', 41: 'new_limit', 5: 'new_limit' }, 'every card that outscored the last seat says why it has none');
  const hackerNews = order.slice(0, 12).filter((r) => r.card.source === 'hackernews_ai').length;
  assert.equal(hackerNews, 4, 'no cap per feed source: four proven Hacker News stories keep their seats');
  for (const served of [19, 42, 8, 11, 44, 15]) assert.ok(top.includes(served), `served ${served} is in the top 12`);
  for (const served of [2, 3, 4, 6, 7, 9]) assert.ok(!top.includes(served), `served ${served} is not in the top 12`);
  assert.equal(order.length, trial.length);
  assert.deepEqual([...order.map((r) => r.servedRank)].sort((a, b) => a - b), trial.map((_, i) => i + 1));
});

test('stories the per-source cap folded can reach the reader top', () => {
  const top = readerOrder(trial).slice(0, 12);
  const folded = top.filter((r) => r.card.beyond_cap).map((r) => r.servedRank);
  assert.ok(folded.includes(42) && folded.includes(44), `served 42 and 44 lift above the fold: ${folded}`);
});

test('with no labelled card the reader order is the served order', () => {
  const cards = ['a', 'b', 'c'].map((id) => card(id));
  const order = readerOrder(cards);
  assert.deepEqual(ids(order), ['a', 'b', 'c']);
  assert.deepEqual(order.map((r) => r.seat), ['unlabelled', 'unlabelled', 'unlabelled']);
  assert.deepEqual(order.map((r) => r.servedRank), [1, 2, 3]);
});

test('labelled cards lead by score and unlabelled cards follow in served order', () => {
  const cards = [
    card('u1'),
    card('low', ['proven', 'core', 0.2]),
    card('u2'),
    card('high', ['changed', 'core', 0.9]),
    card('noise', ['noise', 'core', 0.95]),
  ];
  const order = readerOrder(cards);
  assert.deepEqual(ids(order), ['high', 'low', 'noise', 'u1', 'u2']);
  assert.deepEqual(order.map((r) => r.seat), ['changed', 'proven', 'ranked', 'unlabelled', 'unlabelled']);
});

test('seat limits cap changed and core new stories, then any eligible card fills', () => {
  const cards = [
    ...[0.9, 0.89, 0.88, 0.87].map((s, i) => card(`c${i}`, ['changed', 'core', s])),
    ...[0.8, 0.79, 0.78, 0.77].map((s, i) => card(`n${i}`, ['new', 'core', s])),
    card('far-new', ['new', 'far', 0.99]),
  ];
  const order = readerOrder(cards, { size: 8 });
  const seats = Object.fromEntries(order.map((r) => [r.card.id, r.seat]));
  assert.equal(order.filter((r) => r.seat === 'changed').length, 3);
  assert.equal(order.filter((r) => r.seat === 'new').length, 4);
  assert.equal(seats['far-new'], 'fill', 'a new story that is not core enters only as fill');
  assert.equal(seats.c3, 'ranked', 'a fourth changed story waits behind the last free seat');
  assert.deepEqual(ids(order.slice(0, 8)), ['far-new', 'c0', 'c1', 'c2', 'n0', 'n1', 'n2', 'n3']);
  // With three new seats and no proven story to beat, the fourth new story
  // still gets in on its reduced score, ahead of the general fill.
  const three = Object.fromEntries(readerOrder(cards, { size: 8, newSeats: 3 }).map((r) => [r.card.id, r.seat]));
  assert.equal(three.n3, 'new');
  assert.equal(three['far-new'], 'fill');
  assert.equal(three.c3, 'ranked');
});

test('the seat counts and the judge floor are arguments', () => {
  const cards = [
    card('c0', ['changed', 'core', 0.9]),
    card('c1', ['changed', 'core', 0.8]),
    card('p0', ['proven', 'core', 0.5]),
  ];
  const order = readerOrder(cards, { size: 2, changedSeats: 1 });
  assert.deepEqual(ids(order), ['c0', 'p0', 'c1']);
  assert.deepEqual(order.map((r) => r.seat), ['changed', 'proven', 'ranked']);
  assert.equal(READER_ORDER_DEFAULTS.size, 12);
});

test('a card under the judge floor waits after the top; an unjudged one may lead', () => {
  const cards = [
    card('weak', ['changed', 'core', 0.95], { judge_score: 0.4 }),
    card('unjudged', ['proven', 'core', 0.5]),
    card('judged', ['proven', 'core', 0.6], { judge_score: 0.6 }),
  ];
  const order = readerOrder(cards);
  assert.deepEqual(ids(order), ['judged', 'unjudged', 'weak']);
  assert.equal(order[2].seat, 'ranked');
  assert.deepEqual(ids(readerOrder(cards, { judgeFloor: 0.3 })), ['weak', 'judged', 'unjudged']);
});

test('ties keep served order and a malformed label counts as unlabelled', () => {
  const cards = [
    card('second', ['proven', 'core', 0.5]),
    card('first', ['proven', 'core', 0.5]),
    { id: 'bad-job', reader: { job: 'other' }, reader_score: 0.9 },
    { id: 'no-score', reader: { job: 'changed', distance: 'core' } },
  ];
  assert.deepEqual(ids(readerOrder(cards)), ['second', 'first', 'bad-job', 'no-score']);
});

test('an X account holds one seat, and other sources are not capped', () => {
  const post = (id, score) => card(id, ['proven', 'core', score], { source: 'x_someone', type: 'opinion' });
  const article = (id, score) => card(id, ['proven', 'core', score], { source: 'hackernews_ai' });
  const order = readerOrder([post('p1', 0.9), post('p2', 0.8), article('a1', 0.7), article('a2', 0.6), article('a3', 0.5)], { size: 3 });
  assert.deepEqual(ids(order.slice(0, 3)), ['p1', 'a1', 'a2']);
  assert.equal(order.find((r) => r.card.id === 'p2').held, 'account');
  const two = readerOrder([post('p1', 0.9), post('p2', 0.8), article('a1', 0.7)], { size: 3, accountSeats: 2 });
  assert.deepEqual(ids(two.slice(0, 3)), ['p1', 'p2', 'a1']);
});

test('a new story past the new seats gets in only when it is clearly better than a proven one', () => {
  const news = [0.9, 0.89, 0.88, 0.87].map((sc, i) => card(`n${i}`, ['new', 'core', sc]));
  const fifth = (score) => card('n4', ['new', 'core', score]);
  const proven = card('p', ['proven', 'core', 0.3]);
  // The fifth new story counts at score * (0.7 * 0.7 + 0.3) = score * 0.79.
  const close = readerOrder([...news, fifth(0.37), proven], { size: 5 });
  assert.ok(ids(close.slice(0, 5)).includes('p'), '0.37 * 0.79 is under 0.3, so the proven story keeps the seat');
  assert.equal(close.find((r) => r.card.id === 'n4').held, 'new_limit');
  const clear = readerOrder([...news, fifth(0.5), proven], { size: 5 });
  assert.ok(ids(clear.slice(0, 5)).includes('n4'), '0.5 * 0.79 beats 0.3, so the fifth new story takes it');
  assert.equal(clear.find((r) => r.card.id === 'n4').seat, 'new');
});
