import assert from 'node:assert/strict';
import fs from 'node:fs';
import test from 'node:test';

import { READER_ORDER_DEFAULTS, readerOrder, readerOrderOptions } from '../lib/reader-order.js';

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

const served = (rows) => rows.map((r) => r.card.served);

test('the owner-approved trial day composes the approved top 12', () => {
  const order = readerOrder(trial);
  const top = served(order.slice(0, 12));
  assert.deepEqual(top, [8, 11, 19, 15, 1, 36, 29, 42, 47, 12, 14, 44]);
  const second = order.find((r) => r.card.served === 54);
  assert.equal(second.seat, 'ranked', 'the second post from one X account loses its seat');
  assert.equal(second.held, 'account');
  const why = Object.fromEntries(order.filter((r) => r.held).map((r) => [r.card.served, r.held]));
  assert.deepEqual(why, { 67: 'judge', 65: 'judge', 54: 'account', 41: 'new_limit', 5: 'new_limit' }, 'every card that outscored the last seat says why it has none');
  const hackerNews = order.slice(0, 12).filter((r) => r.card.source === 'hackernews_ai').length;
  assert.equal(hackerNews, 4, 'no cap per feed source: four proven Hacker News stories keep their seats');
  for (const n of [2, 3, 4, 6, 7, 9]) assert.ok(!top.includes(n), `card ${n} of the old order is not in the top 12`);
  assert.equal(order.length, trial.length);
  assert.deepEqual([...served(order)].sort((a, b) => a - b), trial.map((_, i) => i + 1));
});

test('the twelve do not depend on the order the cards arrive in', () => {
  const expected = served(readerOrder(trial));
  assert.deepEqual(served(readerOrder([...trial].reverse())).slice(0, 12), expected.slice(0, 12));
});

test('with no labelled card the Brief is every card, newest first', () => {
  const cards = [
    card('old', null, { first_seen: '2026-12-05T01:00:00Z' }),
    card('new', null, { first_seen: '2026-12-05T09:00:00Z' }),
    card('mid', null, { first_seen: '2026-12-05T05:00:00Z' }),
  ];
  const order = readerOrder(cards);
  assert.deepEqual(ids(order), ['new', 'mid', 'old']);
  assert.deepEqual(order.map((r) => r.seat), ['unlabelled', 'unlabelled', 'unlabelled']);
});

test('seated cards lead by score, unlabelled ones take the free places, newest first', () => {
  const cards = [
    card('u-old', null, { first_seen: '2026-12-05T01:00:00Z' }),
    card('low', ['proven', 'core', 0.2]),
    card('u-new', null, { first_seen: '2026-12-05T09:00:00Z' }),
    card('high', ['changed', 'core', 0.9]),
    card('noise', ['noise', 'core', 0.95]),
  ];
  const order = readerOrder(cards);
  assert.deepEqual(ids(order), ['high', 'low', 'u-new', 'u-old', 'noise'], 'a noise story never sits ahead of one nobody has labelled');
  assert.deepEqual(order.map((r) => r.seat), ['changed', 'proven', 'unlabelled', 'unlabelled', 'ranked']);
  const tight = readerOrder(cards, { size: 3 });
  assert.deepEqual(ids(tight), ['high', 'low', 'u-new', 'noise', 'u-old'], 'one free place, then the ranked card, then the rest');
  const full = readerOrder(cards, { size: 2 });
  assert.deepEqual(ids(full), ['high', 'low', 'noise', 'u-new', 'u-old'], 'with every place seated the labelled cards come first');
});

test('the lead is never a paper or a video: the best seated card that is neither moves up', () => {
  const cards = [
    card('paper', ['new', 'core', 0.9], { type: 'paper' }),
    card('video', ['proven', 'core', 0.8], { type: 'video' }),
    card('post', ['proven', 'core', 0.7]),
    card('research-slot', ['proven', 'core', 0.6], { v2_slot: 'research_watch' }),
  ];
  assert.deepEqual(ids(readerOrder(cards)), ['post', 'paper', 'video', 'research-slot']);
  assert.deepEqual(ids(readerOrder(cards.filter((c) => c.id !== 'post'))), ['paper', 'video', 'research-slot'], 'a day of nothing else keeps its paper lead');
});

test('the lead rule holds with no labels, and a held or noise card never takes the lead', () => {
  const unlabelled = [
    card('paper', null, { type: 'paper', first_seen: '2026-12-05T09:00:00Z' }),
    card('post', null, { first_seen: '2026-12-05T05:00:00Z' }),
  ];
  assert.deepEqual(ids(readerOrder(unlabelled)), ['post', 'paper']);
  const seatedPaper = card('paper', ['new', 'core', 0.9], { type: 'paper' });
  const rejects = [card('noise', ['noise', 'core', 0.5]), card('weak', ['proven', 'core', 0.8], { judge_score: 0.4 })];
  assert.deepEqual(ids(readerOrder([seatedPaper, ...rejects])), ['paper', 'weak', 'noise'], 'with only held and noise cards beside it, the paper leads');
  assert.deepEqual(
    ids(readerOrder([seatedPaper, ...rejects, unlabelled[1]])),
    ['post', 'paper', 'weak', 'noise'],
    'when every seated card is a paper, an unlabelled story in the twelve leads'
  );
  assert.deepEqual(
    ids(readerOrder([seatedPaper, ...rejects, unlabelled[1]], { size: 1 })),
    ['paper', 'weak', 'noise', 'post'],
    'an unlabelled story outside the twelve does not'
  );
});

test('cards of one run are newest published first, so a batch of papers does not lead it', () => {
  const run = '2026-12-05T02:07:00Z';
  const papers = Array.from({ length: 13 }, (_, i) =>
    card(`paper${i}`, null, { type: 'paper', url: `https://arxiv.org/abs/${i}`, first_seen: run, published: '2026-12-03T18:00:00Z' })
  );
  const post = card('post', null, { url: 'https://zed.example/post', first_seen: run, published: '2026-12-05T01:30:00Z' });
  assert.equal(readerOrder([...papers, post])[0].card.id, 'post');
  const undated = card('undated', null, { url: 'https://zed.example/undated', first_seen: run });
  assert.equal(readerOrder([...papers, undated])[0].card.id, 'undated', 'past twelve papers the lead still goes to the story that is not one');
});

test('a card says why it has no seat: past the changed places, or its account already has one', () => {
  const changed = [0.95, 0.94, 0.93, 0.92].map((sc, i) => card(`c${i}`, ['changed', 'core', sc]));
  const proven = Array.from({ length: 10 }, (_, i) => card(`p${i}`, ['proven', 'core', 0.25]));
  const full = readerOrder([...changed, ...proven]);
  assert.equal(full.find((r) => r.card.id === 'c3').held, 'changed_limit');
  const post = (id, score) => card(id, ['proven', 'core', score], { source: 'x_someone', type: 'opinion' });
  const thin = readerOrder([post('p1', 0.9), post('p2', 0.8)]);
  assert.deepEqual(thin.map((r) => [r.seat, r.held]), [['proven', undefined], ['ranked', 'account']], 'with seats to spare');
  const weak = readerOrder([card('ok', ['proven', 'core', 0.3]), card('weak', ['proven', 'core', 0.9], { judge_score: 0.4 }), card('noise', ['noise', 'core', 0.95])]);
  assert.deepEqual(weak.map((r) => [r.card.id, r.held]), [['ok', undefined], ['noise', undefined], ['weak', 'judge']], 'with seats to spare, the judge floor still says so');
});

test('the composition numbers come from the published config, with defaults for what is missing', () => {
  assert.deepEqual(readerOrderOptions(null), { ...READER_ORDER_DEFAULTS });
  const options = readerOrderOptions({ size: 10, changed_seats: 2, new_seats: 'four', judge_floor: 0.5 });
  assert.deepEqual(options, { ...READER_ORDER_DEFAULTS, size: 10, changedSeats: 2, judgeFloor: 0.5 });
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

test('equal scores put the newer card first and a malformed label counts as unlabelled', () => {
  const cards = [
    card('older', ['proven', 'core', 0.5], { first_seen: '2026-12-05T01:00:00Z' }),
    card('newer', ['proven', 'core', 0.5], { first_seen: '2026-12-05T02:00:00Z' }),
    { id: 'bad-job', reader: { job: 'other' }, reader_score: 0.9 },
    { id: 'no-score', reader: { job: 'changed', distance: 'core' } },
  ];
  assert.deepEqual(ids(readerOrder(cards)), ['newer', 'older', 'bad-job', 'no-score']);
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

test('a labelled card under the seat floor takes no seat, and unlabelled stories fill before it', () => {
  const strong = card('strong', ['proven', 'core', 0.6]);
  const weak = card('weak', ['new', 'far', 0.055]);
  const fresh = { id: 'fresh', title: 'fresh', source: 'src', first_seen: '2026-12-05T12:00:00Z' };
  const order = readerOrder([weak, strong, fresh], { size: 2 });
  assert.deepEqual(order.map((r) => r.card.id), ['strong', 'fresh', 'weak']);
  assert.deepEqual(order.map((r) => r.seat), ['proven', 'unlabelled', 'ranked']);
  const allLabelled = readerOrder([weak, strong], { size: 2 });
  assert.deepEqual(allLabelled.map((r) => r.card.id), ['strong', 'weak'], 'with nothing else to show, the weak card still follows');
});

test('papers hold at most three seats, and a held paper follows the seated cards', () => {
  const paper = (id, score) => card(id, ['new', 'core', score], { type: 'paper', source: 'arxiv_cs_ai' });
  const launch = (id, score) => card(id, ['new', 'core', score], { source: 'hackernews_ai' });
  const cards = [paper('a', 0.9), paper('b', 0.8), paper('c', 0.7), paper('d', 0.6), launch('x', 0.3), launch('y', 0.25)];
  const order = readerOrder(cards, { size: 5 });
  const top = order.slice(0, 5).map((r) => r.card.id);
  assert.deepEqual(top.filter((id) => 'abcd'.includes(id)).sort(), ['a', 'b', 'c'], 'three papers are seated');
  assert.ok(top.includes('x') && top.includes('y'), 'the launches take the seats the fourth paper would have had');
  const fourth = order.find((r) => r.card.id === 'd');
  assert.equal(fourth.seat, 'ranked');
  assert.equal(fourth.held, 'paper_limit');
  const onlyPapers = readerOrder([paper('a', 0.9), paper('b', 0.8), paper('c', 0.7), paper('d', 0.6)], { size: 4 });
  assert.deepEqual(onlyPapers.map((r) => r.card.id).sort(), ['a', 'b', 'c', 'd'], 'with nothing else to show, the fourth paper still follows');
});

test('only new papers count toward the paper limit; a proven paper competes on score', () => {
  const paper = (id, job, score) => card(id, [job, 'core', score], { type: 'paper', source: 'arxiv_cs_ai' });
  const launch = (id, score) => card(id, ['new', 'core', score], { source: 'hackernews_ai' });
  const cards = [
    paper('n1', 'new', 0.9), paper('n2', 'new', 0.8), paper('n3', 'new', 0.7), paper('n4', 'new', 0.6),
    paper('study', 'proven', 0.41),
    launch('x', 0.26), launch('y', 0.23),
  ];
  const order = readerOrder(cards, { size: 5 });
  const top = order.slice(0, 5).map((r) => r.card.id);
  assert.ok(top.includes('study'), 'the measurement study is seated although three papers already are');
  assert.deepEqual(top.filter((id) => /^n\d$/.test(id)).sort(), ['n1', 'n2', 'n3'], 'new papers still stop at three');
  assert.equal(order.find((r) => r.card.id === 'n4').held, 'paper_limit');
  assert.equal(order.find((r) => r.card.id === 'study').held, undefined);
});
