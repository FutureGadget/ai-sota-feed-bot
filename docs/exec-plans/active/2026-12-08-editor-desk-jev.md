# Editor desks: filter and order each desk's bundle with Jev

Status: active, started 2026-12-08.

## Goal

Each editor desk (daily, weekly, Playbook, Foundations, wiki) reads an input
bundle and the desk's agent publishes from it. Make the bundle put the stories
the desk needs first, and make what the desk publishes more credible, without
losing a story the agent would have cited.

## Measures

- **Relevance.** A row is relevant when the desk's agent cited it. Bundles and
  their outputs come from git history, 10 pairs a desk
  (`scripts/desk_replay.py pairs`). An order is scored by the AUC of its score,
  cited against uncited rows, pooled over bundles, with a 95% CI from 1000
  seeded bundle resamples, and by recall at 30. A gate is scored by the rows
  it removes and the citations it loses.
- **Credibility.** A row is credible under the site's own vouch rule
  (`config/reader_rank.yaml` `score.vouch`): a source role that needs no
  vouch, a URL on a known publisher's site, or `traction` at a vouch
  threshold. Traction for old rows is looked up now
  (`scripts/desk_jev_trial.py traction`), because the store keeps 10 days.
  An order is scored by the credible share of its top 30 and of its
  must_consider list.
- **Unbiased slices.** The Playbook agent was told to use the judge fields as a
  relevance hint from 2026-10-25 to 2026-12-03. The 5 Playbook bundles before
  2026-10-27 carry no judge fields, so their citations are independent of Jev.
  Live Jev answers for every row (`scripts/desk_jev_trial.py run`, trial
  `2026-12-08`) make those bundles, and every bundle without stored labels,
  testable.

## Decision rule (fixed before the live results)

For each desk, with the live trial answers overlaid:

1. **Gate.** Take the strictest gate (category exclusions, release exemption,
   judge floor in 0.05 steps) that loses no citation in any bundle, including
   the unbiased Playbook slice. Then step the floor down one notch (0.05) as
   margin. A desk where every floor loses a citation gets no floor.
2. **Order.** Candidates: the current order, newest, judge score, reader score
   with vouch 0.5 and 1.0, desk fit, and the averaged combinations of judge,
   desk fit and newest, each also with a credibility factor (credible 1,
   otherwise 0.5, 0.75 or 0.9). Find the highest AUC. Candidates whose AUC CI
   overlaps the best one are tied. Among tied candidates, keep those whose
   top-30 credible share is at least the current order's. From those, take
   the highest credible share, then the one with fewer parts. If no tied
   candidate keeps credibility, take the tied candidate with the highest
   credible share and report the drop.
3. **must_consider.** Among top-K rules on the chosen order (exclude
   already-filed stories where the desk files, require credibility or not),
   take the highest precision whose credible share is at least today's.
4. **New Jev questions ship only if they win.** A desk-fit question enters
   production only if an order using it is the rule's choice for that desk.
5. **One order per desk, no shadow.** The chosen order replaces the current
   one. Code no desk uses any more is deleted in the same change.

## Steps

- [x] Replay harness with the known numbers reproduced (`scripts/desk_replay.py`).
- [x] Live trial harness (`scripts/desk_jev_trial.py`): gate, reader and
      desk-fit questions, 4,737 rows from 40 bundles, about $0.95.
- [x] Offline experiments (`data/quality/desk_benchmark/variants/experiments/`).
- [x] Live trial run, traction lookup, daily rows added (trial `2026-12-08`:
      4,849 rows from 50 bundles, $0.92 for 14,337 requests).
- [x] Replay with live answers; apply the rule; adversarial check (three
      skeptic reviews: statistics, circularity, desk quality).
- [x] Implement the chosen gates, orders, must_consider rules and the HN floor
      exemption; update the desk skills, specs, ADR and AGENTS.md.
- [x] Replay check 1: `scripts/desk_replay.py run --variant production`
      reproduces the settled table in every data set (lost, R@30, top-30
      credible and must_consider counts equal; AUC differs only in the fourth
      decimal, from `reader_score` rounded as production stores it).
- [ ] Replay check 2: rebuild the newest bundle of each desk with the new
      builders and run `scripts/desk_replay.py check` on it.
- [ ] Replay check 3, two weeks after shipping: `pairs` and `run --variant
      production` on the new pairs, against the "production fields" rows of the
      decisions file. No retuning in between.

## Outcome

The rule picked one desk order per desk; desk fit ships for Playbook and
Foundations, the wiki question does not, and the importance packet and the
recap reader order are deleted.

| desk | gate | HN floor | order | must_consider |
|---|---|---|---|---|
| daily | none | 10 points at 12 h, exempt judge >= 0.80 | judge + reader | top 6, credible |
| weekly | `release_note` | off | judge + reader | top 10, credible |
| Playbook | `drop` (releases exempt), `business_policy`, `off_topic` | off | judge + desk fit + newest, x0.75 not credible | top 8 |
| Foundations | `frontier_product`, `business_policy`, judge < 0.65 | 10 at 12 h, exempt known publisher or judge >= 0.85 | judge + desk fit + newest, x0.75 not credible | top 8, credible, not cited |
| wiki | filed, `release_note`, `business_policy`, `off_topic` | 10 at 12 h, exempt judge >= 0.50 | judge + newest, x0.9 not credible | top 8, credible |

Against each bundle's own order on the same rows (live answers, looked-up
traction), the AUC of the cited stories rose on every desk: daily 0.569 to
0.774, weekly 0.577 to 0.792, Playbook 0.577 to 0.804, Foundations 0.732 to
0.853, wiki 0.558 to 0.904. No desk loses a citation to its gate or floor in
any data set, and the top-30 credible share holds or rises on every desk.
Four readings of the rule were made after the live results (credibility as a
floor, credibility under both traction sources, the Playbook order on its
unbiased slice, the HN floor on all five desks); the owner should confirm them.
Weak spots: Foundations `must_consider` and order are underpowered, and desk
fit starts at 0% production coverage.

- Decisions, evidence and commands:
  [`data/quality/desk_benchmark/decisions-2026-12-08.md`](../../../data/quality/desk_benchmark/decisions-2026-12-08.md)
- Product contract: [`docs/product-specs/desk-order.md`](../../product-specs/desk-order.md)
- ADR: [`docs/design-docs/decision-log.md`](../../design-docs/decision-log.md),
  2026-12-08 "One desk order for the five editor desks, and a desk-fit
  question for Playbook and Foundations"
- Trial: [`data/quality/desk_trial/2026-12-08/report.md`](../../../data/quality/desk_trial/2026-12-08/report.md);
  runbooks: [`docs/how-to/jev-quality-benchmark.md`](../../how-to/jev-quality-benchmark.md)
  "Desk trial", [`docs/how-to/deck-selector-benchmark.md`](../../how-to/deck-selector-benchmark.md)
  "Desk replay"
- Code: `pipeline/desk_order.py`, `pipeline/desk_fit.py`, `config/decks.yaml`
  `desk_order`, `config/desk_fit.yaml`, `config/judge.yaml` `desk_fit`

## Round 2 (started 2026-12-08, after #751 merged)

Round 1 shipped one desk order per desk. This round tests what it left
weak, with the same replay, the same trial answers and the same measures.

### What is tested

1. **Partial desk-fit coverage.** Production starts with no desk-fit answers
   and fills over 7 to 14 days, so newer rows score on three parts and older
   rows on two. Replay simulated coverage ramps by row age and compare
   missing-part rules (skip the part, as shipped, or score it at the median).
   Then backfill desk fit for the retained judged pool.
2. **Reader labels as desk parts.** `actionable` (Playbook) and `measured`
   (Foundations, wiki) are already asked every hour. Test them as order parts
   and in combinations with the shipped parts.
3. **Foundations.** Its order gain has a CI that includes 0 and its
   must_consider precision is 1 to 8%. Test concept and cluster cue matches,
   paper type, the reader labels above, and must_consider variants (other K,
   other credibility requirements, none).
4. **Credibility of `search` and `launch` rows.** Both count as credible under
   the vouch rule; search is the quarantined second-hand lane. Test cite rates
   by role and the effect of requiring a vouch for them on the desks and on
   the Brief (`scripts/feed_replay.py rank`).
5. **Duplicate titles.** Collapse exact-title duplicates to one row.

### Decision rule (fixed before the round 2 results)

- **A new order replaces a shipped one** only when its paired AUC gain over
  the shipped production order has a 95% CI above 0 (paired bundle
  bootstrap), the top-30 credible share stays at or above the shipped order's
  with both build-time and looked-up traction, no citation is lost, and
  leave-one-bundle-out picks it in at least 8 of 10 folds. Playbook is
  decided on its `pre_judge` slice.
- **A must_consider rule replaces a shipped one** when its paired precision
  gain has a CI above 0 and its credible share holds. A desk whose shipped
  list is no more precise than the desk's base cite rate (CI overlaps it)
  gets no must_consider unless a variant clears that bar.
- **The missing-part rule** is the one with the highest mean AUC over the
  simulated ramps, provided it is no worse at full coverage (paired CI not
  below 0).
- **A credibility rule change** is judged by cite rates, not by the credible
  share it redefines. It ships when the rows it stops counting as credible
  are cited less often than the rows still counted (CI excludes 0), the desk
  orders lose no AUC (paired CI not below 0), and the Brief replay passes its
  ship gates.
- **Duplicate collapse** ships when it loses no citation.
- Anything that fails its bar stays as shipped; the round reports it.

### Results (settled 2026-12-08)

Two things change; everything else stays as shipped. Record, tables and
commands: `data/quality/desk_benchmark/decisions-2026-12-08-round2.md`;
decision log, "2026-12-08, round 2".

| # | change tested | outcome |
|---|---|---|
| 1a | missing desk fit at the median instead of skipped | stays (skip): median minus skip on the partial ramps is -0.001 [-0.011, +0.011] on Playbook `pre_judge` and -0.005 on Foundations |
| 1b | missing desk fit imputed | not shipped: not a candidate of the rule |
| 1c | desk-fit backfill of the retained pool | ran 2026-12-08 with `scripts/desk_fit_backfill.py`: 2026-11-26..12-07, 6,167 rows stamped, 0 failed, $0.16; desk fit covers 99 to 100% of judged rows on those days |
| 2 | reader labels as Playbook and wiki order parts | stays: 0 of 104 candidates pass on each desk |
| 3a | new Foundations order parts | stays: 0 of 524 candidates pass |
| 3b | Foundations `must_consider` | **changes to `k: 0`**: with build-time traction the list is 1 of 80 cited, +0.6 pp [-0.8, +3.2] over the base rate, and no variant clears |
| 3c | daily, weekly, Playbook, wiki `must_consider` | stays: every list clears its base rate |
| 4a | `search` rows need a vouch | stays: fails Brief gates 1 and 4 on the default period |
| 4b | `launch` rows need a vouch | stays: no change with looked-up traction |
| 5 | collapse exact-title duplicates | stays: loses up to 3 weekly and 2 wiki citations |

Open items for round 3: retest Foundations `must_consider` on 10 bundles
built after 2026-12-06, pre-register a missing-part rule like impute, and
the owner's question whether Brief gates 1 and 4 read "no worse than
baseline".
