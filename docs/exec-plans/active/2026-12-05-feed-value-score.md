# Feed value score: importance, relative quality and a source prior for the Brief

## Status

| Phase | Change | State |
|---|---|---|
| 0 | Judge floor on the edition's top-band promotion | merged, PR #679 |
| - | Run the 253 plain test functions CI never collected | merged, PR #688 |
| 1 | Log item-level impressions with positions | merged, PR #683, after an independent browser check |
| 2 | Turn the click-rate part of source tuning off | merged, PR #682 |
| 3 | Brief rank scorecard | merged, PR #684, after an independent ledger and feed parity check |
| 4 | Run the setwise comparison against owner grades | measured 2026-12-05, not adopted. Workflow merged in PR #681 for an API rerun |
| 5 | Importance in the Brief, updated while a card is live | measured in PR #685, not shipping as a ranking term |
| 6 | Source prior from recap keeps | measured 2026-12-05, stopped: no signal beyond source role |
| 6b | Reserved seat for a rarely shown source | deferred until click learning returns |
| 7 | One ranker for the edition and the Brief | not started, gated on production cycles |
| 8 | Show the reason for a card's rank in the UI | not started, nothing to show yet |
| 9 | Labels the owner can give | open. A graded packet was tried and withdrawn (PR #687, reverted in #689). Retention for labeled days merged in PR #686 |
| 10 | Reader-question ranking in shadow | pipeline half in review (PR #691): Jev labels and `reader_score` on Brief cards, served order unchanged. The alternative order in the feed API and the side-by-side page are a second PR |
| 11 | Recaps follow the reader ranking | in review: daily and weekly bundles ordered by `reader_score`, `must_consider` from the top, importance packet removed from these two desks |

Update this table and the results log at the end as each phase lands.

## Problem

The served Brief orders stories by a utility that is mostly the judge score.
Four measured facts say that order can be better and that reader clicks cannot
be what improves it.

1. **The judge gates well and ranks at chance.** It scored AUC 0.97 to 1.00 as
   a keep/drop gate on the 50-item benchmark, and AUC 0.53 against 70 owner
   grades for stories that pass the gate (decision log, 2026-10-26 and
   2026-10-29).
2. **Importance is computed and the feed does not use it.**
   `pipeline/deck_importance.py` scores each event by distinct publishers,
   first-party launch and Hacker News points. Only the five recap bundle
   builders import it. The Brief has a weaker term,
   `coverage * log1p(source_count - 1)`, frozen at admission.
3. **Click data is too thin and its denominator is wrong.** About 100 clicks
   and 29 feedback votes arrive in 30 days from 5 to 6 returning readers a
   week. `pipeline/auto_tune.py` divides clicks by what the pipeline ranked,
   not by what a reader saw, because the client logs impressions as a count
   with no item ids. Nine sources sit at the maximum -0.15 penalty: eight with
   zero clicks, mostly release feeds the default Brief never shows, and
   `openai_blog` with one click.
4. **No source is ever given exposure it has not already earned.** Nothing in
   ranking, the ledger or the serving path explores.

## Direction

Large feed systems moved from click prediction to explicit value scores once
clicks proved to reward bait. This site has an LLM that reads every article
and an owner who grades, so it can start at the value score.

The Brief utility becomes four terms on top of the existing gate:

- **Importance.** Independent publishers on one event, first-party original,
  launch, Hacker News points. Recomputed on every ledger run. A live card's
  utility can rise and never falls, so no card disappears or sinks because of
  this term.
- **Relative quality.** A strength from setwise LLM comparisons
  (`pipeline/setwise.py`, Bradley-Terry). Adopted only if phase 4 shows it
  beats the judge on owner grades.
- **Source prior.** Each source's share of gated items that a daily recap kept
  or the owner graded useful, shrunk toward the overall rate when the source
  has few items. It replaces click rate as the learned per-source term.
- **Freshness at admission.** Unchanged.

Finishing stays deterministic. A reserved seat for a rarely shown source was
part of the first design and is deferred (phase 6b explains why).

### What stays out

- Per-reader ranking. Pinned topics, the watchlist and hide stay client-side
  lenses (BL-003 guardrail).
- Any learned click model, until item-level impressions have accumulated.
- An LLM that orders the whole feed. Caps, memory and dedupe stay in code.

## Constraints

- One shared ranking for every reader.
- The Brief stays append-only inside its 24-hour window. Cards may move up.
  No card leaves early.
- One logical ranking change at a time, with 2 to 3 production cycles between
  merges (`docs/status/tuning-governance.md`). The PRs can be written in
  parallel. They merge one at a time.
- No ranking change ships on argument alone. Each one has a number below.

## How each change is measured

Live traffic cannot measure a ranking change at this audience size, so every
change is replayed offline.

- **Gold labels.** Owner grades (2 must-read, 1 useful, 0 should not be
  there). The 70 existing grades cover 2026-10-24 to 10-27, which is older
  than every retained pool file (14 days) and Brief ledger (3 days). Phase 3
  adds a packet for the retained window. Gold numbers exist once the owner
  grades it.
- **Silver labels.** Stories a daily recap carried. Recaps before 2026-12-03
  were written from bundles that importance had not ordered, so they are an
  independent label for phase 5. From 2026-12-03 on they are not.
- **Scorecard.** For each replayed day, rebuild the Brief order under a config
  variant and report, for the top 5 and the top 12 (the two sizes the home
  page shows): recall of labeled stories, nDCG, and the existing stability
  numbers (top-10 Jaccard, unexpected removals).

### What the first baseline showed (2026-12-05, PR #684)

Measured on the 8 retained days before 2026-12-03, 91 recap-carried stories:

- **The Brief's top 12 holds recap stories at the rate of a random order.**
  Top-12 recall is 0.308. A random order of each day's visible list scores
  0.297, with a 5th to 95th percentile band of 0.253 to 0.341.
- **Half of the recap stories cannot reach the top 12 at all.** Only 46 of 91
  are in the visible list. 21 passed the gate and got no card, 19 of them
  Hacker News stories stopped by the per-source quota. 15 sit under the cap
  fold and 8 have a card outside the 24-hour window. The ceiling is 0.505.
- **Silver labels cannot decide a variant alone.** A random order passes the
  first two gates below in 27% of 2,000 draws. Silver also rewards recent
  publication: a probe that only raises the freshness weight passes every gate.
- The Python copy of the serving order shared 5.4 of the real handler's top 12
  on average, so the replay now calls `api/feed.js` itself.

### Ship gates, fixed before any variant is run

The gates were tightened after the baseline, before any ranking variant was
scored. A ranking variant ships only when all of these hold:

1. **Gold decides.** (Not achievable as written, see "The owner will not grade
   a packet" above.) The owner grades a packet built from the stories that are
   in the top 12 of exactly one of the two orders
   (`feed_replay.py packet --against <variant>`). With at least 20 such
   stories graded, the stories only the variant shows have a higher mean grade
   than the stories only the baseline shows.
2. **Silver does not contradict it.** Pooled top-12 recall of recap stories on
   days before 2026-12-03 is not below the baseline's, and is reported next to
   the random-order band. Silver above the band counts as support. It is never
   enough alone.
3. Unexpected removals stay at 0.
4. Mean top-10 Jaccard across runs stays at or above 0.80 (it is 0.87 today).

A variant that fails is recorded in the results log and does not ship. Until
gate 1 can be read, a new term lands with weight 0, so the served order does
not change.

## What the three candidates showed (2026-12-05)

All three new terms were measured the same day. None can be told apart from
noise with the labels that exist.

- **Importance (PR #685).** Of 862 Brief cards, 83% score 0, 14% score 1 from
  the flat first-party bonus, and 3.7% have two or more publishers on their
  event. The four variants moved 0.5 to 1.5 top-12 seats a day and top-12
  recall from 0.308 to at most 0.319, inside the random band. The seats it
  alone promoted were mostly first-party blog posts. The site's sources rarely
  cover the same event, so publisher agreement has little to count here.
- **Setwise comparison.** Four Sonnet subagents ranked the 44 groups the
  evaluator builds from the 70 owner grades, with the evaluator's own prompt.
  Pooled AUC is 0.531 against the judge's 0.539. A random score lands between
  0.35 and 0.64 on these labels (12 negatives of 70), so neither number is
  evidence. The ranker saw only a title for 42 of the 70 stories. This was not
  the API path: PR #681 reruns it there.
- **Source prior.** Stopped before any production code. Its pooled AUC of 0.86
  for "the recap kept this story" came entirely from arXiv: daily bundles
  include only `news` items, so a paper can never be kept. With research
  removed it scores 0.530, inside the shuffle band, and the same as a prior on
  source role alone.

Two facts about the labels came out of this:

- **Recap picks cannot credit a paper.** A research card in the top 12 can
  never be a silver hit. Silver under-credits any order that shows papers.
- **Recap picks are not independent of the judge.** The bundle shows the recap
  agent each story's judge score. The judge's AUC against recap keeps on
  non-research stories (0.695) is flattered by that.

So the statement "the judge ranks at chance past its gate" rests on 70 grades
that cannot detect anything short of a strong effect. It is unproven, not
shown. Owner grades are the only independent label, and there are too few.

### The owner will not grade a packet (2026-12-05)

A packet of 84 past stories was built for the owner to grade, with a page to
grade them on. The owner declined for two reasons, both of which stand:

- **It is too much.** 84 stories is not a five-minute task.
- **Importance is tied to the moment.** Some stories matter only on the day
  they appear. A grade given a week later measures hindsight, not what the
  Brief should have shown that morning.

The second reason also weakens the 70 October grades, which were given after
the fact. And it agrees with the one probe that cleared the random band on
recap picks: raising the freshness weight alone (top-12 recall 0.374 against a
band of 0.253 to 0.341). That is a lead, not a result. Recap picks favour the
day's own stories by construction.

Gate 1 below cannot be met as written. Until a label source exists that the
owner can give at reading time, no ranking term changes.

### What follows

1. **Find a label the owner can give while reading.** It has to be captured in
   the moment, with the Brief's order at that time, and cost a few taps a day
   at most. The cards already carry useful, irrelevant and hype buttons, and
   phase 1 records which cards were seen and where. Whether the owner will use
   them, and in what form, is the owner's call and is not decided.
2. **Treat recency as part of value.** Test the freshness weight first once a
   label exists.
3. **Look at the quota before the score.** 19 of 91 recap-carried stories
   never got a card because of the per-source quota. Which stories take the
   quota is a larger lever than how admitted cards are ordered.
4. **Give the comparison real evidence.** Rerun setwise with the content
   excerpt the judge reads, not the title.
5. **Keep the Brief's score as it is.** No measured change beats it.

## Phases

### 1. Log item-level impressions

The client sends `impression_batch` with `count` and `run_id` only
(`ui/templates/index.html`, `captureEvents`). Send the item ids and rank
positions the reader actually saw. Nothing reads them yet. Every later use of
clicks needs this data, and it only accumulates from the day it ships.

### 2. Turn the click-rate part of source tuning off

Set `auto_tune.ctr_enabled: false` in `config/ranking.yaml`. An explicit
switch keeps "off" distinct from a source that clicks at the average rate. The
edition score, the Brief utility and the deck utility all read the same
`data/feedback/source_adjustments.json`, so one change covers all three. The
explicit-vote part stays, which keeps the reader-tuning badge honest.

### 3. Brief rank scorecard and grading packet

Extend `scripts/feed_replay.py` and `pipeline/feed_metrics.py` to rebuild the
Brief under a config variant and report the scorecard above against silver
and gold labels. Add a packet command that writes the retained window's Brief
stories for owner grading, in the label format `scripts/deck_replay.py`
already uses.

### 4. Setwise comparison against owner grades

`scripts/setwise_eval.py` is built and has never been run. It needs Anthropic
credentials, which no agent session holds. CI authenticates with a workload
identity pinned to `main`, so a manual workflow runs it there and prints the
report in the run summary. Adopt the
relative-quality term only if setwise clears the judge on pooled AUC and on
most days.

### 5. Importance in the Brief

Add an importance term to the Brief utility from `pipeline/deck_importance.py`
with recap days excluded, recomputed on each ledger run and applied
promote-only. Store the reasons on the card so phase 8 can show them. Compare
three variants on the scorecard: baseline, importance added to the coverage
term, importance replacing it. The term lands with weight 0. The owner's
grades on the packet choose the weight.

### 6. Source prior

Build the prior walk-forward, so a day is scored only with labels from earlier
days. It lands with weight 0 like importance, and gets its own packet and its
own decision after phase 5 is decided. One change is graded at a time so the
grades say which change helped.

### 6b. Reserved seat for a rarely shown source (deferred)

A reserved seat pays for itself when exposure produces the labels a system
learns from. Here it would not. Recap keeps come from bundles built from the
whole judged pool, owner grades come from packets sampled by rule, and click
learning is off after phase 2. None of them depend on where the Brief showed a
story. The seat would cost a top-ten position and teach nothing. Revisit it
when item-level impressions (phase 1) have accumulated enough to turn click
learning back on. Source spread in the top of the Brief is already handled by
the source-decay rule and the caps.

### 7. One ranker

The edition's Stage C score and the Brief utility rank the same stories with
different formulas. Once phases 5 and 6 have run in production, score the
edition with the Brief utility and delete the Stage C terms it replaces. Not
started. It needs production cycles first.

### 8. Reasons in the UI

Each utility term is a reason a card can show: "covered by 6 publishers",
"first-party launch", "new source". This follows phase 5 and belongs with
`docs/exec-plans/active/2026-12-04-ui-simplification.md`.

### 10. Reader-question ranking in shadow

Phases 4 to 6 added terms to the Brief's utility and none could be told from
noise. This phase starts from the reader instead. The owner asked for a
ranking from the point of view of an engineer who uses AI agent tools every
day or builds them, was shown that day's live Brief ordered that way next to
the served order, and approved the same-day side-by-side on 2026-12-05.

- **Labels.** The quality judge answers four questions about every item it
  gates: `job` (changed, proven, new, noise), `distance` (core, adjacent,
  far), `measured` and `actionable` (probabilities). The labels were first
  planned as a Sonnet call per card. The owner asked for Jev instead, which
  already reads every candidate and costs about $0.00006 a card.
- **Score.** `reader_score` is a product of the label weights, the judge
  score and a stale-on-arrival factor. It is deterministic and its weights are
  in `config/reader_rank.yaml`.
- **Order.** The feed API composes the top 12 from the scores
  (`lib/reader-order.js`): up to 3 changed stories, then new stories close to
  the reader's work (4 seats, a soft limit), then proven stories, then any
  eligible card. One X account holds one seat. A noise story or one with a
  judge score under 0.6 cannot take a seat. Nothing is dropped. The numbers
  are in `config/reader_rank.yaml` `composition`.
- **Shadow.** The pipeline writes the labels and the score on every Brief
  card. The feed API offers the reader order as an alternative and a page
  shows both orders side by side. The served order, admission, the gates and
  the quotas do not change.
- **What decides.** The side-by-side is the label the owner gives while
  reading, the one "What follows" item 1 asks for. The served order changes
  only after the owner prefers the reader order on that page over several
  days. One day's agreement with the owner's own top 12 is why the phase
  exists. It is not the ship gate.

Contract: `docs/product-specs/live-feed.md`, "Reader labels". Trial script and
numbers: `docs/how-to/jev-quality-benchmark.md`, "Reader labels".

### 11. Recaps follow the reader ranking

The owner expects the daily and weekly recaps to follow the Brief's ranking,
and prefers one ranking to two side by side. The recap bundles were ordered by
the importance packet (`pipeline/deck_importance.py`).

- **Join.** `pipeline/deck_reader.py` joins each bundle article to its row in
  the judged pool by URL and sets `reader` and `reader_score` with
  `reader_rank.card_fields`, the function the Brief ledger uses, from the
  labels, the judge score and the hours from `published` to the pool's first
  sighting. One story has one score in the Brief and in the recaps.
- **Order.** `articles` by `reader_score`, newest first on a tie, then the
  unlabelled articles, newest first.
- **Must consider.** The top of that order: labelled, `job` not `noise`, judge
  score at least `composition.judge_floor` or unjudged, one entry per
  `event_group` or feed `story_key`, one per X account. Each entry says why in
  words from the labels. Sizes stay 6 (daily) and 10 (weekly), in
  `config/decks.yaml` `reader_order`.
- **Removed.** The importance packet no longer orders or annotates these two
  bundles, and `config/importance.yaml` lost their decks and the per-deck
  `recap_days` switch. Playbook, wiki and Foundations keep it. The weekly
  bundle no longer says which stories ran in a daily recap: nothing in the
  weekly skill used it apart from the old order.
- **The agent.** Both skills tell it to choose by the reader's three
  questions, what each field means, to read `must_consider` first and to lead
  with the strongest `changed` story. It still makes the final choice.

On real data the pool carried no labels yet (the reader pass started on
2026-12-05), so a temp copy was labelled with the live reader pass. Numbers
are in the results log.

## Risks

- **Circular labels.** Recap picks from 2026-12-03 on were chosen from
  importance-ordered bundles. Phase 5 is scored on earlier days only. Phase 6
  is scored walk-forward.
- **Coverage is not importance.** A publisher count rewards syndicated
  rewrites. Event grouping in `deck_importance.py` counts a publisher once and
  Hacker News once.
- **Order moves inside the day.** Promote-only updates change positions
  between refreshes. Gate 4 bounds it.
- **The Hacker News quota hides recap stories.** 19 of 91 recap-carried
  stories passed the gate and lost their seat to the per-source quota. Which
  Hacker News stories take the quota is an admission question that importance
  could answer. Not in a phase yet.
- **Small label sets.** One grader and few negatives. A difference of a few
  points is noise. The gates ask for agreement across days for that reason.

## Results log

| Date | Change | Measure | Baseline | Variant | Decision |
|---|---|---|---|---|---|
| 2026-12-05 | Edition top-band judge floor | Stored runs where a below-floor post was promoted | 0 of 500 | 0 of 500 | Fixed in PR #679 as a latent defect |
| 2026-12-05 | Brief baseline against recap picks | Top-12 recall, 8 days before 2026-12-03 | random order 0.297 (0.253 to 0.341) | production 0.308 | The current order is at chance on this label. Gates tightened to require owner grades |
| 2026-12-05 | Importance in the Brief, 4 variants | Top-12 recall, 8 days before 2026-12-03 | 0.308 | 0.308 to 0.319 | Inside the random band (0.253 to 0.341). Not shipping as a ranking term. PR #685 stays a draft |
| 2026-12-05 | Setwise comparison, Sonnet subagents, title-level evidence | Pooled AUC on 70 owner grades | judge 0.539 | setwise 0.531 | Random band 0.35 to 0.64. Not adopted. Rerun with excerpts |
| 2026-12-05 | Source prior, walk-forward | AUC for recap keeps, research removed | judge 0.695 | prior 0.530 | Shuffle band 0.459 to 0.542. Stopped at the predictor test |
| 2026-12-05 | Click-rate tuning off | Sources adjusted, on the committed inputs | 32 | 3 | PR #682. `openai_blog` -0.15 to -0.02, `databricks_blog` +0.15 to none, reader-boosted badge 4 sources to 1 |
| 2026-12-05 | Reader-question order, Sonnet labels from title and one-line summary | Top-12 stories shared with the owner's own 12, one day, 71 cards | served order 4 | Sonnet 8, Haiku 6 | Approved by the owner as a same-day side-by-side. All six served stories the owner would drop score under 0.17. Haiku and Sonnet agree on job for 62 of 71 cards and on all four labels for 21. Two Haiku runs agree on job for 64 |
| 2026-12-05 | Reader labels from live Jev, four choice questions | Same measure. Stories the owner would drop that reach the top 12, of 6 | served order 4 shared | 7 shared and 3 dropped present on 59 answered cards. A second run with the X posts answered: 8 shared and 2 present, then 7 and 2 after one rewording | Not used. Jev flattens `use` (apply for 49 of 59, 61 of 71 in the second run) and `evidence` (numbers for 35 of 59) when they are choices |
| 2026-12-05 | Reader labels from live Jev, production set: job and distance as choices, measured and actionable as yes or no | Same measures | served order 4 shared | 8 shared, 0 of 6 present, under the trial's composition rule (3 changed, 3 new, then proven) | Shipping in shadow. Two runs: job identical for 71 of 71, distance for 69, probabilities within 0.07, same 12 stories. A rerun through the production request gave 8 and 0 in both of its rounds under the same rule. $0.0041 for 71 cards. `actionable` is compressed (10th to 90th percentile 0.14 to 0.63) |
| 2026-12-06 | Recaps in the reader order, 2026-12-04 daily bundle rebuilt from committed data, pool rows labelled in a temp copy by the live reader pass (2,916 judged rows 2026-11-27..12-05, all answered, 324 with a page excerpt) | Published recap cards (16 of 21 in the rebuilt bundle) in the top 15 | importance order 6 | reader order 7 | Shipping. `must_consider` 3 entries (Qwen4 on vLLM, a 17-publisher DeepSeek policy story, an 852-point HN essay) became 6 (Gemini API mid-conversation instructions, Qwen 4, a measured Qwen cost story, CircleCI, a multi-agent measurement, Azure HorizonDB). Jev labels the DeepSeek story and the HN essay noise. W49 weekly (unpublished, 587 of 590 labelled): the old top 15 held 11 echoes of one DeepSeek-on-Ascend event, the new top 15 holds only changed or proven core stories, though the first three are one Gemini API launch (two URLs of one post and an X post about it). Playbook, wiki and Foundations bundles identical apart from clock fields |
