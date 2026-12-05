// The engineer's order for the Brief (docs/product-specs/reader-order.md).
// A shadow of the served order: it reads each card's reader labels and
// reader_score and never changes what the default feed returns.

export const READER_ORDER_DEFAULTS = Object.freeze({
  size: 12,
  changedSeats: 3,
  newSeats: 3,
  judgeFloor: 0.6,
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
// reader order, as { card, servedRank, seat } with servedRank 1-based. A seat
// in the composed top is changed, new, proven or fill; after it, a labelled
// card is `ranked` and an unlabelled one keeps served order as `unlabelled`.
export function readerOrder(cards, options = {}) {
  const { size, changedSeats, newSeats, judgeFloor } = { ...READER_ORDER_DEFAULTS, ...options };
  const rows = (Array.isArray(cards) ? cards : []).map((card, i) => ({
    card,
    servedRank: i + 1,
    labels: readerLabels(card),
  }));
  const byScore = (a, b) => (b.labels.score - a.labels.score) || (a.servedRank - b.servedRank);
  const labelled = rows.filter((r) => r.labels).sort(byScore);
  const eligible = labelled.filter((r) => r.labels.job !== 'noise' && clearsJudgeFloor(r.card, judgeFloor));

  const seated = new Map();
  const take = (candidates, limit, seat) => {
    for (const r of candidates) {
      if (seated.size >= size || limit <= 0) return;
      if (seated.has(r)) continue;
      seated.set(r, seat);
      limit -= 1;
    }
  };
  take(eligible.filter((r) => r.labels.job === 'changed'), changedSeats, 'changed');
  take(eligible.filter((r) => r.labels.job === 'new' && r.labels.distance === 'core'), newSeats, 'new');
  take(eligible.filter((r) => r.labels.job === 'proven'), size, 'proven');
  take(eligible, size, 'fill');

  const top = [...seated.keys()].sort(byScore).map((r) => ({ card: r.card, servedRank: r.servedRank, seat: seated.get(r) }));
  const ranked = labelled
    .filter((r) => !seated.has(r))
    .map((r) => ({ card: r.card, servedRank: r.servedRank, seat: 'ranked' }));
  const unlabelled = rows
    .filter((r) => !r.labels)
    .map((r) => ({ card: r.card, servedRank: r.servedRank, seat: 'unlabelled' }));
  return [...top, ...ranked, ...unlabelled];
}
