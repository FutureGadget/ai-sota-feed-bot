// The order of the Brief (docs/product-specs/reader-order.md): the window's
// cards ranked for one reader, an engineer who uses AI agent tools daily or
// builds them, from each card's reader labels and reader_score.

import { isOpinionItem, isResearchItem, isVideoItem } from './editorial.js';

export const READER_ORDER_DEFAULTS = Object.freeze({
  size: 12,
  changedSeats: 3,
  newSeats: 4,
  judgeFloor: 0.6,
  accountSeats: 1,
  extraNewDecay: 0.7,
  extraNewFloor: 0.3,
  seatFloor: 0.2,
  paperSeats: 3,
});

const COMPOSITION_KEYS = {
  size: 'size',
  changed_seats: 'changedSeats',
  new_seats: 'newSeats',
  judge_floor: 'judgeFloor',
  account_seats: 'accountSeats',
  extra_new_decay: 'extraNewDecay',
  extra_new_floor: 'extraNewFloor',
  seat_floor: 'seatFloor',
  paper_seats: 'paperSeats',
};

// The composition numbers the feed build publishes in
// data/processed/editorial.json (`reader_rank.composition`, from
// config/reader_rank.yaml). A missing or non-numeric key keeps its default.
export function readerOrderOptions(composition) {
  const options = { ...READER_ORDER_DEFAULTS };
  if (!composition || typeof composition !== 'object') return options;
  for (const [key, name] of Object.entries(COMPOSITION_KEYS)) {
    const value = composition[key];
    if (typeof value === 'number' && Number.isFinite(value) && value >= 0) options[name] = value;
  }
  return options;
}

const JOBS = new Set(['changed', 'proven', 'new', 'noise']);
const SEATED = new Set(['changed', 'new', 'proven', 'fill']);

export function holdsReaderSeat(seat) {
  return SEATED.has(seat);
}

function readerLabels(card) {
  const reader = card?.reader;
  const score = card?.reader_score;
  if (!reader || typeof reader !== 'object' || !JOBS.has(reader.job)) return null;
  if (typeof score !== 'number' || !Number.isFinite(score)) return null;
  return { job: reader.job, distance: reader.distance, score };
}

// An unjudged card has no judge_score and passes the floor.
function clearsJudgeFloor(card, floor) {
  const judge = card?.judge_score;
  if (judge == null || judge === '') return true;
  const n = Number(judge);
  return !Number.isFinite(n) || n >= floor;
}

function timeMs(value) {
  const ms = Date.parse(value || '');
  return Number.isFinite(ms) ? ms : -Infinity;
}

// The home page sets position 1 as a hero, and a paper or a video does not
// carry one. The best-placed card that is neither moves to the front; the
// others keep their order. It comes from the lead's own group (seated, ranked
// or unlabelled), or, when every seated card is a paper or a video, from the
// unlabelled cards that share the twelve with them. A ranked card never takes
// the lead from a seated one: a rule or its noise label kept it out. With no
// such card the lead stays.
function settleLead(rows, size) {
  const badLead = (row) => isResearchItem(row.card) || isVideoItem(row.card);
  if (!rows.length || !badLead(rows[0])) return rows;
  const group = (row) => (holdsReaderSeat(row.seat) ? 'seated' : row.seat);
  const lead = group(rows[0]);
  const idx = rows.findIndex(
    (row, i) => !badLead(row) && (group(row) === lead || (lead === 'seated' && i < size && row.seat === 'unlabelled'))
  );
  if (idx <= 0) return rows;
  return [rows[idx], ...rows.slice(0, idx), ...rows.slice(idx + 1)];
}

// Returns every card once, in the Brief's order, as { card, seat, held }.
// The first `size` are composed: seat is changed, new, proven or fill. After
// them a labelled card is `ranked`, by score. A card without labels is
// `unlabelled` and follows the labelled ones, newest first; when no card is
// labelled that is the whole order. While fewer than `size` cards hold a
// seat, the newest unlabelled cards take the free places ahead of the ranked
// ones: a ranked card is then one the judge floor or its noise label kept
// out, and a story nobody has labelled yet is the better guess for the
// reader's twelve. Newest means first seen by the feed, and
// among the cards of one run the one published last, so a run's batch of
// arXiv papers does not line up ahead of that run's other stories. `held`
// says why a card that outscored the last seated card has no seat: "account"
// (an earlier post from the same X account took it), "changed_limit" (past
// the seats for changed stories), "new_limit" (past the seats for new
// stories, and not clearly better than the story it would replace) or
// "judge" (under the judge floor).
//
// There is no cap per feed source: a Hacker News card is another site's
// article, and capping the route hid the proven stories. An X account is one
// voice, so it holds at most `accountSeats` seats.
export function readerOrder(cards, options = {}) {
  const { size, changedSeats, newSeats, judgeFloor, accountSeats, extraNewDecay, extraNewFloor, seatFloor, paperSeats } = {
    ...READER_ORDER_DEFAULTS,
    ...options,
  };
  const rows = (Array.isArray(cards) ? cards : []).map((card, index) => ({
    card,
    index,
    seenMs: timeMs(card?.first_seen || card?.admitted_at),
    publishedMs: timeMs(card?.published),
    labels: readerLabels(card),
  }));
  // -Infinity minus itself is NaN, which || skips like a tie.
  const newestFirst = (a, b) => (b.seenMs - a.seenMs) || (b.publishedMs - a.publishedMs) || (a.index - b.index);
  const byScore = (a, b) => (b.labels.score - a.labels.score) || newestFirst(a, b);
  const labelled = rows.filter((r) => r.labels).sort(byScore);
  // A labelled card under the seat floor never takes a seat, so while labels
  // are thin a weak labelled story does not sit ahead of unlabelled ones.
  const eligible = labelled.filter(
    (r) => r.labels.job !== 'noise' && r.labels.score >= seatFloor && clearsJudgeFloor(r.card, judgeFloor)
  );

  const seated = new Map();
  const perAccount = new Map();
  const held = new Set();
  const heldPapers = new Set();
  let papers = 0;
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
      // The owner's earlier rule for the top of the Brief, kept for the case it
      // was made for: papers that propose something new do not crowd it. A paper
      // that measures what exists (proven) or reports a change competes on score.
      const newPaper = isResearchItem(r.card) && r.labels.job === 'new';
      if (newPaper && papers >= paperSeats) {
        heldPapers.add(r);
        continue;
      }
      seated.set(r, seat);
      if (who) perAccount.set(who, (perAccount.get(who) || 0) + 1);
      if (newPaper) papers += 1;
      limit -= 1;
    }
  };
  take(eligible.filter((r) => r.labels.job === 'changed'), changedSeats, 'changed');
  take(eligible.filter((r) => r.labels.job === 'new' && r.labels.distance === 'core'), newSeats, 'new');
  // The new seats are a soft limit. A core new story past them still competes
  // with the proven ones, at a score that shrinks with each extra one, so it
  // gets in only when it is clearly better than the story it would replace.
  const extraNew = eligible
    .filter((r) => r.labels.job === 'new' && r.labels.distance === 'core' && !seated.has(r))
    .map((r, i) => ({ r, value: r.labels.score * ((1 - extraNewFloor) * extraNewDecay ** (i + 1) + extraNewFloor) }));
  const rest = [
    ...eligible.filter((r) => r.labels.job === 'proven').map((r) => ({ r, value: r.labels.score })),
    ...extraNew,
  ].sort((a, b) => (b.value - a.value) || newestFirst(a.r, b.r));
  for (const { r } of rest) take([r], 1, r.labels.job);
  take(eligible, size, 'fill');

  const top = [...seated.keys()].sort(byScore).map((r) => ({ card: r.card, seat: seated.get(r) }));
  // With a seat still free every card would have had one, so only the judge
  // floor or the account rule can have kept a story out.
  const full = seated.size >= size;
  const lastSeated = full ? Math.min(...[...seated.keys()].map((r) => r.labels.score)) : -Infinity;
  const whyHeld = (r) => {
    if (r.labels.score <= lastSeated || r.labels.job === 'noise') return null;
    if (!clearsJudgeFloor(r.card, judgeFloor)) return 'judge';
    if (held.has(r)) return 'account';
    if (heldPapers.has(r)) return 'paper_limit';
    if (!full) return null;
    if (r.labels.job === 'changed') return 'changed_limit';
    if (r.labels.job === 'new' && r.labels.distance === 'core') return 'new_limit';
    return null;
  };
  const ranked = labelled
    .filter((r) => !seated.has(r))
    .map((r) => {
      const why = whyHeld(r);
      return { card: r.card, seat: 'ranked', ...(why ? { held: why } : {}) };
    });
  const unlabelled = rows
    .filter((r) => !r.labels)
    .sort(newestFirst)
    .map((r) => ({ card: r.card, seat: 'unlabelled' }));
  const free = Math.max(0, size - top.length);
  return settleLead([...top, ...unlabelled.slice(0, free), ...ranked, ...unlabelled.slice(free)], size);
}
