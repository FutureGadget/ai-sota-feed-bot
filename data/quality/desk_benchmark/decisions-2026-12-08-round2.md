# Editor desks: round 2 decisions (2026-12-08)

This file settles round 2 of
`docs/exec-plans/active/2026-12-08-editor-desk-jev.md` ("Round 2"). Round 1
(`decisions-2026-12-08.md`, merged in #751) shipped one desk order per editor
desk. Round 2 tested five things round 1 left weak, against the decision rule
the plan fixed before the results. Every change is walked through that rule
below. Where the skeptic review refuted a reading with evidence, this file
follows the evidence and says so.

**Number labels.** A number is **measured** by the command named next to it
unless marked **inferred** (derived by reasoning from measured numbers) or
**guess**. CIs are 95% intervals from 1000 paired bundle resamples (seed 7, the
harness draws, nearest rank) unless named otherwise; rate CIs in the role
tables are Wilson intervals. No paid call was made for this file or for the
round 2 experiments: every live answer is the 2026-12-08 trial
(`data/quality/desk_trial/2026-12-08/answers.json`, `traction.json`).

**Data sets.** The four views of round 1, over the same 50 bundles (10 per
desk):

| name | judge fields | traction |
|---|---|---|
| A | live trial answers | the stores at the pair's commit, merged with the 2026-12-08 lookup |
| B | live trial answers | the stores at the pair's commit only (build-time) |
| C | the bundle's stored fields (`--trial-blocks reader,desk_fit`) | build-time |
| D | the bundle's stored fields | looked-up |

Reader labels and desk fit come from the trial in all four. Relevance (AUC,
precision) is read on A, as in round 1 (round 1 reading 3). Credibility is
read with both traction sources.

**Scratch scripts.** The experiments ran from gitignored scripts under
`data/quality/desk_benchmark/runs/round2/` (`coverage/`, `areas23/`,
`area45/`, `attack/`). They import `scripts/desk_replay.py` and
`pipeline/desk_order.py` and are not committed, so the commands below rerun
only on the machine that holds them. `PY=/Users/danu/myhome/repos/ai-sota-feed-bot/.venv/bin/python`.
The tracked harness changes that would make them reproducible are listed
under "Round 3" at the end.

## Verdicts

| # | change tested | bar (plan's decision rule) | verdict |
|---|---|---|---|
| 1a | missing desk fit scored at the median instead of skipped | highest mean AUC over the simulated ramps, no worse at full coverage | **stays as shipped (skip)** |
| 1b | missing desk fit imputed from the row's other parts | not a candidate of the fixed rule | **not shipped** |
| 1c | backfill desk fit for the retained judged pool | planned step (no bar) | **do it** (spec B) |
| 2 | reader labels (`actionable`, `measured`) as order parts, Playbook and wiki | order rule | **stays as shipped** |
| 3a | Foundations order with concept and cluster cues, paper type, reader labels | order rule | **stays as shipped** |
| 3b | Foundations `must_consider` | base-rate bar, then variant bar | **changes: no list (`k: 0`)** (spec A) |
| 3c | `must_consider` of daily, weekly, Playbook, wiki (base-rate check only) | base-rate bar | **stay as shipped** |
| 4a | `search` rows need a vouch to be credible | credibility rule | **stays as shipped** (owner question on Brief gate 4) |
| 4b | `launch` rows need a vouch to be credible | credibility rule | **stays as shipped** |
| 5 | collapse exact-title duplicates to one row | no lost citation | **stays as shipped** |

Two things change: Foundations stops getting a `must_consider` list, and a
one-off backfill stamps desk fit into the retained judged pool. Nothing else
changes.

## 1. Partial desk-fit coverage

### Setup

Production started with no desk-fit answers: `data/processed/desk_fit.json`
did not exist and 0 of 8,237 retained pool rows had `desk_fit` (measured,
`$PY data/quality/desk_benchmark/runs/round2/coverage/pool_count.py`). The
hourly pass fills the window over 7 days (Playbook) and 14 days (Foundations)
(inferred from the windows). The coverage experiment replayed the shipped
Playbook and Foundations orders (`--variant production`) with desk fit kept
only on rows published within d days before the bundle's build, d = 0..14,
and at random coverage of 25, 50 and 75% (10 seeds each). Its replay of full
coverage equals round 1's A row exactly (Playbook AUC 0.804, Foundations
0.853; measured, `coverage/sanity.py`).

Commands (`R=data/quality/desk_benchmark/runs/round2/coverage`):
`$PY $R/sanity.py; $PY $R/ramp.py; $PY $R/tables.py > $R/tables.txt; $PY $R/combined.py; $PY $R/pool_count.py; $PY $R/cost.py`.
Skeptic: `(cd data/quality/desk_benchmark/runs/round2/attack && $PY cov_attack.py)`.

### 1a. Skip or median (the plan's two candidates)

The plan names two candidates: skip the part (shipped) or score it at the
median. The measure is the mean AUC over the simulated ramps, read on A;
Playbook is decided on its `pre_judge` slice (5 bundles, 1,290 rows, 34
cited), Foundations on all 10 bundles (7,880 rows, 37 cited).

Median minus skip, mean over the 18 scenarios the coverage experiment ran
(ramps 0..14 and random 25/50/75), paired CI (measured, `tables.py`):

| desk / slice | A | B | C | D |
|---|---|---|---|---|
| Playbook pre_judge | +0.001 [-0.004, +0.007] | +0.003 [-0.004, +0.011] | +0.001 [-0.004, +0.006] | +0.002 [-0.001, +0.006] |
| Playbook all 10 | -0.005 [-0.012, +0.003] | -0.003 [-0.009, +0.005] | -0.003 [-0.009, +0.003] | -0.004 [-0.011, +0.002] |
| Foundations | -0.005 [-0.010, +0.002] | -0.004 [-0.009, +0.004] | -0.004 [-0.009, +0.002] | -0.005 [-0.010, +0.001] |
| one rule, Playbook pre_judge + Foundations | -0.0004 to -0.0018 in all four (measured, `combined.py`) | | | |

At full coverage median minus skip is +0.003 [+0.001, +0.005] on Playbook
pre_judge A, and every rule passes "no worse at full coverage" (measured,
`tables.py`).

**Skeptic finding, followed.** Playbook's window is 7 days, so ramps 7 to 14
are 8 identical copies of full coverage: 8 of the 18 scenarios (measured,
`cov_attack.py`). Full coverage is what the rule's second clause tests on its
own; the ramp mean is meant to measure the partial coverage production
passes through. Over the partial ramps only (0 to 6 days), median minus skip
on Playbook pre_judge is A -0.001 [-0.011, +0.011] (leave-one-bundle-out
picks skip in 3 of 5), B +0.001 (median 3 of 5), C -0.004 [-0.011, +0.003]
(skip 5 of 5), D -0.001 (skip 3 of 5) (measured, `cov_attack.py`).

**Rule walk-through.**
1. Highest mean over the ramps, on A: on the partial ramps, skip on Playbook
   pre_judge (-0.001 for median), skip on Foundations (-0.005), skip as one
   rule for both desks. Only the 18-scenario mean, inflated by the duplicated
   full-coverage cells, gives median +0.001 on Playbook.
2. No worse at full coverage: both pass.

**Verdict: skip stays.** Every difference is 0.001 to 0.005 AUC with CIs
across 0, so the rule does not separate the two in practice; what it does
pick, read on the partial ramps, is skip.

### 1b. Impute (not a candidate)

The coverage experiment also tried `zero`, `gate50`, `gate80`, `refcdf` and
`impute` (a within-bundle least-squares prediction of the missing fit from
the row's other part percentiles). `impute` has the highest mean on Playbook
all-bundles in every data set (A +0.007 [+0.002, +0.012]) and on pre_judge A
+0.005 [-0.003, +0.013] (measured, `tables.py`). It is not shipped:

- It is not one of the plan's candidates, and its predictors were changed
  after its first version silently fell back to skip (the coverage report
  says so).
- It was the best of 7 rules, so its margin carries the winner's curse.
- On the decision slice its CI includes 0 in all four data sets; on the
  partial ramps leave-one-out picks skip 5 of 5 in C, and splits skip 2,
  impute 2, median 1 in D (measured, `cov_attack.py`).
- The other rules are below skip on every mean: zero -0.007 to -0.023,
  gate50 -0.005 to -0.016, refcdf -0.003 to -0.011 outside pre_judge C and D
  (measured, `tables.py`).

A rule like impute has to be fixed in a round 3 rule before its results and
tested on bundles built after 2026-12-08.

### 1c. Backfill (planned step)

The plan says "then backfill desk fit for the retained judged pool". The
backfill is worth doing, for a short time:

- Full coverage against the ramp mean: Playbook pre_judge A 0.835 against
  0.811 over ramps 0..7, Playbook all A 0.804 against 0.781 (measured means,
  `tables.py`; the gap of about +0.024 AUC is inferred from them).
- The hourly pass reaches full coverage on its own after 7 days (Playbook)
  and 14 days (Foundations) of runs, so the backfill improves only the
  bundles built before then: about 1 or 2 Playbook editions and about 4
  Foundations bundles (inferred from the bundle dates in the cache, skeptic).
  Its value falls every day it waits.
- Once covered, the missing-part rule touches only the 2 to 3% of rows that
  are unjudged or under the evidence floor (inferred, coverage report).

What the hourly run writes (read from the code, so **inferred**):
`judged_pool.record_run` writes only `data/quality/pool/<UTC date of the
run>.json` (`pipeline/judged_pool.py:263-285`); `prune_runtime_data.py
--pool-days 14` deletes pool files older than today minus 14; `traction.py`
and `brief_ledger.py` only read the pool; `load_pool_days` lets a non-empty
value win and the latest day win between two non-empty values, so a
backfilled `desk_fit` survives a newer row without one and gives way to a
newer hourly answer. A one-off that writes only pool days from today-12 to
yesterday (one day of slack before the prune edge, never today) cannot
conflict with the bot.

Cost (**inferred** from the trial's measured desk-fit rate, $5.17e-05 per
request over 4,779 requests, $0.2469, for a 3-question request; production
asks 2; `coverage/cost.py`):

| range | unique URLs needing a request | cost at the trial rate |
|---|---|---|
| all 15 retained days | 4,901 | $0.253 |
| 11-25..12-07 | 4,220 | $0.218 |
| 12-01..12-07 | 2,649 | $0.137 |

The trial already answered 1,269 of the 4,220 (measured, `cost.py`), but with
a 3-question request (it also asks the wiki question) and so another store
key. The backfill does not reuse them: whether the values match is a
**guess**, and the saving is at most about $0.07 (inferred).

The pool coverage ceiling: the newest Playbook bundle (2026-12-01) has 344 of
344 rows in the retained pool, the newest Foundations bundle (2026-12-04) 710
of 783 (91%); the gap is files pruned since that build (measured,
`pool_count.py`).

**Verdict: run the backfill** (spec B), soon.

## 2 and 3a. New order parts

Commands (`R=data/quality/desk_benchmark/runs/round2/areas23`):
`$PY $R/sanity.py`; `(cd $R && $PY orders.py playbook; $PY orders.py playbook --all-bundles; $PY orders.py wiki; $PY orders.py foundations)`;
`(cd $R && $PY families.py <desk>)`; `(cd $R && $PY explore.py; $PY nofit.py)`.
The sanity script reproduces round 1's production rows exactly (for example
Foundations A AUC 0.853, B 0.882; measured).

Candidates: each new part on top of every subset of {judge_score, desk_fit,
newest}, weight 1 or 0.5, times a credibility factor of none, 0.5, 0.75 or
0.9; the Foundations grid also takes every pair of its features. 104
candidates for Playbook and wiki, 524 for Foundations. Gate, HN floor and
`must_consider` are production's, so no candidate loses a citation (lost 0
everywhere, measured).

**Rule walk-through** (a new order replaces the shipped one only when all
four hold): paired AUC gain on A with CI above 0; top-30 credible share at or
above the shipped order's in all four data sets; no citation lost;
leave-one-bundle-out picks it in at least 8 of 10 folds (4 of 5 on Playbook
pre_judge).

| desk (slice, bundles, cited) | shipped AUC A; top-30 credible A/B/C/D | best candidate by AUC A | gain A [CI] | its credible A/B/C/D | best with credibility held: gain [CI] | candidates passing | leave-one-out |
|---|---|---|---|---|---|---|---|
| Playbook (pre_judge, 5, 34) | 0.835; 87/71/89/95 | +actionable*0.5 cred0.75 | -0.014 [-0.020, -0.009] | 90/77/87/97 | -0.040 [-0.051, -0.031] | 0 of 104 | 5 of 5 none |
| | | +measured*0.5 cred0.75 | -0.007 [-0.029, +0.012] | 86/72/81/91 | -0.049 [-0.070, -0.027] | | |
| Foundations (10, 37) | 0.853; 81/38/33/80 | +cue_clusters*0.5 cred0.9 | +0.024 [+0.008, +0.040] | 46/22/16/41 | cred0.75: +0.014 [-0.014, +0.048] | 0 of 524 | 10 of 10 none |
| | | +actionable*0.5 cred0.9 | +0.015 [-0.013, +0.038] | 45/19/15/42 | +0.005 [-0.007, +0.016] | | |
| | | +cue_clusters+concept_cos cred0.9 | +0.017 [-0.014, +0.045] | 44/21/19/41 | -0.002 [-0.056, +0.070] | | |
| | | +measured+cue_clusters+concept_cos cred0.9 | +0.008 [-0.021, +0.035] | 40/18/17/41 | -0.004 [-0.062, +0.052] | | |
| | | +cue_clusters+paper cred0.9 | +0.013 [-0.032, +0.055] | 41/11/8/40 | -0.050 [-0.091, +0.011] | | |
| wiki (10, 165) | 0.904; 62/46/40/58 | +actionable*0.5 | -0.006 [-0.021, +0.013] | 38/27/23/34 | -0.048 [-0.064, -0.028] | 0 of 104 | 10 of 10 none |
| | | +measured*0.5 | -0.009 [-0.028, +0.008] | 32/20/16/28 | -0.043 [-0.060, -0.026] | | |

All measured by `orders.py` and `families.py`. Relaxing the credibility check
to A and B only still leaves 0 candidates on every desk (measured,
`families.py`).

The one CI above 0, Foundations `+cue_clusters*0.5 cred0.9`, gets its gain by
weakening the credibility factor: its top-30 credible share falls from 81% to
46% on A and from 38% to 22% on B. It is also the best of 524 candidates, so
one CI above 0 is expected by chance (skeptic). It fails the credibility bar.

Single parts on their own (A, all bundles, AUC; measured, `explore.py`):
Playbook judge_score 0.825, actionable 0.649, measured 0.711; Foundations
judge_score 0.798, desk_fit 0.786, measured 0.667, concept_cos 0.670, paper
0.578, cue_clusters 0.574; wiki judge_score 0.807, newest 0.830, actionable
0.648, measured 0.627.

The fallback without desk fit (the state production is in today) does not
clear the rule either: Playbook all-bundles `+measured*0.5` gains +0.029
[+0.007, +0.047] on A but lowers credibility (87/70/77/92 against
88/72/85/94); pre_judge +0.009 [-0.021, +0.029]; Foundations +0.006 [-0.020,
+0.034]; wiki every label negative (measured, `nofit.py`). The backfill (1c)
makes this state short.

**Verdict: every shipped order stays.**

## 3b. Foundations `must_consider`

Commands: `(cd data/quality/desk_benchmark/runs/round2/areas23 && $PY mc.py foundations && $PY mc_detail.py)`;
skeptic `(cd data/quality/desk_benchmark/runs/round2/attack && $PY mc_attack.py)`.

The shipped list is the first 8 credible rows of the order with
`judge_score` >= 0.6 or unjudged, not cited by a concept, one per event. Base
cite rate on gate-kept rows: A 0.77% (37 of 4,831), B 0.66% (37 of 5,572)
(measured, `mc.py foundations`).

**How the bar is read.** The rule does not name a data set for
`must_consider`. Round 1 read relevance on A because the rows the lookup
turned credible were cited no more often than the rows it left alone, so the
lookup changed credibility, not relevance (round 1 reading 3). On this list
that premise fails by measurement: 5 of the 6 cited entries on A are arXiv
papers that are in the list only because the 2026-12-08 lookup found their
venue acceptance or Hugging Face upvotes; on B the list's only cited entry is
one first-party post (measured, `mc_detail.py`). The list's membership, and
so its precision, depends on traction through the credible filter. So the
base-rate bar is read on live judge fields with both traction sources (A and
B), the same pair round 1 used for the credibility floor. C and D are shown
for completeness.

**Step 1: is the shipped list more precise than the base rate?**

| data set | cited / listed | precision [CI] | minus base [paired CI] | clears |
|---|---|---|---|---|
| A | 6/80 | 7.5% [2.5, 13.8] | +6.7 pp [+1.7, +13.0] | yes |
| B | 1/80 | 1.2% [0.0, 3.8] | +0.6 pp [-0.8, +3.2] | **no** |
| C | 1/80 | 1.2% | +0.6 pp [-0.8, +3.2] | no |
| D | 6/80 | 7.5% | +6.7 pp [+1.7, +13.0] | yes |

Measured, `mc.py foundations`. It fails on B, so Foundations gets no
`must_consider` unless a variant clears the bar.

**Step 2: does a variant clear it?** A variant needs to clear the base rate
on A and B, have a paired precision gain over the shipped list with a CI
above 0, and hold the credible share (100% for the shipped list).
Variants: K of 3, 5, 8, 12, times credible only, relaxed (credible or
`measured` >= 0.7) and no filter.

| list | A: precision; gain vs shipped [CI] | B: precision; minus base [CI]; gain vs shipped [CI] | B credible | fails on |
|---|---|---|---|---|
| top 3, credible | 10.0%; +2.5 [-5.8, +10.8] | 3.3%; +2.7 [-0.8, +9.5]; +2.1 [+0.0, +6.2] | 100% | base rate B, gain A |
| top 5, credible | 8.0%; +0.5 [-3.2, +4.0] | 2.0%; +1.3 [-0.8, +5.5]; +0.8 [+0.0, +2.2] | 100% | base rate B, gain A |
| top 8, relaxed or no filter | 7.5%; +0.0 | 3.8%; +3.1 [-0.6, +6.9]; +2.5 [+0.0, +6.2] | 72% | base rate B, credible share |
| top 12, credible | 5.0%; -2.5 [-4.6, -0.8] | 1.7%; +1.0 [-0.7, +2.8]; +0.4 [-1.2, +2.5] | 100% | all three |
| top 12, relaxed or no filter | 5.0%; -2.5 [-4.6, -0.8] | 5.0%; +4.3 [+1.7, +6.9]; +3.8 [+0.8, +6.7] | 61% | credible share, gain A |

Measured, `mc.py foundations` (gains and differences in percentage points).
No variant clears. On C the top-12 relaxed list reaches 7 of 120 at 57%
credible, again failing the credible share (measured).

**Skeptic findings, followed.**
- B and C mean "almost no traction", a lower bound, not "what production
  sees": `pipeline/traction.py` landed on 2026-12-06 (#701), after every
  replay bundle was built, and the Foundations cache holds 14 `hn_points` on
  7,880 rows and no stars, upvotes or venue acceptance (measured, skeptic). A
  is an upper bound: it uses acceptance found weeks after the build.
- A middle view E (live fields, looked-up traction without `arxiv_accepted`)
  is a **guess**-level stand-in for what `traction.py` sees in a row's two
  pool days. On E the shipped list is 2 of 80, +1.7 pp [-0.9, +5.6] over the
  base rate: it does not clear either (measured, `mc_attack.py`).
- The test has almost no power: 80 listed rows at a 0.66 to 0.77% base rate
  expect 0.5 to 0.6 hits by chance, and a one-sided binomial bar needs 3
  hits (measured, skeptic). One citation decides either way.
- Circularity does not explain A: the Foundations agent saw a
  `must_consider` list in 1 of 10 replay bundles; without it A is +7.6 pp
  [+2.0, +13.2] (measured, `mc_attack.py`).

**Verdict: Foundations gets no `must_consider` (`k: 0`).** The rule puts the
burden on the list, and with build-time traction the list is not more
precise than reading the order from the top. This is a weak result, not
evidence that the list is useless. The bundles built from now on carry real
build-time traction, so round 3 should test the list again on 10 Foundations
bundles built after 2026-12-06; turning it back on is `k: 8`.

## 3c. `must_consider` of the other desks (base-rate check)

Round 2 tested `must_consider` variants on Foundations only; the other desks
were checked against the base-rate bar. Shipped list minus the desk's base
cite rate on kept rows, paired CI:

| desk | shipped list | A | B | C | D |
|---|---|---|---|---|---|
| daily | top 6, credible | +36.0 [+22.0, +48.9] | +37.2 [+24.1, +49.0] | +34.7 [+17.1, +49.1] | +30.0 [+10.8, +46.0] |
| weekly | top 10, credible | +46.6 [+39.2, +55.4] | +45.6 [+36.8, +54.9] | +45.6 [+36.4, +53.7] | +46.6 [+37.3, +55.0] |
| Playbook pre_judge | top 8, no filter | +14.0 [+3.9, +24.0] | +16.5 [+4.3, +26.6] | +14.9 [+4.5, +25.2] | +12.4 [-0.2, +25.0] |
| wiki | top 8, credible | +25.4 [+19.4, +31.4] | +17.6 [+9.6, +27.4] | +17.9 [+9.3, +27.6] | +20.4 [+11.2, +28.7] |

Percentage points, measured: daily and weekly by
`(cd data/quality/desk_benchmark/runs/round2/areas23 && sed 's/for k in (3, 5, 8, 12)/for k in sorted({3, 5, 8, 12, int(ship["k"])})/' mc.py > mc_k.py && $PY mc_k.py daily > mc-daily.txt && $PY mc_k.py weekly > mc-weekly.txt)`
(run for this file: `mc.py` lists only K 3, 5, 8, 12, so the copy adds the
shipped K); Playbook and wiki by `mc.py playbook --pre-judge` and
`mc.py wiki`. Every list clears on A and B. Playbook pre_judge D is marginal;
pre_judge bundles carry no judge score in C and D, a state production no
longer has. With the bundles where the agent saw a list dropped, wiki stays
at A +24.9 [+18.1, +30.3], B +15.3 [+8.5, +25.6], daily A +24.6 [+14.7,
+34.7], Playbook pre_judge A +14.0 [+3.9, +24.0] (measured, `mc_attack.py`).

**Verdict: the four lists stay.** Two observations for round 3, not ship
candidates (they come from 15 variants per desk and were not round 2's
tested set): daily top 3 credible gains +11.0 pp [+0.3, +24.0] on A but +9.8
[-2.1, +23.3] on B; weekly top 5 credible gains +12.0 [+6.0, +18.0] on C but
+3.0 [-5.0, +11.0] on A (measured, `mc_k.py`).

## 4. Credibility of `search` and `launch` rows

Commands (`S=data/quality/desk_benchmark/runs/round2/area45`):
`(cd $S && $PY roles.py && $PY report_roles.py && $PY report_replay.py && $PY search_extra.py)`;
Brief: `$PY $S/feed/feed_rank_variant.py <$S/feed/reader_rank-<v>.yaml> rank --name a45-<v> --out $S/feed/rank-a45-<v>` and
`$PY scripts/feed_replay.py compare $S/feed/rank-a45-baseline $S/feed/rank-a45-<v> --period before_split|from_split|all`
(output in `$S/feed/compare.txt`). Skeptic: `(cd data/quality/desk_benchmark/runs/round2/attack && $PY unmatched.py)`.

What the roles are. `search` is the three Google News RSS queries
(`config/editorial.yaml` `source_roles.search`). All 1,081 search rows in the
bundles have a news.google.com URL (measured, `roles.py`), so no traction
can match and no URL is on a known publisher's site: "require a vouch" means
"never credible". `launch` is Skill Radar's `skill_radar_launches`, flagged at
150 stars or more (`config/skills.yaml`), above the 100-star vouch threshold,
so with looked-up traction all 172 launch rows are credible (measured).

Cite rates by role, data set A, cited of bundle rows (measured,
`report_roles.py`):

| desk | first_party | practitioner | search | launch | open route, vouched | open route, unvouched |
|---|---|---|---|---|---|---|
| daily | 31/47 66.0% | 25/51 49.0% | 10/45 22.2% | 12/72 16.7% | 17/53 32.1% | 38/173 22.0% |
| weekly | 126/485 26.0% | 62/307 20.2% | 37/401 9.2% | 0/41 0% | 52/249 20.9% | 83/757 11.0% |
| Playbook | 11/436 2.5% | 10/287 3.5% | 0/441 0% | none | 11/402 2.7% | 30/1331 2.3% |
| Foundations | 4/832 0.5% | 0/466 0% | 0/132 0% | 0/6 | 9/1483 0.6% | 24/4946 0.5% |
| wiki | 15/331 4.5% | 9/257 3.5% | 0/62 0% | 0/53 0% | 30/695 4.3% | 111/2172 5.1% |

The low search rate is not a URL-matching artifact: every citation on every
desk matches a bundle row, and only 4 uncited Google News rows have a cited
sibling with the same normalized title (measured, `unmatched.py`).

The credibility rule (all three must hold): the rows that stop being
credible are cited less often than the rows still credible, CI excluding 0;
no desk order loses AUC (paired CI not below 0); the Brief replay passes its
four ship gates.

### 4a. `search` needs a vouch

Test 1, stop-credible minus still-credible cite rate on kept rows,
percentage points (measured, `report_replay.py`):

| | daily | weekly | Playbook | Foundations | wiki |
|---|---|---|---|---|---|
| A | -17.5 [-34.9, -0.8] | -13.6 [-21.7, -7.8] | -2.7 [-4.0, -1.6] | -0.8 [-1.35, -0.38] | -5.1 [-6.7, -4.0] |
| B | -19.3 [-38.4, -2.8] | -15.4 [-24.3, -9.3] | -3.0 [-4.5, -1.7] | **-0.8 [-1.95, 0.000]** | -5.7 [-7.5, -4.4] |
| C | -19.3 [-38.4, -2.8] | -15.3 [-24.1, -9.3] | -2.7 [-3.9, -1.6] | **-0.8 [-2.02, 0.000]** | -5.7 [-7.6, -4.4] |
| D | -17.1 [-34.6, -0.5] | -13.5 [-21.5, -7.7] | -2.4 [-3.6, -1.5] | -0.8 [-1.36, -0.37] | -5.1 [-6.8, -4.0] |

18 of 20 cells exclude 0. Foundations B and C reach 0 at the upper bound: 16
to 22 search rows after the gate, none cited, on a 0.8% base rate, so the
test cannot reach significance there at any effect size (measured,
`report_replay.py`; power reading inferred). Read literally, the CI does not
exclude 0.

Test 2, desk orders: no paired AUC CI is below 0 on any desk in any data
set; Playbook pre_judge gains (A +0.005 [+0.003, +0.007], C +0.022 [+0.010,
+0.035]); no citation is lost (measured, `report_replay.py`). Passes.

Test 3, the Brief (`feed_replay.py rank` and `compare`, silver labels, 10
days 2026-11-28..12-07; measured, `compare.txt`):

| period | gate 1: pooled recall@12 higher | gate 2: equal or higher on 2/3 of days | gate 3: no unexpected removals | gate 4: top-10 Jaccard >= 0.80 |
|---|---|---|---|---|
| before_split (default) | **no**: 0.25 = 0.25 | yes 5/5 | yes | **no**: 0.7914 |
| from_split | yes: 0.3176 to 0.3294 | yes 5/5 | yes | no: 0.7914 |
| all | yes: 0.2886 to 0.2953 | yes 10/10 | yes | no: 0.7914 |

The change moves 1 top-12 seat in 10 days (2026-12-04: an uncited Qwen
search card out, a labelled story in). Gate 4 fails for the baseline too:
the baseline's own top-10 Jaccard on this window is 0.791 (measured), so no
change can pass gate 4 here.

**Verdict: stays as shipped.** It fails test 3 (gates 1 and 4 on the default
period) and, read literally, test 1 on Foundations B and C. **Owner
question:** if gate 4 should read "no worse than the baseline" and gate 1
"no lower", search passes all four Brief gates (0.7914 against 0.791; 0.25 =
0.25), and the Foundations cell is then the only literal failure, one the
data cannot decide. That is a change to the Brief's ship gates, not to this
round, and it needs its own decision.

### 4b. `launch` needs a vouch

- Looked-up traction (A, D): no row changes on any desk; identical to the
  shipped order (measured, `report_replay.py`).
- Build-time traction (B, C): test 1 fails on daily, -34.5 pp [-43.6, +4.7];
  the Brief fails gates 1 and 2 from the split (0.3176 to 0.2824; 2 of 5
  days), with 8 top-12 seats changed and 4 labelled launch stories demoted
  (measured, `report_replay.py`, `compare.txt`).

**Skeptic finding, followed.** The build-time failure measures the traction
store, not launch quality: the bundles predate `traction.py`, and in
production `traction.py` stamps the 150+ stars on a launch card at its first
hourly refresh. The Brief replay has no traction at all, so its result is
pessimistic (inferred).

**Verdict: stays as shipped.** With real traction the change does nothing;
without it, it fails.

## 5. Duplicate titles

Commands: `(cd data/quality/desk_benchmark/runs/round2/area45 && $PY dupes.py && $PY dupes_cases.py weekly wiki daily)`.

Collapse rule tried: rows with the same normalized title (NFKC, casefold,
punctuation removed) become one row per bundle, keeping the credible row,
then the higher shipped-order score, then the earlier row; after the gate
and HN floor (`post`) or before the gate by judge score (`pre`).

| desk | sets / rows removed (A, post) | lost of cited, A/B/C/D (post; pre) | dAUC range over data sets |
|---|---|---|---|
| daily | 2 / 2 | 0/0/0/0; 0/0/0/0 of 135 | +0.003 to +0.004 |
| weekly | 18 / 21 | **3/3/2/2; 3/3/1/1 of 369** | -0.001 to +0.001 |
| Playbook pre_judge | 7 / 9 | 0 of 34 | -0.001 to -0.002, CI below 0 (C -0.002 [-0.003, -0.001]) |
| Foundations | 14 / 14 | 0 of 37 | 0.000 to +0.001 |
| wiki | 4 / 4 | **2/2/1/1; 2/2/1/1 of 165** | -0.001 to 0.000 |

Measured, `dupes.py`. The lost citations include Anthropic's own "Redesigning
source control at Anthropic" post, collapsed into Simon Willison's post of
the same title (different articles), and a github.blog against blog.github.com
pair where the agent cited the other URL (measured, `dupes_cases.py`).

**Rule walk-through.** "Duplicate collapse ships when it loses no citation."
The plan lists it as one change; it loses citations on weekly and wiki in
every data set. A per-desk reading would allow daily, Playbook and
Foundations, but there it gains at most +0.004 AUC with CIs touching 0, and
on Playbook pre_judge it loses AUC with a CI below 0.

**Verdict: stays as shipped.** A retry needs URL aliases on the kept row and
a first-party-over-practitioner tie-break (see "Round 3").

## Implementation spec

Two changes, in two pull requests (A is code and docs; B adds a script, then
the owner runs it and commits data). Neither changes any other desk, order,
gate, floor, credibility rule or the Brief.

### A. Foundations gets no `must_consider`

**Config.** `config/decks.yaml` `desk_order.desks.foundations.must_consider`
becomes

```yaml
      # k 0: no list (round 2, data/quality/desk_benchmark/decisions-2026-12-08-round2.md).
      must_consider: {k: 0, require_credible: true, exclude_filed: true}
```

Keep `require_credible` and `exclude_filed` as they are, so turning the list
back on is one number (`k: 8`). Add to the block comment above `desk_order`:
`must_consider  ... k 0 gives no list`.

**Code.** None needed: `desk_order.load_config` accepts `k: 0`, and
`desk_order.must_consider` breaks before the first row when
`len(picks) >= int(spec["k"])` is `0 >= 0`, returning `[]`.
`build_foundations_input.py` keeps writing `"must_consider": must_consider`,
so the bundle carries `"must_consider": []` (the key stays, always a list).
`scripts/desk_replay.py` reads `k` from the config (`production_variant`,
`pick_must_consider`) and reports `mc_size` 0 and precision `None`.

**Skill text.** In `.agents/skills/foundations-curator/SKILL.md`, replace the
bullet that starts "Read `must_consider` first: the first 8 credible rows..."
(line 114) with exactly:

```
- `must_consider` is always empty on this desk. Read `candidate_stories` from the top.
```

No other line in that skill names `must_consider`. The routine prompt
`.agents/routines/foundations-curator-weekly/prompt.md` does not mention it;
leave it unchanged.

**Tests.**
- `tests/test_desk_order.py` `ConfigTest.test_the_loaded_values_are_the_settled_decisions`:
  the Foundations tuple's last element becomes `(0, True, True)`; the comment
  names both decision files.
- `tests/test_desk_order.py`, new unit test: `desk_order.must_consider(rows,
  values, {"k": 0, "require_credible": False, "exclude_filed": False}, 0.6)`
  returns `[]` for rows that the same call with `k: 8` lists (proves the
  break, not an empty input). The existing `exclude_filed` unit test (around
  line 279) keeps covering "skips a cited story".
- `tests/test_desk_order.py` `SkillTextTest.test_every_desk_skill_describes_the_desk_order`:
  require "Read `must_consider` first" for every desk skill except
  `foundations-curator`; for `foundations-curator` assert the text contains
  "`must_consider` is always empty on this desk" and does not contain
  "Read `must_consider` first". Keep "desk order" and "`credible`" required
  for all five.
- `tests/test_desk_order_wiring.py`: replace
  `test_must_consider_skips_a_cited_story` with
  `test_foundations_must_consider_is_empty`: the built bundle has
  `bundle["must_consider"] == []`, and the cited story still carries
  `cited_in == ["evals"]` and is still in `candidate_stories`.
- `tests/test_desk_replay.py`, new test: a Foundations fixture pair replayed
  with `--variant production` (the config's `k: 0`) gives `mc_size` 0 and
  `mc_precision` `None` without an error, and `check` on a bundle whose
  `must_consider` is `[]` reports `must_consider_matches` true.

**Docs.**
- `docs/product-specs/desk-order.md`: the Foundations row of the table says
  "none (`k: 0`)" under `must_consider`; section 5 adds "A desk with `k: 0`
  gets no list (Foundations, round 2)"; the "Changing it" paragraph names
  this file next to the round 1 file.
- `docs/generated/db-schema.md`, `data/foundations/input/`: "`must_consider`
  (always `[]`)".
- `docs/design-docs/decision-log.md`: one new entry at the top for round 2
  (date, decision: Foundations `k: 0` and the desk-fit backfill; every other
  tested change stays, with one line each; rationale: the base-rate bar on
  A and B; weak spots: one citation decides, B is a lower bound on
  traction; impact: the files above; rollback: `k: 8`). Land it alone or
  rebased last (several open PRs prepend to this file).
- `docs/exec-plans/active/2026-12-08-editor-desk-jev.md`: under "Round 2",
  a "Results" paragraph with the verdict table's outcome and a link here.
- `AGENTS.md` needs no change (it describes `must_consider` generically).

**Validation.** Delete `data/served/`, run
`/Users/danu/myhome/repos/ai-sota-feed-bot/.venv/bin/python -m unittest discover -s tests -p 'test_*.py'`,
then rebuild one Foundations bundle
(`.agents/skills/foundations-curator/scripts/build_foundations_input.py`, into
a scratch path or reverted afterwards) and run
`scripts/desk_replay.py check` on it: every check passes and
`must_consider` is `[]`.

### B. One-off desk-fit backfill

**Goal.** Stamp production desk fit (`config/desk_fit.yaml`, `desk-fit-v1`,
the Playbook and Foundations questions) onto every gate-scored row of the
retained judged pool days the hourly bot no longer writes, so the next
Playbook and Foundations bundles read full coverage. Local, run once by the
owner, resumable, bounded by `--max-usd`.

**Hard rules.**
1. Never write `data/processed/desk_fit.json` (`desk_fit.STORE_PATH`): the
   hourly run rewrites it every hour. The script keeps its answers in its own
   store and raises before any call if that store's resolved path equals
   `desk_fit.STORE_PATH`.
2. Write only pool files `data/quality/pool/<day>.json` with
   `today-13 <= day <= today-1` (UTC, checked again right before each file
   is written). Today's file is the bot's; the file at today-14 is the next
   prune's. The default range is `today-12 .. today-1`, one day of slack in
   case the run or the push crosses 00:00 UTC.
3. Change only the `desk_fit` field of rows that have a `judge_score` and no
   `desk_fit` whose `version` equals the current `desk_fit.yaml` version. A
   row the hourly pass already answered keeps its answer. Leave every other
   field and the file's top-level keys (`updated_at`, `runs`, `item_count`,
   `date`, `schema_version`) unchanged.
4. Send exactly the production request: `desk_fit.apply` with
   `desk_fit.request_config(judge_cfg, reader_cfg, fit_cfg)`, over items
   built by the trial's evidence path (below).

**New file `scripts/desk_fit_backfill.py`.**

```
python scripts/desk_fit_backfill.py estimate [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--name NAME]
python scripts/desk_fit_backfill.py run --max-usd USD [--since ...] [--until ...] [--name NAME]
                                        [--workers 8] [--provider openrouter|fixture] [--no-fetch]
```

- `--max-usd` is `required=True` on `run`. `--name` defaults to the run's
  start date; local state lives in `data/quality/desk_fit_backfill/<name>/`
  (add `data/quality/desk_fit_backfill/` to `.gitignore`): `cache/evidence.json`
  (the trial layout, written by `gather_evidence`), `store.json`, `log.jsonl`.
- `--since`/`--until` default to today-12 and today-1 (UTC). Exit 2 with a
  message when `since < today-13` or `until > today-1`.
- `estimate` makes no network call: it prints the rows, unique items,
  items already answered in the backfill store, items already stamped, and a
  low and high cost range the way `desk_jev_trial.estimate_lines` does
  (`desk_jev_trial.request_usd` over each item's payload, own text and padded
  to `content_fetch.max_chars`).

`run` steps, in order:
1. **Rows.** Read the pool files in range with `judged_pool._read`. Collect
   rows with `judge_score` not None and no current-version `desk_fit`, keyed
   by `judged_pool.item_key`; one item per key across days.
2. **Items, the trial's evidence path** (import `scripts/desk_jev_trial.py`
   as a module; `sys.path.insert(0, str(ROOT / "scripts"))`):
   - `desk_jev_trial.raw_items({key: row["published"]}, days)` with `days`
     every date from `since - 7` to `until`, to find the raw item the
     collector stored (working tree first, then git history).
   - `desk_jev_trial.make_row(article, raw, clip, roles)` with `article` =
     the pool row's `url`, `title`, `source`, `type`, `published`, `summary`;
     `clip` = `judge.load_judge_config()["openrouter"]["state_chars"]`
     (default 6000); `roles = editorial.load_config()`. Without a raw item
     `make_row` uses the pool `summary`.
   - Set `item["judge_score"] = row["judge_score"]` (the pass asks only
     gate-scored items). Never copy the pool row's `excerpt`: it is a 400
     character display cut, and `judgment_store.evidence_chars` and the
     judge state read `excerpt` first.
   - Evidence: `desk_jev_trial.gather_evidence(trial, rows, judge_cfg)` with
     `trial = desk_jev_trial.Trial(<state dir>, total_rows=len(rows))` so
     fetched text is saved in `<state dir>/cache/evidence.json` after each batch
     (`content_fetch.build_paragraph_map` with `config/judge.yaml`
     `content_fetch`). `--no-fetch` uses `desk_jev_trial.offline_evidence`.
   - `item = desk_jev_trial.judge_item(row, evidence[key])`. Skip items whose
     evidence record has `sufficient: false` (the gate's evidence floor,
     `editorial_judge.has_sufficient_evidence`); count them as `thin`.
3. **Ask.** `judge_cfg = copy.deepcopy(judge.load_judge_config())`, then set
   `judge_cfg["desk_fit"]["store"] = {"path": "<state dir>/store.json",
   "ttl_days": 30, "max_entries": 50000}`, `time_budget_seconds: 600`,
   `max_workers: --workers`. `request_cfg = desk_fit.request_config(judge_cfg,
   reader_rank.load_config(), desk_fit.load_config())`. Pending items are
   those with no usable entry in the backfill store
   (`judgment_store.judgment_key(item, request_cfg)`, `get_entry`,
   `desk_fit.clean`). In batches of up to 200 pending items: reserve
   `est(item) * (1 + request_max_retries)` per item, where `est` is
   `desk_jev_trial.request_usd(judge.build_systemone_payload(item, request_cfg))`;
   shrink the batch to what fits under `--max-usd`, stop with
   `budget_stop=true` when nothing fits. Call
   `desk_fit.apply(batch, judge_cfg=judge_cfg, provider=meter)`, where `meter`
   wraps `judge.OpenRouterSystemOneProvider(request_cfg)` (or a fixture
   provider for `--provider fixture`), passes `configured()` through, and on
   each `score()` adds the response's `raw.usage.cost` (the estimate when
   absent; the estimate for a raised attempt, then re-raises) to the spend.
   `apply` saves answered items to the backfill store
   (`reader_labels.ask_judged`), so a stopped run resumes. Append one JSON
   line per batch to `log.jsonl` (`labelled`, `cached`, `failed`, `skipped`,
   `usd`, `at`).
4. **Stamp.** For each pool file in range: check the range against the
   current UTC date again and skip a file now outside it
   (`desk_fit_backfill_skip day=<d> reason=bot_owned|prune_edge`). For each
   row from step 1 whose item has a store answer, set
   `row["desk_fit"] = {**desk_fit.clean(entry["desk_fit"], fit_cfg), "version": fit_cfg["version"]}`.
   Write the file only when a row changed, with the pool writer:
   rename `judged_pool._atomic_write` to `judged_pool.write_pool_file`, use it
   in `record_run` and here (same `indent=1, sort_keys=True` format, so the
   git diff is the `desk_fit` lines only).
5. **Report.** One line:
   `desk_fit_backfill days=<since>..<until> rows=<n> unique=<u> thin=<t> cached=<c> labelled=<l> failed=<f> skipped=<s> stamped=<k> files=<m> usd=<x> budget_stop=<bool>`,
   then the written files, one per line, and
   `push_before=<next 00:00 UTC>`.

Rerunning `run` is idempotent: answered items come from the backfill store
with no call, stamped rows are skipped, and an unchanged file is not
written.

**The command** (after `git pull --rebase origin main` on `main`, with the
OpenRouter key available the way the desk trial's runbook loads it):

```
zsh -ic 'cd /Users/danu/myhome/repos/ai-sota-feed-bot && .venv/bin/python scripts/desk_fit_backfill.py estimate'
zsh -ic 'cd /Users/danu/myhome/repos/ai-sota-feed-bot && .venv/bin/python scripts/desk_fit_backfill.py run --max-usd 0.30'
git add <the data/quality/pool/<day>.json files the run listed>
git commit -m "chore(data): backfill desk fit for pool days <since>..<until>"
git pull --rebase origin main && git push origin HEAD:main   # before the printed push_before
```

`--max-usd 0.30` covers the inferred $0.22 for 4,220 items at the trial's
3-question rate with margin; production's 2-question request should cost
less (inferred). If the run stops on budget, rerun with the remaining
amount; it resumes. Stage only the listed pool files, never `git add data`.
If the push misses `push_before`, rerun `run` (no calls) and stage only the
files it lists then.

After the push, the hourly pass asks again any backfilled item that shows up
in today's candidate pool, because the hourly store has no entry for it; the
extra cost is small, since most backfilled items are no longer candidates
(inferred).

**Tests (`tests/test_desk_fit_backfill.py`, unittest, `tempfile`,
`unittest.mock.patch`, fixture provider, no network):**
- `run` without `--max-usd` exits through argparse.
- With the clock patched to 2026-12-08T10:00Z: the default range is
  2026-11-26..2026-12-07; `--until 2026-12-08` and `--since 2026-11-24` exit
  2; today's file and the today-14 file are byte-identical after a run.
- A clock moved past 00:00 UTC between ask and stamp skips the file that
  became the prune edge and logs `desk_fit_backfill_skip`.
- `desk_fit.STORE_PATH`, patched to a temp path, does not exist after a run;
  pointing the backfill store at it raises before any provider call.
- Every payload the fixture provider receives equals
  `judge.build_systemone_payload(item, desk_fit.request_config(...))` and asks
  exactly `desk_playbook` and `desk_foundations`.
- Evidence: a pool row with an `excerpt` and a raw item with a longer
  `content_excerpt` sends the raw text cut at `state_chars` and no `excerpt`;
  a row under the evidence floor is neither asked nor stamped.
- Stamping: only gate-scored rows without a current-version `desk_fit`
  change; a row with an hourly `desk_fit` keeps it; every other field and the
  top-level keys are equal before and after; the file is written in the
  `record_run` format.
- Budget: with a fixed fixture cost, a `--max-usd` below three requests'
  worst case asks only what fits, reports `budget_stop=true`, and spends at
  most `--max-usd`.
- Resume: a second run makes zero provider calls and leaves the files
  unchanged.
- `tests/test_judged_pool.py` (or wherever `record_run` is tested) still
  passes after the rename to `write_pool_file`.

**Docs.**
- `docs/how-to/jev-quality-benchmark.md`: a "Desk-fit backfill" section with
  the commands above, the range rule and the "stage only the listed files"
  step.
- `docs/product-specs/desk-order.md` "Desk fit": one sentence that a one-off
  backfill (`scripts/desk_fit_backfill.py`) can stamp past pool days with the
  same request, never writing the hourly store.
- `docs/generated/db-schema.md`, `data/quality/pool/`: `desk_fit` on a past
  day's row may come from the backfill (same request and version).
- `AGENTS.md` `scripts/` list: one entry for `desk_fit_backfill.py`.
- The round 2 decision-log entry of spec A records the backfill's date,
  range, `stamped=` and `usd=` once it has run.

## Round 3 (not in this spec)

- Pre-register a missing-part rule like `impute` and test it on bundles
  built after 2026-12-08.
- Test Foundations `must_consider` again on 10 bundles built after
  2026-12-06, with their own build-time traction.
- Decide whether Brief gate 4 (absolute 0.80) and gate 1 ("higher") read
  "no worse than baseline"; the baseline fails gate 4 on the retained window.
- Harness: `scripts/desk_replay.py run --coverage ramp:<d>|random:<p>:<seed>`
  to mask desk fit from the tracked tool; `scripts/feed_replay.py rank
  --reader-config` instead of the in-process wrapper; traction in the Brief
  replay before any vouch variant is measured there.
- Duplicate collapse, if retried: aliases for removed URLs on the kept row,
  `desk_replay.row_keys` matching through them, and a first-party over
  practitioner tie-break.
