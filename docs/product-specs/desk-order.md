# Desk order: how each editor desk's bundle is filtered and ordered

The five editor desks (daily recap, weekly recap, Playbook, Foundations,
Agent Know-How wiki) each read an input bundle, and the desk's agent publishes
from it. Every bundle builder makes one call, `desk_order.rank_bundle`
(`pipeline/desk_order.py`), which runs five steps in order: stamp, gate,
Hacker News floor, order, `must_consider`. The numbers live in
`config/decks.yaml` `desk_order`. The agent still chooses what to publish: the
order is a reading order, not a verdict.

The owner settled the rules on 2026-12-08 by a fixed decision rule over a
replay of 50 committed bundles and a live Jev trial
(`data/quality/desk_benchmark/decisions-2026-12-08.md`; decision log,
2026-12-08). Round 2 of the same day kept every rule but one: Foundations
gets no `must_consider` list
(`data/quality/desk_benchmark/decisions-2026-12-08-round2.md`; decision log,
2026-12-08, round 2). They replace the reader order of the recap bundles
(`deck_reader.py`) and the importance packet of the knowledge desks
(`deck_importance.py`), both deleted.

## The five desks at a glance

| desk | gate | HN floor | order | must_consider |
|---|---|---|---|---|
| daily | none | 10 points at 12 h, exempt `judge_score` >= 0.80 | `judge_score` + `reader_score` | first 6, credible only |
| weekly | exclude `release_note` | off | `judge_score` + `reader_score` | first 10, credible only |
| Playbook | verdict `drop` (releases exempt); exclude `business_policy`, `off_topic` | off | `judge_score` + desk fit + newest, not credible x0.75 | first 8 |
| Foundations | exclude `frontier_product`, `business_policy`; `judge_score` floor 0.65 | 10 points at 12 h, exempt known publisher or `judge_score` >= 0.85 | `judge_score` + desk fit + newest, not credible x0.75 | none (`k: 0`) |
| wiki | filed stories; exclude `release_note`, `business_policy`, `off_topic` | 10 points at 12 h, exempt `judge_score` >= 0.50 | `judge_score` + newest, not credible x0.9 | first 8, credible only |

Every list also skips a row with `judge_score` under 0.6
(`desk_order.judge_floor`; an unjudged row can be listed) and lists one entry
per event.

## 1. Stamp

Every row gets these fields from the committed stores, never from the
network. The hourly feed run fills the stores (`pipeline/traction.py`,
`pipeline/hn_signal.py`, `pipeline/desk_fit.py`).

- `hn_points`, `hn_comments`: from `data/processed/hn_signal.json`.
- `traction`: `traction.card_traction` over the traction and HN stores, as on
  a Brief card.
- The judged pool row (`data/quality/pool/<date>.json`), joined by
  `judged_pool.normalize_url` over the window's pool days (3 days before the
  window to 2 days after it). The row gives `reader` labels, `desk_fit`, and,
  where the row lacks them, `judge_score` and `story_key`.
- `reader` and `reader_score`: `reader_rank.card_fields`, the Brief ledger's
  function, with the stale factor and the vouch factor (0.5 for a story from
  an open route until something outside vouches for it). Only labelled rows
  get them.
- `credible` (bool): the site's vouch rule. True when the source role needs
  no vouch (anything outside `score.vouch.roles`: `community`, `research`,
  `aggregator`), the URL is on a `score.vouch.publishers` site, or a
  `traction` number reached its `score.vouch.signals` threshold (10 HN points,
  100 GitHub stars, 10 Hugging Face upvotes, venue acceptance).
- `event_group`: same model and version in the title
  (`deck_bundle.annotate_event_groups`).
- Desk fit: the pool row's `desk_fit.<desk>` for Playbook and Foundations, a
  probability from 0 to 1. Order input only: it is never written into the
  bundle.

## 2. Gate

The first rule that matches removes the row:

1. Its `judge_category` is in `exclude_categories`.
2. `exclude_filed` is on and the desk has already used the row (wiki: a topic
   page or entry cites it).
3. Its verdict is in `drop_verdicts`, unless `release_exempt` is on and the
   row is a release (`type` `release`, `source_role` `release`, or
   `judge_category` `release_note`).
4. `min_judge_score` is set and the row's `judge_score` is under it, with the
   same release exemption. A row with no `judge_score` always stays.

Only Playbook removes `drop` verdicts. The daily, weekly, Foundations and wiki
bundles keep them, and no builder has an `--include-dropped` flag. The daily
and weekly pool additions (`deck_bundle`, judged keeps no feed edition held)
still take `verdicts: [keep]`.

## 3. Hacker News floor

`deck_bundle.apply_hn_floor`: a `community` row whose points are under
`min_points` leaves once it is `min_age_hours` old. The points are the row's
stamped `traction.hn_points`, joined by normalized URL like the replay, not the
raw-URL `hn_points` field. A row with no stored read stays. Two exemptions are checked first: `exempt_publisher` keeps a URL on
a known publisher's site, and `exempt_judge` keeps a row whose `judge_score`
is at or above the bar. `min_points: 0` turns the floor off. Every desk names
its floor; there is no default.

## 4. Order

Within one bundle, after the gate and the floor:

1. Each part's raw value: `judge_score`; `reader_score` (labelled rows only);
   desk fit; `newest`, the epoch seconds of `published`, else `first_seen`.
2. The percentile of each part among the rows that have it (`n` rows):
   `(lo + (hi - lo - 1) / 2) / (n - 1)`, where `lo` counts the rows strictly
   lower and `hi` the rows lower or equal (mid rank for ties). With `n < 2` a
   row that has the part gets 1.0.
3. Score: the mean of the percentiles of the parts the row has, equal
   weights. A missing part is skipped, never counted as 0: a Playbook row
   without desk fit scores the mean of its judge and newest percentiles, and a
   daily row without labels scores its judge percentile.
4. When the desk sets `credibility`, a row that is not credible has its score
   multiplied by it.
5. Sort by score, highest first. Ties go newest first, then by URL. A row with
   none of the parts goes after every scored row, newest first.

## 5. must_consider

Walk the ordered rows and stop at `k` entries. Skip a row when it has no
score; its `judge_score` is under 0.6; `require_credible` is on and it is not
credible; `exclude_filed` is on and a Foundations concept already cites it
(`cited_in`); or it shares an event with an earlier entry (same
`event_group`, `story_key` or URL, and for an X post the same account).

A desk with `k: 0` gets no list: its bundle carries `"must_consider": []`
(Foundations, round 2). Its shipped list of 8 was no more precise than the
desk's base cite rate on the replay with build-time traction (1 of 80 listed
rows cited), and no variant cleared that bar. Foundations keeps
`require_credible` and `exclude_filed`, so turning the list back on is
`k: 8`.

An entry is `{url, title, source, judge_category, credible}`. On daily and
weekly a labelled entry adds `reasons`, the reader labels in words: the job,
the distance, and "with measured results" or "actionable this week" when that
probability is at least `desk_order.reason_at` (0.5).

## What the agent sees per row

| field | daily | weekly | Playbook | Foundations | wiki |
|---|---|---|---|---|---|
| `judge_verdict`, `judge_category`, `judge_score`, `judge_category_confidence` | yes | yes | yes | yes | yes |
| `reader`, `reader_score` (labelled rows) | yes | yes | no | no | no |
| `traction`, `hn_points`, `hn_comments` (when known) | yes | yes | yes | yes | yes |
| `credible` | yes | yes | yes | yes | yes |
| desk fit | no | no | no (order input only) | no (order input only) | no |
| `cited_in` | | | | yes | |
| `areas` | | | | | yes |

The wiki bundle holds `stories[]`, one row per story whose text matches at
least one obstacle area, with `areas` listing every area whose cues match. A
story a topic already cites is gated out. The bundle has no `stories_by_area`
and no `filed_in`, except on the fail-open path below.

Each bundle carries a `desk_order` block (`desk`, `pool_days`, `rows_in`,
`rows_out`, `rubric`, `event_groups`, `labelled`, `desk_fit`, `credible`,
`order`, `errors`, `build_seconds`) and `deck_filters` with `hn_annotated`,
`gate.removed_by` (counts by `category:<c>`, `filed`, `verdict:<v>`, `floor`)
and `hn_floor` (`min_points`, `min_age_hours`, `exempt_publisher`,
`exempt_judge`, `dropped`, `exempted`).

## Desk fit

`pipeline/desk_fit.py` runs in every hourly feed build, after the reader pass.
For every item the gate scored, from the same evidence, it sends one request
with two yes or no questions (`config/desk_fit.yaml`, `desk-fit-v1`): does the
item describe one concrete technique a builder could apply, with its result
(Playbook), and does it give evidence about how a mechanism in LLM or agent
systems works and why (Foundations). The answer is the judge's probability of
yes per desk, kept on the item and its judged pool row as
`desk_fit: {playbook, foundations, version}`. The order reads a row's answer
only when its `version` equals the one in `config/desk_fit.yaml`, so a window
that spans a question change never mixes two scales; with that file unreadable
the part is skipped and the order runs on its other parts. Answers are stored in
`data/processed/desk_fit.json` (14 days, 6,000 entries), so an item is asked
once. A one-off backfill (`scripts/desk_fit_backfill.py`) can stamp the same
request's answers onto past pool days the hourly run no longer writes; it
keeps its answers in its own store and never writes the hourly one
(`docs/how-to/jev-quality-benchmark.md`, "Desk-fit backfill"). The pass fails open: switched off (`config/judge.yaml`
`desk_fit.enabled`), no key, a failed request or an unusable answer leaves
the item without `desk_fit`, and the order skips that part. The build logs
`desk_fit labelled= cached= failed= skipped= judged= store_entries= seconds= reason=`.

A bundle built before the pass has covered its window's 14 days orders most
Playbook and Foundations rows by judge score and recency alone.

## Fail-open

On any error but a missing module, `rank_bundle` returns the rows newest
first without the stamped fields, `must_consider` `[]`, and the error in
`desk_order.errors`. A missing or incomplete `desk_order` entry in
`config/decks.yaml` is such an error.

## Changing it

Replay before changing a number. `scripts/desk_replay.py run --variant
production` replays the shipped `desk_order` over the cached bundle and output
pairs, and a variant file replays a change against it. Compare the AUC of the
cited stories, recall at 30, the citations the gate and floor lose, and the
credible share of the top 30 and of `must_consider`
(`docs/how-to/deck-selector-benchmark.md`, "Desk replay"). After a builder
change, rebuild one bundle per desk and run `scripts/desk_replay.py check` on
it. The decision rules of round 1 and round 2 are in
`docs/exec-plans/active/2026-12-08-editor-desk-jev.md`, and their results in
`data/quality/desk_benchmark/decisions-2026-12-08.md` and
`data/quality/desk_benchmark/decisions-2026-12-08-round2.md`; a change that
does not follow them needs its own decision log entry.

`tests/test_desk_order.py` pins the config to the settled values, so a
change to `desk_order` needs a deliberate test edit.

## Tests

- `tests/test_desk_order.py`: the config, the gate per desk, the HN floor and
  its exemptions, percentiles, the score (a missing part skipped, the
  credibility factor, ties), credible (with the network call patched to fail),
  `must_consider`, fail-open, the deletion of the old modules and the desk
  skill text.
- `tests/test_desk_order_wiring.py` and `tests/test_recap_reader_wiring.py`:
  each builder calls `rank_bundle` with its desk, every row has `credible`, no
  row has desk fit or `importance`, and the wiki rows are flat.
- `tests/test_desk_fit.py`: the desk-fit request, store, fail-open, and that
  the gate's and the reader pass's outputs are unchanged with it on or off.
- `tests/test_desk_replay.py`: the `production` variant equals
  `desk_order` on a fixture bundle of every desk (the parity test), and a
  Foundations replay and `check` with `k: 0` give an empty list.
- `tests/test_desk_fit_backfill.py`: the backfill's day range and a clock
  crossing midnight, its own store, the production request, the evidence it
  sends, that stamping changes only `desk_fit`, the budget stop and a resume
  with no call.
