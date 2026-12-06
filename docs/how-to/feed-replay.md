# Replay the served Brief and read the scorecards

`scripts/feed_replay.py` has two jobs. With no subcommand it reports how the
served Brief behaved (the first half of this page). With `rank`, `compare`
and `packet` it measures a ranking variant before it ships
([Rank scorecard](#rank-scorecard)).

With no subcommand it answers three questions about the 24-hour Brief:

1. **Admission coverage:** how many of the day's judge keeps reached the served
   Brief, and why the rest did not.
2. **Stability:** across production run times, how much did the visible Brief
   change, and did any story leave before its 24-hour window expired?
3. **Mix:** what roles, sources and publish-to-admission lag does the pool hold?

It reads the committed `data/brief/*.json` ledgers, `data/quality/pool/*.json`
and `data/processed/runs_index.json`. It never calls the network and never
changes feed data. It needs Node: the order of the Brief at each run comes
from the real handler (`api/feed.js`, through `scripts/brief_order.mjs`), so
the top 10 it compares is the top 10 a reader saw. A run whose 24-hour window
starts before the first retained ledger is not rated.

## Run

```bash
python3 scripts/feed_replay.py
python3 scripts/feed_replay.py --days 7
python3 scripts/feed_replay.py --end 2026-10-31
python3 scripts/feed_replay.py --no-write
```

The report is written under
`data/quality/feed_benchmark/runs/<stamp>/report.{json,md}` (gitignored) unless
`--no-write` is set. The stdout log line is the daily/CI-friendly summary:

```text
feed_replay days=3 ledgers=3 runs=70 admitted=225 stories=225 repeat_stories=0
keeps=676 keeps_admitted=187
keeps_rate=0.2766 top10_jaccard_mean=0.8956 top10_jaccard_min=0.5385
rank_displacement_mean=0.3 unexpected_removals=0 expired_removals=126
```

`feed_day` lines follow with per-day admission, gate/quota rejections, quota
rejections by reader job, source-guard exemptions, prior story skips, and
median publish-to-admission lag.

## How to read it

- **`keeps_admission_rate`** is the share of the day's unique judge keeps that
  were served at the end of that day (the 24h window at 23:59 UTC). It is not
  meant to be 100%: the source/role quotas are flood guards. A low rate with
  high `source_quota` means the quotas bind; tune `config/brief.yaml`.
- **`quota_jobs`** (`rejected_quota_jobs` in the ledger diagnostics) splits
  each quota's rejections by the row's reader job, for example
  `{"source_quota:new": 7, "role_quota:unlabelled": 2}`. Neither the source
  guard nor the role caps hold a `changed` or `proven` story, so a
  `global_quota:changed` or `global_quota:proven` count is the signal that
  the one remaining cap binds on the stories the reader order wants most.
- **`source_quota_exempted`** and **`role_quota_exempted`** count `changed`
  or `proven` stories admitted that the per-source guard or a role cap would
  have held when it counted every card. Each sums every run of the day.
- **`unexpected_removals`** must be 0. A non-zero value means a story left the
  visible 24h window before its admission aged out. That is the bug Phase 1/2
  fixed; investigate the ledger writer or API merge if it moves.
- **`repeat_stories`** must be 0. It counts stories that hold a card in more
  than one retained ledger, which is a re-admission. `stories` is the number
  of distinct stories admitted across the retained ledgers.
- **`stale_story`** (per day) counts gate-passing stories the pool first saw
  more than `admission.max_hours_since_first_sighting` ago. It is large by
  design: the pool carries a row for up to ten days. `duplicate_url` counts
  articles that came back under a new story key.
- **`expired_removals`** is expected: items leave when their admission crosses
  24 hours.
- **`top10_jaccard_mean`** is how much the top of the Brief stays the same
  between refreshes. New stories entering the top is the freshness tradeoff,
  not churn; `min` is over pairs with at least 5 visible stories so cold starts
  do not dominate.
- **`rank_displacement_mean`** is the average absolute rank movement among
  stories present in both top-10 lists. Lower is calmer.
- **`published_lag_median_hours`** is the slow-source catch-up signal: how old
  the article was when the feed admitted it. A high median is expected for
  arXiv and slow RSS; a sudden drop is not a problem, but a sudden rise means
  the collector is falling behind.

## Tuning

The gates and quotas live in `config/brief.yaml`. The scorecard's `gate` and
`quota` counters show which one is binding. After changing quotas, rerun the
replay and compare `keeps_admission_rate`, `admitted`, and `top10_jaccard`.
Do not tune for a higher admission rate alone: every admitted card is served,
and the home page shows the first 12 of the order and folds the rest.

## Ops line

The daily `feed-ops-summary.yml` workflow runs `pipeline/ops_daily_summary.py`,
which now includes a `brief_ledger` block and a `brief_items`/`brief_gate`/
`brief_quota` tail on its `ops_summary` line. That is the quickest
daily check; use the replay when a number looks off.

## Rank scorecard

The rank scorecard answers one question for a Brief ranking variant: do the
top 5 and the top 12 hold more of the stories that mattered, without making
the order unstable? The plan that uses it is
`docs/exec-plans/active/2026-12-05-feed-value-score.md`.

### Run

```bash
# Baseline: production config/brief.yaml
python3 scripts/feed_replay.py rank

# A variant: key.path=value pairs, a YAML file laid over config/brief.yaml, or both
python3 scripts/feed_replay.py rank --name source-guard-8 --set quotas.per_source_per_6h=8
python3 scripts/feed_replay.py rank --name my-variant --config /path/to/override.yaml

# The four ship gates, variant against baseline
python3 scripts/feed_replay.py compare baseline source-guard-8

# A grading packet for the owner
python3 scripts/feed_replay.py packet
```

Each `rank` run writes `data/quality/feed_benchmark/runs/rank-<name>/`
(gitignored): `report.md`, `report.json` and the replayed `ledger/`. The
report holds no timestamp, so the same inputs give the same files.

### What a run does

1. **It replays the ledger.** For each pool day in `data/quality/pool/` it
   runs the production admission step (`brief_ledger.admit_run`) once per
   production run of that day, under the variant config. Each run sees the
   rows the pool had first seen by then, so quotas fill in arrival order as
   they do live. The first three days are warm-up (no earlier ledgers for the
   once-per-story guard) and are not scored.
2. **It orders the Brief with the real handler.** `scripts/brief_order.mjs`
   calls `api/feed.js` over the replayed ledgers with the home page's default
   request, so the order is the served reader order. Every card is in it;
   each carries its `reader_seat` (`changed`, `new`, `proven` or `fill` for
   the composed first 12, `ranked` for a labelled card after them,
   `unlabelled`) and its `reader_score`.
3. **It scores each day** on the Brief as served when that day's recap bundle
   was built (about 22:15 UTC). The Brief then shows the same 24 hours of
   arrivals the recap was written from.

### Labels

- **Silver:** the stories the day's recap carried (`data/daily/<date>.json`).
  Recaps from 2026-12-03 on were written from importance-ordered bundles, so
  every number is also reported for the days before that (`before_split`) and
  from it (`from_split`). `--split` moves the date.
- **Gold:** owner grades in `data/quality/deck_benchmark/labels/daily-<date>.json`
  (2 must-read, 1 useful, 0 should not be there). A day has gold numbers once
  its file holds grades. Ungraded entries are ignored.

A label joins a Brief card by URL, then the card's `also_covered` URLs, then
the pool row's story key, then one shared `model|version` in the titles, then
the normalized title. `join_rate` is the share of labeled stories that found a
card or a pool row; the rest are lost to the join. `card_rate` is the share
that found a card.

### How to read it

```text
feed_rank name=baseline days=10 split=2026-12-03 silver_labeled=131
silver_recall_at_5=0.1145 silver_recall_at_12=0.2672 silver_ndcg_mean=0.5235
before_split_days=8 before_split_recall_at_5=0.1429 before_split_recall_at_12=0.3077
from_split_days=2 from_split_recall_at_12=0.175 gold_days=0 gold_labeled=0
gold_recall_at_12=None join_rate=1.0 card_rate=0.7634
top10_jaccard_mean=0.8709 top10_jaccard_min=0.4286 unexpected_removals=0
```

- **`recall_at_5`, `recall_at_12`:** labeled stories in the first 5 and 12
  cards of the served order, over all labeled stories of the day, served or
  not. Pooled numbers sum hits and labeled stories first.
- **`ndcg`:** graded gain over the whole served order. A labeled story the
  Brief did not serve lowers it.
- **`reachable`, `ceiling_at_12`, `chance_at_12`:** how many labeled stories
  are in the served order, the recall if all of them were on top, and the
  recall of a random order of that list. A ranking change moves recall between
  chance and ceiling. It cannot reach the rest.
- **`placement`:** where each labeled story is. `top_5`, `top_12`,
  `below_top_12` (served, lower),
  `outside_window` (has a card, admitted outside these 24 hours),
  `not_admitted` (passed the gate, no card: a quota or a once-per-story rule),
  `below_gate`, `not_in_brief_lens` (a release or a quarantined title),
  `not_in_pool` (unjoined).
- **`top_published_before_day`:** top-12 seats holding a story published
  before the recap's day. See the limits below.
- **`top_seats`:** the `reader_seat` of each top-12 card, counted.
- **Admission** (`feed_rank_admission` lines, the report's `admission`
  block): per replayed day, the cards admitted, `source_quota_exempted`,
  `role_quota_exempted` and `rejected_quota_jobs`, read as in the first half of this page.
- **Stability** is the same top-10 Jaccard and unexpected-removal count as the
  first half of this page, over every run of the scored days.
- **Replay against what was served** (baseline only) compares the replay with
  the committed ledgers on the days both hold.

`compare` prints the plan's four gates and one noise line. This output is
from 2026-12-05, a weights variant of the old utility:

```text
feed_rank_compare baseline=baseline variant=coverage-off labels=silver period=before_split split=2026-12-03 days=8 ship=fail
feed_rank_gate n=1 gate=pooled_top12_recall_higher pass=no baseline=0.3077 variant=0.2967
feed_rank_gate n=2 gate=equal_or_higher_on_two_thirds_of_days pass=yes baseline=8 variant=7
feed_rank_gate n=3 gate=unexpected_removals_zero pass=yes baseline=0 variant=0
feed_rank_gate n=4 gate=top10_jaccard_mean_at_least_0.8 pass=yes baseline=0.8 variant=0.8707
feed_rank_noise draws=2000 random_order_recall_at_12=0.2969 p05=0.2527 p95=0.3407 random_order_passes_gates_1_and_2=0.271
```

It defaults to silver labels on the days before the split. Use
`--labels gold` once grades exist, and `--period all` or `from_split` to
change the days. `feed_rank_noise` shuffles the baseline's served order 2,000
times (seeded). The band is what a ranking with no signal scores. The last
number is how often such a ranking passes gates 1 and 2.

### What changed on 2026-12-05

The Brief moved to the reader order. Admission now scores a story by its
`reader_score` (`utility_basis: reader`), an unlabelled story at 0 and a
release by its tier, and the served order has no display caps. So:

- A seat is a place in the order. The `beyond_cap` card field, the
  `beyond_cap` placement and the `visible` count are gone; `reachable`,
  `chance_at_12` and the noise band are over the whole served order.
- A report's `order` entries are `{"key", "seat"}`. `packet --against`
  still reads an older report: it uses only the keys.
- The limits below were measured under the weighted utility and the capped
  order. Rerun them before reading a number from them as current.

### What changed on 2026-12-06

`reader_score` gained a vouch factor: a story from an open route (source role
`community`, `research` or `aggregator`) counts at half until its `traction`
reaches a threshold, and the hourly run stamps `traction` and rescores the
card. The replay has no traction history. `brief_replay` admits from the pool
files, which carry no `traction`, so every open-route card is scored as
unvouched, and nothing lifts it later. A replay's open-route cards therefore
sit lower than the served ones did. Compare variants with each other on the
same replay, not a replay with the served Brief, and do not read an
open-route story's absence from a replayed top 12 as a ranking result. The
seat floor also rose to 0.25, and the paper limit is gone.

### Limits measured on 2026-12-05

Read these before trusting a pass.

- **Silver labels cannot clear a variant on their own.** The baseline's
  pooled top-12 recall before the split is 0.308 (28 of 91 labeled stories
  over 8 days). A random order of the same visible lists scores 0.297 (5th to
  95th percentile 0.253 to 0.341) and passes gates 1 and 2 in 27% of draws.
  A day has 8 to 17 labeled stories, so one story moves a day's recall by 6 to
  12 points. A pooled gain inside the band is noise.
- **Silver labels reward recent publication.** A recap carries what was
  published on its day. Over the 10 scored days a third of the Brief's top-12
  seats (38 of 114) hold a story published earlier, and 1 of the 35 labeled
  top-12 stories was one. A probe that only raises the freshness weight
  (`weights.freshness=1.0`) passes all four gates. A variant that shifts the
  Brief toward newer stories gains silver recall without ranking by
  importance. Owner grades do not have this bias.
- **Half the labeled stories are out of a ranking change's reach.** Of the 91,
  46 are in the visible list, 15 are folded over a cap, 21 passed the gate and
  got no card (19 from Hacker News, where the community quota fills first),
  8 have a card outside the window and 1 was below the gate. The join lost
  none: all 131 labeled stories found a card or a pool row.
- **The replay is close to production, not equal.** On the four committed
  ledger days it admits the same non-release stories with Jaccard 0.82 to
  0.97. Of 236 shared cards, 126 have the identical utility, 191 are within
  0.05 and 1 differs by 0.1 or more. The difference is the pool file: it holds
  each row as it stood at the end of its day, so a replayed utility knows
  coverage and edition seats that production learned after admission. The top
  12 at the scored moment shares 6 of 12 (2026-12-03) and 9 of 12 (2026-12-04)
  with what was served. The replay applies today's config to every day, and
  the opinion and skill-launch config changed on 2026-12-04, so part of that
  gap is intended.
- **A variant that changes a card after admission needs more.** The order at
  a past run is read from the finished ledgers. That is exact while a card's
  score is fixed from admission on. In production a card admitted unlabelled
  takes its reader score on a later build; a replayed card already has the
  labels its pool row ended the day with. A variant that moves cards after
  admission has to snapshot the ledger per run and pass each snapshot
  directory to `brief_replay.served_orders`, or gate 4 will not see the
  movement.

The same measurement replaced a Python approximation of the order
(`feed_metrics.brief_order`). Against the real handler over 57 runs of the
committed ledgers it shared 5.4 of the top 12 on average (4.0 of 10, 1.5 of
5), never matched a top-12 set and never had the same lead. It kept releases,
and it had no role caps, source spreading or research rule. Top-10 Jaccard
between runs is driven by arrivals and stayed at 0.879 either way.

### Grading packet

```bash
python3 scripts/feed_replay.py packet                      # 7 days, 4 stories a day
python3 scripts/feed_replay.py packet --against my-variant # stories the two runs seat differently first
```

`packet` adds stories to `data/quality/deck_benchmark/labels/daily-<date>.json`
in the format `scripts/deck_replay.py --packet` writes, so one grade serves
both tools. It reads a `rank` run (`--run`, default `baseline`), never fills
in a grade and never touches an existing entry. Set `grade` to 2, 1 or 0,
then rerun `rank` and `compare --labels gold`.

A grade separates two rankings only when it lands on a story they seat
differently, so each day's sample takes one story per stratum in turn until
it has four:

1. `variant` (with `--against`): stories in the top 12 of exactly one run,
   nearest the twelfth seat first.
2. `boundary`: the twelfth seat, the first story below it, then outward
   (11, 14, ...).
3. `recap_outside`: stories the recap carried that the Brief did not show in
   its top 12, ones with no card first.
4. `front`: one front-page story, a different seat each day.

Seven days at four a day is 28 stories, about five minutes a week. Gold
recall on a sample is a comparison between two runs on the same graded
stories, not an absolute number: `unlabeled_in_top` in `report.json` counts
top-12 stories nobody has graded. Grade a fresh `--against` packet before
comparing a new variant.
