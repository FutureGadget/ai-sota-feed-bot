// The engineer's order for the Brief (docs/product-specs/reader-order.md).
// A shadow of the served order: it reads each card's reader labels and
// reader_score and never changes what the default feed returns.

import { isOpinionItem } from './editorial.js';

export const READER_ORDER_DEFAULTS = Object.freeze({
  size: 12,
  changedSeats: 3,
  newSeats: 4,
  judgeFloor: 0.6,
  accountSeats: 1,
  extraNewDecay: 0.7,
  extraNewFloor: 0.3,
});

const JOBS = new Set(['changed', 'proven', 'new', 'noise']);

function readerLabels(card) {
  const reader = card?.reader;
  const score = card?.reader_score;
  if (!reader || typeof reader !== 'object' || !JOBS.has(reader.job)) return null;
  if (typeof score !== 'number' || !Number.isFinite(score)) return null;
  return { job: reader.job, distance: reader.distance, score };
}

// An unjudged card has no judge_score and passes the floor, as it does in the
// served Brief.
function clearsJudgeFloor(card, floor) {
  const judge = card?.judge_score;
  if (judge == null || judge === '') return true;
  const n = Number(judge);
  return !Number.isFinite(n) || n >= floor;
}

// cards: the window's cards in served order. Returns every card once, in the
// reader order, as { card, servedRank, seat, held } with servedRank 1-based. A
// seat in the composed top is changed, new, proven or fill; after it, a
// labelled card is `ranked` and an unlabelled one keeps served order as
// `unlabelled`. `held` says why a card that outscored the last seated card has
// no seat: "account" (an earlier post from the same X account took it),
// "new_limit" (past the seats for new stories, and not clearly better than
// the story it would replace) or "judge" (under the judge floor).
//
// There is no cap per feed source: a Hacker News card is another site's
// article, and capping the route hid the proven stories. An X account is one
// voice, so it holds at most `accountSeats` seats.
export function readerOrder(cards, options = {}) {
  const { size, changedSeats, newSeats, judgeFloor, accountSeats, extraNewDecay, extraNewFloor } = {
    ...READER_ORDER_DEFAULTS,
    ...options,
  };
  const rows = (Array.isArray(cards) ? cards : []).map((card, i) => ({
    card,
    servedRank: i + 1,
    labels: readerLabels(card),
  }));
  const byScore = (a, b) => (b.labels.score - a.labels.score) || (a.servedRank - b.servedRank);
  const labelled = rows.filter((r) => r.labels).sort(byScore);
  const eligible = labelled.filter((r) => r.labels.job !== 'noise' && clearsJudgeFloor(r.card, judgeFloor));

  const seated = new Map();
  const perAccount = new Map();
  const held = new Set();
  const account = (r) => (isOpinionItem(r.card) ? String(r.card.source || '') : '');
  const take = (candidates, limit, seat) => {
    for (const r of candidates) {
      if (seated.size >= size || limit <= 0) return;
      if (seated.has(r)) continue;
      const who = account(r);
      if (who && (perAccount.get(who) || 0) >= accountSeats) {
        held.add(r);
        continue;
      }
      seated.set(r, seat);
      if (who) perAccount.set(who, (perAccount.get(who) || 0) + 1);
      limit -= 1;
    }
  };
  take(eligible.filter((r) => r.labels.job === 'changed'), changedSeats, 'changed');
  take(eligible.filter((r) => r.labels.job === 'new' && r.labels.distance === 'core'), newSeats, 'new');
  // The new seats are a soft limit. A core new story past them still competes
  // with the proven ones, at a score that shrinks with each extra one (the
  // shape lib/editorial.js uses for repeated sources), so it gets in only when
  // it is clearly better than the story it would replace.
  const extraNew = eligible
    .filter((r) => r.labels.job === 'new' && r.labels.distance === 'core' && !seated.has(r))
    .map((r, i) => ({ r, value: r.labels.score * ((1 - extraNewFloor) * extraNewDecay ** (i + 1) + extraNewFloor) }));
  const rest = [
    ...eligible.filter((r) => r.labels.job === 'proven').map((r) => ({ r, value: r.labels.score })),
    ...extraNew,
  ].sort((a, b) => (b.value - a.value) || (a.r.servedRank - b.r.servedRank));
  for (const { r } of rest) take([r], 1, r.labels.job);
  take(eligible, size, 'fill');

  const top = [...seated.keys()].sort(byScore).map((r) => ({ card: r.card, servedRank: r.servedRank, seat: seated.get(r) }));
  const lastSeated = seated.size >= size ? Math.min(...[...seated.keys()].map((r) => r.labels.score)) : Infinity;
  const whyHeld = (r) => {
    if (r.labels.score <= lastSeated || r.labels.job === 'noise') return null;
    if (!clearsJudgeFloor(r.card, judgeFloor)) return 'judge';
    if (held.has(r)) return 'account';
    if (r.labels.job === 'new' && r.labels.distance === 'core') return 'new_limit';
    return null;
  };
  const ranked = labelled
    .filter((r) => !seated.has(r))
    .map((r) => {
      const why = whyHeld(r);
      return { card: r.card, servedRank: r.servedRank, seat: 'ranked', ...(why ? { held: why } : {}) };
    });
  const unlabelled = rows
    .filter((r) => !r.labels)
    .map((r) => ({ card: r.card, servedRank: r.servedRank, seat: 'unlabelled' }));
  return [...top, ...ranked, ...unlabelled];
}
