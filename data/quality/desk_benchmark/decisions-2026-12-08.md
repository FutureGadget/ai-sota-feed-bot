# Editor desks: decisions (2026-12-08)

This file settles the editor-desk decisions of
`docs/exec-plans/active/2026-12-08-editor-desk-jev.md`. It has three parts:

1. **Final decisions.** These are the decisions to implement: the rule-based
   pass, corrected where three skeptic reviews (statistics, circularity,
   desk quality) refuted a pick with evidence and the correction follows the
   rule's spirit: relevance up, credibility not down, no in-sample
   overfitting. Each correction is named, and each corrected choice was
   replayed again.
2. **Implementation spec.** What engineers build, precise enough to implement
   without having seen this work.
3. **Rule-based pass.** The rule applied as first read, unchanged, with every
   table it produced. It is kept for the record, and its picks are superseded
   where part 1 says so.

**Number labels.** A number is **measured** by the command named next to it
unless marked **inferred** (derived by reasoning from measured numbers) or
**guess**. CIs are 95% intervals from 1000 seeded bundle resamples (seed 7, the
same draws for every variant; "paired" means one draw set for both orders of a
difference). No number here came from a paid call made for this file: every
live answer is the 2026-12-08 trial (`data/quality/desk_trial/2026-12-08/`).

**Data sets.** Four views of the same 50 bundles (10 per desk):

| name | judge fields | traction | what it stands for |
|---|---|---|---|
| A, live + lookup | live trial answers | the stores at the pair's commit, merged with the 2026-12-08 lookup | the plan's measure |
| B, live + build-time | live trial answers | the stores at the pair's commit only | what a production build sees for new rows |
| stored + build-time | the bundle's own judge fields (reader labels and desk fit from the trial) | the stores at the pair's commit | what production reads for old rows |
| production fields | the bundle's own fields, no trial overlay | the stores at the pair's commit | production today, no desk fit |

## Final decisions

| desk | gate | HN floor | order | must_consider | desk fit | changed from the rule-based pass |
|---|---|---|---|---|---|---|
| daily | none (and no `drop` verdict filter) | 10 points at 12 h, exempt `judge_score` >= 0.80 | judge + reader (vouch 0.5), no credibility factor | top 6, credible only | no | order loses the 0.5 factor |
| weekly | exclude `release_note` (and no `drop` verdict filter) | off | judge + reader (vouch 0.5), no credibility factor | top 10, credible only | no | order loses the 0.75 factor; HN floor off instead of exempt >= 0.10; must_consider now credible only |
| Playbook | drop verdict `drop` (releases exempt); exclude `business_policy`, `off_topic`; no floor | off | judge + desk fit + newest, credibility 0.75 | top 8 | **yes** | floor 0.05 dropped (no-op); order decided on the unbiased slice; HN floor off |
| Foundations | exclude `frontier_product`, `business_policy`; floor 0.65; no release exemption | 10 points at 12 h, exempt known publisher or `judge_score` >= 0.85 | judge + desk fit + newest, credibility 0.75 | top 8, credible only, not already cited | **yes** | floor 0.70 to 0.65; order judge+newest cred0.5 to judge+fit+newest cred0.75; HN exemption added |
| wiki | one row per story; filed stories out; exclude `release_note`, `business_policy`, `off_topic`; no floor | 10 points at 12 h, exempt `judge_score` >= 0.50 | judge + newest, credibility 0.9 | top 8, credible only | no | floor 0.50 dropped, `release_note` added; HN exemption added |

`pipeline/deck_importance.py` and `config/importance.yaml` are deleted: no
desk uses importance (rule 5). The Playbook and Foundations desk-fit question
ships (rule 4), the wiki one does not.

### How the rule was read

Each item below names the review that raised it. The plan's rule text is
unchanged. These are readings of the places where it is ambiguous, and the
owner should confirm them (see "For the owner" below).

1. **Gates lose no citation on both the live and the stored judge fields**
   (statistics, quality). Production reads the stored fields for old rows and
   a fresh judge for new ones. A re-judge moves 5 to 11% of rows by more than
   0.1 (measured, rule-based pass item 6), and the wiki floor 0.50 lost 3 of
   165 citations on stored fields. The strictest gate that loses nothing on
   both field sets is taken, then the floor steps down one notch. A floor
   that removes no row beyond the rest of the gate in either field set is not
   shipped. The rule-based pass already read daily's 0.05 floor that way,
   and the same reading now drops the Playbook and wiki 0.05 floors.
   `gate_both.py`.
2. **Credibility is a floor in the order step, not a maximand** (all three
   reviews). A credibility factor multiplies the score by the same flag the
   top-30 credible share counts. "Take the highest credible share" therefore
   always took the strongest factor among the ties, whatever its relevance:
   the 0.5 and 0.75 factors reach 96 to 100% on every desk by construction
   (measured, rule-based pass tables). The settled step keeps tied candidates
   whose credible share is at least the current order's, then takes the
   highest AUC, then the fewest parts. This is exactly the rule's spirit
   (relevance up, credibility not down). It is still a change to step 2's
   wording made after the results were seen, so the owner must confirm it.
3. **The credibility floor holds with both build-time and looked-up traction**
   (circularity, statistics, quality). The plan measures credibility with the
   2026-12-08 lookup, but a production build only has the traction its stores
   hold. Without the lookup, the rule-based picks change on 4 of 5 desks
   (measured by the reviews). The rows the lookup turns credible are cited no
   more often than rows that stay not credible: daily 1/15 against 38/173,
   wiki 15/364 against 111/1,630 (measured by the circularity review). So the
   lookup changes credibility, not relevance. A pick must keep the current
   credible share in A and in B. Relevance is read on A.
4. **The Playbook order is decided on its unbiased `pre_judge` slice**
   (circularity, statistics). From 2026-10-25 the Playbook agent was told to
   use the judge fields as a relevance hint. Stored minus live judge on the
   same Playbook rows is +0.021 [+0.007, +0.035], so the agent leaned on the
   field it saw (measured, circularity review). Judge AUC is 0.871 on the
   steered slice against 0.742 on the unbiased one. The reader score contains
   `judge_score`, so judge+reader combos count the steered judge twice. The
   plan names this slice for gates only. Using it for the order follows the
   plan's own reason for having it.
5. **Ties stay marginal CI overlap, as written.** The statistics review's paired
   reading would make the wiki pick judge+newest with no factor. That drops
   the top-30 credible share to 47% (A) and 33% (B), against 56% and 45% for
   the current order. So the written reading also keeps credibility.
6. **Candidates stay the strict reading** (credibility factors on the
   combinations only). The broad reading changes only weekly, to `judge
   cred0.75` at AUC 0.793 against 0.792 (measured, inline over
   `orders-lookup` and `orders-build`).
7. **The HN floor follows the gate's no-loss rule on all five desks.** The
   rule-based pass treated the floor as daily and weekly only. But
   `deck_bundle.floor_hn` applies the default 10 points at 12 h to the
   Playbook, Foundations and wiki builders since 2026-12-03, and there it
   loses citations: wiki 27 of 165 in every data set, Playbook 4 to 21 of 65,
   Foundations 1 to 2 of 37 (measured, `hn_settled.py`). The settled reading:
   take the exemption that loses nothing in all four data sets (build-time or
   looked-up points, crossed with live or stored judge fields), then lower the
   judge bar one 0.05 notch. A desk where every exemption loses something gets
   no floor.
8. **must_consider uses the same credibility floor, in A and in B.** The step
   takes the highest precision and then the fewest filters. On Foundations,
   with and without "not already cited", precision ties, so "not already
   cited" wins: the skill tells the agent to skip a story that a concept
   already cites, so listing one is wasted.

Skeptic corrections **not** applied:

- **Daily must_consider without the credibility filter** (statistics). Both
  lists have the same precision (69% against 73%, CIs overlapping), and the
  plain list falls under today's credible share (63% A, 60% B against 80%).
  The rule gives the filtered list.
- **Wiki must_consider without the credibility filter** (statistics, quality).
  Precision would rise from 31% to 40% (A), but the credible share would fall
  from 100% to 80% (A) and 66% (B). Today's 21 entries are 100% credible,
  with a 95% lower bound near 86% (inferred, rule of three). Dropping the
  filter lowers credibility, so it fails the rule's spirit.
- **Keep the current Foundations order** (quality). The argument rested on the
  newest bundle (12-04). The agent that built it was told on 2026-12-03 to
  read the importance rank, and its bundle order scores 0.979 (measured,
  circularity review), so that bundle is self-fulfilling for today's order.
  Over 10 bundles the settled pick is chosen in 10 of 10 leave-one-out
  folds.
- **Weekly HN exemption at judge >= 0.10** (quality and statistics asked to
  remove it). This one is applied: under reading 7, no exemption loses
  nothing in all four data sets, so weekly gets no floor.
- **`search` counted as credible** (quality). The plan defines credible by the
  site's vouch rule, which this file does not change. Flagged below.
- **Exact-title duplicates in the top 30** (quality). Outside the rule.
  Flagged below.

### Evidence for the final picks

Commands are in "Commands (settlement)" below. Every number in this
subsection is measured.

**Gates and HN floors** (`gate_both.py`, `hn_settled.py`):

| desk | gate rows removed, live / stored | cited lost, live / stored | next notch | HN floor rows removed (build-time; lookup) | HN cited lost, all four sets | HN with no exemption: removed / lost |
|---|---|---|---|---|---|---|
| daily | 0 / 0 of 443 | 0 / 0 of 135 | floor 0.15 loses 1 (live) | 34 to 37 (7.7 to 8.4%); 33 to 36 | 0 | 51 to 52 / 4 |
| weekly | 5 / 3 of 2,253 (0.2%) | 0 / 0 of 369 | floor 0.05 loses 5 (live) | off | n/a | 77 / 4 (build-time), 817 / 103 (lookup) |
| Playbook | 407 / 14 of 3,214 (12.7% live); `pre_judge` 331 of 1,290 | 0 / 0 of 65; `pre_judge` 0 of 34 | floor 0.15 loses 2 (live) | off | n/a | 98 / 4 (build-time), 664 to 687 / 21 (lookup) |
| Foundations | 2,209 / 2,153 of 7,880 (28.0% live) | 0 / 0 of 37 | 0.70 loses 0; 0.75 loses 1 (stored) | 99 to 117 (1.3 to 1.5%); 840 to 891 (10.7 to 11.3%) | 0 | 214 to 216 / 1 (build-time), 1,863 to 1,877 / 2 (lookup) |
| wiki | 713 / 720 of 3,576 (19.9% live; 689 filed) | 0 / 0 of 165 | floors up to 0.10 remove nothing more; 0.15 loses 1 (stored) | 21 to 25 (0.6 to 0.7%); 34 to 36 (1.0%) | 0 | 494 to 639 / 27 |

On weekly the rule picks no `drop` verdict filter, and that changes
production. The bundle builder has removed known drops since 2026-10-25. On
W40 to W43, which were built before that, the live judge marks 47 to 56 rows
per bundle `drop`, and 16 of their 158 citations are among them (measured,
`gates-live` grid, `g-nocat-vdrop-relex-nofloor`). Turning the filter off
adds about 50 rows to a weekly bundle (inferred from those four bundles). On
daily the `drop` filter removed 0 rows in all 10 bundles on both field sets,
so dropping it changes nothing measured.

**Orders** (`order_settled.py orders-lookup orders-build`, `paired.py`;
Playbook on `pre_judge`):

| desk | pick | AUC A [CI] | R@30 A | cited median rank A | top-30 credible A / B (current A / B) | paired vs current, A: AUC; R@30; credible | leave-one-out |
|---|---|---|---|---|---|---|---|
| daily | judge+reader-v0.5 | 0.782 [0.747, 0.809] | 88% | 11 | 59% / 56% (57% / 53%) | +0.189 [+0.121, +0.248]; +13.3 pp [+6.2, +20.5]; +2.4 pp [-3.7, +8.1] | folds pick the same family (6 of 10 exactly, 4 with a factor of 0.75 or 0.9); held-out AUC 0.766, R@30 88% |
| weekly | judge+reader-v0.5 | 0.792 [0.757, 0.821] | 42% | 40 | 84% / 78% (61% / 56%) | +0.215 [+0.186, +0.244]; +26.0 pp [+21.2, +30.8]; +22.7 pp [+13.7, +32.3] | 6 of 10 exactly, 4 with factor 0.9; held-out AUC 0.786 |
| Playbook (`pre_judge`, 5 bundles, 34 cited) | judge+fit+newest cred0.75 | 0.835 [0.810, 0.867] | 53% | 25.5 | 87% / 71% (75% / 67%) | +0.211 [+0.130, +0.270]; +29.4 pp [+15.6, +41.2]; +12.7 pp [+8.0, +17.3] | 5 of 5 |
| Playbook, all 10 bundles | same | 0.804 [0.762, 0.843] | 40% | 43 | 84% / 62% (70% / 61%) | +0.227 [+0.161, +0.288]; +27.7 pp [+16.4, +37.5]; +14.3 pp [+9.0, +19.7] | |
| Foundations | judge+fit+newest cred0.75 | 0.869 [0.782, 0.940] | 32% (B 54%) | 44 | 86% / 38% (44% / 34%) | +0.140 [-0.051, +0.302]; +13.5 pp [-21.6, +51.4]; +42.3 pp [+30.0, +52.3] | 10 of 10 |
| wiki | judge+newest cred0.9 | 0.905 [0.885, 0.922] | 56% | 25 | 62% / 46% (56% / 45%) | +0.345 [+0.310, +0.405]; +36.4 pp [+23.9, +49.0]; +5.3 pp [-6.3, +15.3] | 10 of 10 |

The Playbook all-bundle row comes from `final-live-lookup`, with ties
broken newest first. In B the Foundations pick beats the current order by
AUC +0.156 [-0.026, +0.309] and R@30 +35.1 pp [0.0, +67.5] (paired).

The leave-one-out runs the whole settled rule on 9 bundles and scores the
held-out one, over 10 folds (Playbook: 5 folds within its slice). The
statistics review found that the rule-based pass did worse out of sample than
its simplest candidate on Playbook and Foundations. The settled rule does
not: on every desk the folds keep the same order family.

**Playbook launch share.** The quality review found that the rule-based
Playbook pick filled 37% of the top 30 with `frontier_product` launches. The
settled pick fills 14% (43 of 300), against 19% for the current order. Its
must_consider lists hold 16% launches (13 of 80), against 49% (39 of 80)
before. Measured by `mix.py playbook`. Citations are 3% launches (2 of 65).

**must_consider** (`mc-lookup`, `mc-build`, on the settled orders):

| desk | pick | precision A [CI] | cited / listed A | precision B | credible A / B | today's list (precision, credible) | the other candidates |
|---|---|---|---|---|---|---|---|
| daily | top 6, credible only | 69% [54%, 84%] | 40/58 | 70% | 100% / 100% | 8/10, 80% | plain top 6: 73%, but 63% / 60% credible |
| weekly | top 10, credible only | 63% [55%, 74%] | 63/100 | 62% | 100% / 100% | 3/3, 100% (one bundle) | plain: 61%, 95% / 90% credible |
| Playbook | top 8 | 14% [6%, 24%] | 11/80 | 12% | 100% / 94% | none shipped, no bar | credible only: same precision |
| Foundations | top 8, credible only, not already cited | 8% [2%, 14%] | 6/80 | 1% (1/80) | 100% / 100% | 1/3, 100% (one bundle) | plain: 8% (A), 4% (B) at 75% credible in B |
| wiki | top 8, credible only | 31% [25%, 38%] | 25/80 | 23% | 100% / 100% | 3/21, 100% | plain: 40% (A), 36% (B) at 80% / 66% credible |

The cited share of all rows is 30.5% for daily, 16.4% for weekly, 2.0% for
Playbook, 0.47% for Foundations and 4.6% for the wiki (measured, prior
offline review). Against those base rates, Playbook's list is about 7 times
the base rate and Foundations' 17 times (A), but only 3 times in B (inferred,
the ratio of the measured shares).

**The settled spec replayed end to end** (`variants/final.yaml`: gate, HN
floor, order with ties newest first, must_consider). `final-current-order`
uses the same gate and floor with the bundle's own order and the shipped
must_consider. Lost counts citations removed by the gate and the floor
together.

| desk | data set | rows removed | lost | AUC [CI] | R@30 | top-30 credible | must_consider | current order on the same rows: AUC, R@30, credible |
|---|---|---|---|---|---|---|---|---|
| daily | A | 33 (7.4%) | 0/135 | 0.774 [0.727, 0.807] | 89% | 61% | 40/58, 100% credible | 0.569, 76%, 59% |
| daily | B | 34 | 0 | 0.779 | 89% | 58% | 40/57 | 0.569, 76%, 56% |
| daily | stored + build-time | 37 | 0 | 0.757 | 87% | 57% | 36/53 | 0.566, 76%, 55% |
| daily | production fields | 37 | 0 | 0.710 [0.650, 0.750] | 87% | 56% | 36/53 | 0.566, 76%, 55% |
| weekly | A | 5 | 0/369 | 0.792 [0.757, 0.821] | 42% | 84% | 63/100 | 0.577, 16%, 61% |
| weekly | B | 5 | 0 | 0.797 | 41% | 78% | 62/100 | 0.577, 16%, 56% |
| weekly | stored + build-time | 3 | 0 | 0.786 | 41% | 82% | 62/100 | 0.577, 16%, 56% |
| weekly | production fields | 3 | 0 | 0.819 [0.733, 0.885] | 32% | 52% | 38/61 | 0.577, 16%, 56% |
| Playbook | A | 407 (12.7%) | 0/65 | 0.804 [0.762, 0.843] | 40% | 84% | 11/80 | 0.577, 12%, 70% |
| Playbook | B | 407 | 0 | 0.827 | 42% | 62% | 10/80 | 0.577, 12%, 61% |
| Playbook | stored + build-time | 14 | 0 | 0.821 | 37% | 70% | 11/80 | 0.585, 6%, 65% |
| Playbook | production fields (no desk fit) | 14 | 0 | 0.713 [0.629, 0.788] | 22% | 85% | 4/80 | 0.585, 6%, 65% |
| Foundations | A | 3,049 (38.7%) | 0/37 | 0.853 [0.747, 0.937] | 35% | 81% | 6/80 | 0.732, 30%, 48% |
| Foundations | B | 2,308 (29.3%) | 0 | 0.882 | 54% | 38% | 1/80 | 0.730, 22%, 36% |
| Foundations | stored + build-time | 2,270 | 0 | 0.885 | 57% | 33% | 1/80 | 0.732, 22%, 35% |
| Foundations | production fields (no desk fit) | 2,270 | 0 | 0.846 [0.798, 0.897] | 30% | 58% | 2/80 | 0.732, 22%, 35% |
| wiki | A | 747 (20.9%) | 0/165 | 0.904 [0.884, 0.920] | 56% | 62% | 25/80 | 0.558, 19%, 56% |
| wiki | B | 734 | 0 | 0.907 | 56% | 46% | 18/77 | 0.559, 19%, 45% |
| wiki | stored + build-time | 745 | 0 | 0.905 | 61% | 40% | 18/76 | 0.559, 19%, 45% |
| wiki | production fields | 745 | 0 | 0.905 [0.879, 0.931] | 61% | 40% | 18/76 | 0.559, 19%, 45% |

The newest 3 bundles per desk with production fields (`final-prod-last3`),
final against the current order:

| desk | AUC | R@30 | top-30 credible |
|---|---|---|---|
| daily | 0.765 against 0.669 | 82% against 77% | 76% against 72% |
| weekly | 0.757 against 0.581 | 40% against 17% | 50% against 57% |
| Playbook (no desk fit) | 0.750 against 0.505 | 26% against 0% | 64% against 61% |
| Foundations (no desk fit) | 0.849 against 0.859 | 40% against 50% | 64% against 57% |
| wiki | 0.895 against 0.589 | 46% against 18% | 53% against 81% |

Production fields carry no desk fit, so there the Playbook and Foundations
orders run as judge+newest with the factor. They still beat today's order on
Playbook over 10 bundles (0.713 against 0.585).

### Weak spots (read before implementing)

1. **Foundations must_consider is near noise in production.** Precision is
   8% with the lookup but 1% (1 of 80) with build-time traction, because most
   cited Foundations stories are arXiv papers that are not credible when the
   bundle is built. The rule gives this list, but its bar rests on 3 entries
   from one bundle. Recommendation for the owner: ship it as decided, then
   look again after 4 new bundles (guess on the count). Do not tune it in
   between.
2. **The Foundations order is underpowered.** 37 citations; AUC against the
   current order is +0.140 [-0.051, +0.302], a CI that includes 0. The pick is
   stable (10 of 10 folds) and keeps credibility in both A and B. In
   production, until desk fit coverage builds, it runs as judge+newest
   cred0.75. On the newest 3 bundles that scores 0.849 against 0.859 for
   today's order, which the 12-03 instruction steers.
3. **The Playbook order rests on 5 unbiased bundles** (34 citations), and desk
   fit has 0% production coverage today. The fallback without fit still beats
   the current order (above).
4. **Credibility on the newest 3 bundles moves the other way** for weekly
   (50% against 57%) and wiki (53% against 81%; today's wiki order is the
   importance order, which favours first-party launches). Over 10 bundles
   both keep the current share in A and in B. Three bundles are too few to
   act on (the AUC CIs there span up to 0.4).
5. **`search` and `launch` rows count as credible** under the site's vouch
   rule. Search is the quarantined second-hand lane (for example, 17 DeepSeek
   search duplicates in the current W49 top 20, measured by the quality
   review). Changing the vouch rule is a separate decision for the owner.
6. **Duplicate titles are not collapsed.** The settled orders hold 1
   exact-title duplicate in the Playbook top 30 and 1 in Foundations, over
   all 10 bundles (measured, `mix.py`). This is a possible follow-up, not
   part of this change.
7. **Gate margins rest on single citations.** The Foundations floor 0.70
   loses nothing, and 0.75 loses 1 citation on stored fields (12-04).
   Leave-one-out of the gate step still loses that one citation when 12-04
   is held out (statistics review).

### For the owner

Readings 2 (credibility as a floor), 3 (credibility in both traction
sources), 4 (the Playbook order on the unbiased slice) and 7 (the HN floor on
the knowledge desks) are readings of the fixed rule made after the live
results were seen. Each one follows the rule's stated spirit, and each was
raised independently by at least one skeptic. If the owner rejects reading 2,
the rule-based picks in part 3 stand for the orders. If the owner rejects
reading 4, the Playbook order becomes judge+reader-v1.0 cred0.9 (the
settled rule on all 10 bundles: AUC 0.840, R@30 46%, top-30 credible 76% in A
and 61% in B against 70% and 61%; measured, `order_settled.decide` on the `all` slice). Desk fit
would then not ship for Playbook.

## Implementation spec

### One module, one config block

- **`pipeline/desk_order.py`** replaces both `pipeline/deck_reader.py` (moved
  and generalized) and `pipeline/deck_importance.py` (deleted). Every desk
  builder makes one call:

  ```python
  rank_bundle(desk, articles, start, end, *, pool_dir=None, cfg=None,
              reader_cfg=None, traction_store=None, hn_store=None)
  ```

  It runs these steps in order: stamp, gate, HN floor, order,
  must_consider. It returns `(ordered articles, must_consider, diagnostics)`.
  It reads stores and never the network. It fails open: on any error except
  `ImportError`, it returns the articles newest first with no desk fields,
  `must_consider` `[]`, and the error text in the diagnostics.
- **`config/decks.yaml`** gains `desk_order` and loses `reader_order`. The HN
  floor moves out of `decks.<deck>.bundle` (`hn_min_points`) into this
  block. Every desk must have an entry. A missing entry is a config error,
  never a silent default; that silent default is how the knowledge desks got
  an unmeasured floor.

```yaml
desk_order:
  # must_consider never lists a row with judge_score under this (unjudged rows can be listed).
  judge_floor: 0.6
  desks:
    daily:
      gate: {exclude_categories: [], drop_verdicts: [], release_exempt: false, min_judge_score: null, exclude_filed: false}
      hn_floor: {min_points: 10, min_age_hours: 12, exempt_publisher: false, exempt_judge: 0.80}
      order: {parts: [judge_score, reader_score], credibility: null}
      must_consider: {k: 6, require_credible: true, exclude_filed: false}
    weekly:
      gate: {exclude_categories: [release_note], drop_verdicts: [], release_exempt: false, min_judge_score: null, exclude_filed: false}
      hn_floor: {min_points: 0}
      order: {parts: [judge_score, reader_score], credibility: null}
      must_consider: {k: 10, require_credible: true, exclude_filed: false}
    playbook:
      gate: {exclude_categories: [business_policy, off_topic], drop_verdicts: [drop], release_exempt: true, min_judge_score: null, exclude_filed: false}
      hn_floor: {min_points: 0}
      order: {parts: [judge_score, desk_fit, newest], credibility: 0.75}
      must_consider: {k: 8, require_credible: false, exclude_filed: false}
    foundations:
      gate: {exclude_categories: [frontier_product, business_policy], drop_verdicts: [], release_exempt: false, min_judge_score: 0.65, exclude_filed: false}
      hn_floor: {min_points: 10, min_age_hours: 12, exempt_publisher: true, exempt_judge: 0.85}
      order: {parts: [judge_score, desk_fit, newest], credibility: 0.75}
      must_consider: {k: 8, require_credible: true, exclude_filed: true}
    wiki:
      rows: story
      gate: {exclude_categories: [release_note, business_policy, off_topic], drop_verdicts: [], release_exempt: false, min_judge_score: null, exclude_filed: true}
      hn_floor: {min_points: 10, min_age_hours: 12, exempt_publisher: false, exempt_judge: 0.50}
      order: {parts: [judge_score, newest], credibility: 0.9}
      must_consider: {k: 8, require_credible: true, exclude_filed: false}
```

### Stamp (every desk)

For each article, all from stores and never the network:

- **`traction`**: `traction.card_traction(article, traction_store, hn_store)`,
  as `deck_reader.stamp` does today. The hourly lookup scope
  (`traction.refresh`, recap candidates only) is unchanged. Data set B
  measured that scope, and the picks keep credibility under it.
- **The pool row**: the article's row in the judged pool, joined by
  `judged_pool.normalize_url` over the window's pool days
  (`deck_reader._pool_days`). The row gives `reader` (labels), `desk_fit`
  (new, below), and, where the article lacks them, `judge_score` and
  `story_key`.
- **`reader` and `reader_score`**: `reader_rank.card_fields(labels,
  judge_score, reader_cfg, lag_hours, vouch_factor)`, unchanged from today.
  Vouch comes from the production `score.vouch.unvouched` (0.5), and the
  stale factor is on.
- **`credible`** (bool):
  `reader_rank.vouch_factor({"source_role", "url", "traction"}, reader_cfg) == 1.0`.
  That is: a source role outside `score.vouch.roles`, a URL on a
  `score.vouch.publishers` site, or a `traction` signal at its
  `score.vouch.signals` threshold. `source_role` is resolved with
  `deck_quality.resolve_role` when it is missing.
- **`_desk_fit`** (internal, not written to the bundle): the pool row's
  `desk_fit[desk]` for Playbook and Foundations. It is absent when missing.

### Gate (per row, in this order; the first match removes the row)

1. The row's `judge_category` is in `exclude_categories`.
2. `exclude_filed` is on and the row is filed. Wiki: `filed_in` is not empty.
3. The verdict is in `drop_verdicts`, and the row is not exempt. A row is
   exempt when `release_exempt` is on and the row is a release: `type`
   `release`, `source_role` `release`, or `judge_category` `release_note`,
   which is `deck_quality.EXEMPT_*`.
4. `min_judge_score` is set, the row has a `judge_score` under it, and the row
   is not exempt by the same release test. A row with no `judge_score` always
   stays.

This gate replaces the per-builder known-drop filter
(`quality.is_dropped` in `daily_common`, `weekly_common`, `playbook_common`,
`build_foundations_input.recent_stories` and `build_wiki_input`). The daily,
weekly, Foundations and wiki bundles therefore stop removing `drop` verdicts.
The `--include-dropped` flags go away. The daily and weekly pool additions
keep `verdicts: [keep]`. They are a separate path that was not measured
here, so leave them unchanged. Diagnostics: `gate: {removed_by: {category:<c>:
n, filed: n, verdict:drop: n, floor: n}}`.

### HN floor

`deck_bundle.apply_hn_floor` is unchanged: it removes a `community` row with a
known `hn_points` under `min_points` once the row is `min_age_hours` old.
Rows with no stored read stay, as today. It gains two exemptions, checked
first. The first is `exempt_publisher`: the URL is on a
`score.vouch.publishers` site (`reader_rank.known_publisher`). The second is
`exempt_judge`: the row's `judge_score` is at or above the bar. `min_points:
0` turns the floor off. Diagnostics: `hn_floor: {min_points, min_age_hours,
exempt_publisher, exempt_judge, dropped, exempted}`.

### Order (exact formula)

Within one bundle, after the gate and the HN floor:

1. Each part's raw value:
   - `judge_score`: the row's `judge_score`.
   - `reader_score`: the stamped `reader_score`, present only on labelled
     rows.
   - `desk_fit`: `_desk_fit`, a probability from 0 to 1.
   - `newest`: the epoch seconds of `published`, else `first_seen`.
2. **Percentile per part**, among the rows that have that part (`n` of them):
   `p = (lo + (hi - lo - 1) / 2) / (n - 1)`. Here `lo` counts the rows with a
   strictly lower value and `hi` the rows with a lower or equal value (mid
   rank for ties). When `n < 2`, a row that has the part gets 1.0. This is
   `desk_replay.percentiles`.
3. **Score** = the mean of the percentiles of the parts the row has, with
   equal weights. A missing part is skipped, never counted as 0. A Playbook
   row without desk fit therefore scores the mean of its judge and newest
   percentiles. A daily row without labels scores its judge percentile.
4. **Credibility factor**: when `credibility` is set, a row whose `credible` is
   false has its score multiplied by it (0.75 or 0.9).
5. **Sort** by score descending. Ties go newest first (`published`, then
   `first_seen`), then by URL ascending. A row with none of the parts has no
   score and goes after every scored row, newest first.

So the orders read:

- daily and weekly: `mean(pct(judge_score), pct(reader_score))`.
- Playbook and Foundations: `mean(pct(judge_score), pct(desk_fit), pct(newest)) * (1 if credible else 0.75)`.
- wiki: `mean(pct(judge_score), pct(newest)) * (1 if credible else 0.9)`.

### must_consider

Walk the ordered rows. Stop at `k` entries. Skip a row when any of these
holds:

- It has no score.
- Its `judge_score` is under `desk_order.judge_floor` (0.6). An unjudged row
  is not skipped for this reason.
- `require_credible` is on and `credible` is false.
- `exclude_filed` is on and the row is already used. Foundations: `cited_in`
  is not empty.
- It shares an event with an earlier entry: the same `event_group`,
  `story_key` or URL. For an X post (`sources_config.is_opinion`), the same
  account also counts.

There is no reader-score minimum and no `noise` exclusion, which replaces
`must_consider_min_score`. An entry is `{url, title, source, judge_category,
credible}`. On daily and weekly it also holds `reasons`, from the reader labels
by `deck_reader._reasons`, when the row is labelled.

### What the agent sees per row

| field | daily | weekly | Playbook | Foundations | wiki |
|---|---|---|---|---|---|
| `judge_verdict`, `judge_category`, `judge_score`, `judge_category_confidence` | yes (as today) | yes | yes | yes | yes |
| `reader`, `reader_score` (labelled rows) | yes (as today) | yes | no | no | no |
| `traction`, `hn_points`, `hn_comments` | yes | yes | yes | yes | yes |
| `credible` (new, bool) | yes | yes | yes | yes | yes |
| `desk_fit` | no (not asked) | no | **not shown** (order input only) | **not shown** | no |
| `importance` | no | no | removed | removed | removed |
| `cited_in` / `filed_in` | | | | `cited_in` as today | removed (filed rows are out) |
| `areas` (new) | | | | | yes |

Desk fit is joined at build time and never written into the bundle. The
agent cannot use a probability better than the order already does, and a
visible score that the agent is told to use steers its citations (reading 4
above). A later replay re-joins desk fit from the pool files. Bundle-level
`judge_category_hint` and `quality` stay; `importance` goes away. `deck_filters` gains `gate` and the new `hn_floor`
fields.

### What each desk SKILL.md must say

Replace the "Importance order" block (Playbook, Foundations, wiki) and the
reader-order bullets (daily, weekly) with a "Desk order" block. Keep it
imperative and write no rationale (AGENTS.md "Working Rules"):

- **Order.** "`articles[]` (wiki: `stories[]`) arrives in the desk order,
  most useful first. Read from the top. Read every row you consider in full;
  the position is a reading order, not a verdict."
  - daily and weekly: "built from `judge_score` and `reader_score`."
  - Playbook and Foundations: "built from `judge_score`, the judge's
    desk-fit answer (not shown) and recency, with not-credible rows lowered."
  - wiki: "built from `judge_score` and recency, with not-credible rows
    lowered a little."
- **`judge_score`.** "An input to the order, not a filter you apply. Never skip
  a row for its score alone. An unjudged row is not weak." Delete the
  Playbook line "Use `judge_category` as a relevance hint" and the wiki line
  "Use `judge_category` as a routing hint". Keep `judge_category` as data:
  the card's `area` still comes from the text.
- **`desk_fit`** (Playbook and Foundations): one sentence. "The order uses
  the judge's answer to whether a row fits this desk; the bundle does not
  show it." Daily, weekly and wiki say nothing.
- **`credible`.** "`credible` is true when the source needs no outside vouch,
  the URL is a known publisher's own site, or outside pickup (HN points,
  GitHub stars, Hugging Face upvotes, venue acceptance) reached the site's
  threshold. When two rows tell the same story, cite the credible one. Do not
  skip a relevant row only because it is not credible: a new paper usually is
  not yet."
- **`must_consider`.** "Read `must_consider` first."
  - daily: "the first 6 credible rows of the order with `judge_score` >= 0.6
    or unjudged, one per event."
  - weekly: "the first 10 credible rows of the order with `judge_score` >=
    0.6 or unjudged, one per event."
  - Playbook: "the first 8 rows of the order with `judge_score` >= 0.6 or
    unjudged, one per event."
  - Foundations: "the first 8 credible rows of the order with
    `judge_score` >= 0.6 or unjudged that no concept cites, one per event."
  - wiki: "the first 8 credible rows of the order with `judge_score` >= 0.6
    or unjudged, one per event."
  - every desk: "Give each entry a card, entry or evidence line unless it is
    off the audience lens, already covered, or lacks the evidence the desk
    needs. List each skipped entry with a one-line reason in your final run
    report." (This is today's wording, kept.) Daily and weekly keep "It can
    be short or empty; do not fill it yourself."
- **Wiki rows.** "`stories[]` holds one row per story with `areas`, the
  obstacle areas its text matches. Stories already filed are not in the
  bundle." Replace every mention of `stories_by_area` and `filed_in`.

### Desk fit ships for Playbook and Foundations

- **Question config**: `config/desk_fit.yaml`, `version: desk-fit-v1`, with the
  `reader` sentence and the `playbook` and `foundations` questions copied
  word for word from `data/quality/desk_trial/desk_fit.yaml` (`type: noul`,
  `names_reader: true`). The wiki question does not ship. The trial file
  stays unchanged as the record of what the trial asked. The exact wording:

  - reader: "The reader is an engineer who builds and operates AI agents:
    orchestration, tool use, evals, memory, retrieval, cost and latency,
    reliability and safety."
  - playbook: "Does the item describe one concrete technique that reader could
    apply to their own agent, such as a specific change to a prompt, tool
    definition, harness, retrieval step, eval, memory, cost control or safety
    check, and state the result it gave or is expected to give? Answer yes
    only when the text names both the change and its result. Answer no for
    company or funding news, a launch or release with no technique, framework
    churn, prompt tip lists, opinion with no method, and research whose method
    a builder cannot apply to their own system."
  - foundations: "Does the item give evidence about how a mechanism in LLM or
    agent systems works and why, such as how models use long context, how
    retrieval, tool calling, planning, memory or sampling behave, or what an
    evaluation actually measures? Answer yes for a controlled study, a
    measured result with a stated method, a production postmortem that
    explains the cause, or official documentation of the behavior. Answer no
    for announcements, setup or how-to steps that do not explain why, opinion,
    and news."
- **Where it runs**: `pipeline/desk_fit.py`, a pass shaped like
  `pipeline/reader_labels.py`. It is chained after the reader pass in
  `build_digest.py` (`desk_fit.after_gate(reader_labels.after_gate(apply_judge))`),
  so it runs every hourly feed run. It asks once for every item the gate
  scored, from the evidence the gate read (the same items and evidence floor
  as the reader pass). It sends one request per item holding both questions,
  with the reader request's model, endpoint, timeouts and retries
  (`reader_labels.request_config` settings). It attaches
  `item["desk_fit"] = {"playbook": p, "foundations": p, "version": "desk-fit-v1"}`.
  It never changes the gate's request, cache entries, judgment store or
  scores.
- **Store**: `data/processed/desk_fit.json`, keyed like the reader store
  (item identity, model, version, a hash of the question wording, evidence
  bucket). `config/judge.yaml` gets a `desk_fit:` block like `reader_labels:`:
  `enabled: true`, `max_workers: 12`, `time_budget_seconds: 120`,
  `request_timeout_seconds: 20`, `request_max_retries: 1`,
  `store: {path: data/processed/desk_fit.json, ttl_days: 14, max_entries: 6000}`.
  The 14 days match the judged pool's retention and the Foundations default
  window. The store is offline and not in R2.
- **Pool**: `judged_pool` adds `desk_fit` to the fields it keeps on each pool
  row (next to `reader`), so builders and later replays join it by URL.
- **Fail-open**: the switch is off, no key, a failed request or an unusable
  answer. In each case the item has no `desk_fit`, and the order skips that
  part. The build logs one line: `desk_fit labelled= cached= failed= skipped=`.
- **Cost**: the trial spent $0.92 on 14,337 requests, about $0.000064 a
  request (measured, trial `report.md`). The pool holds 407 to 632 items a day
  (measured, the last 3 pool files). Most items repeat across runs and are
  cached, so the cost is at most about $0.04 a day (inferred).

### Wiki bundle reshaping (`build_wiki_input.py`)

- Keep the candidate rules: the window and stories whose text matches at
  least one area cue (`areas_for`).
- One row per story. `areas` holds every area whose cues match, in
  `AREA_CUES` order. This replaces `stories_by_area` with a flat `stories`
  list in the desk order. Flattening took 8,110 area rows to 3,576 stories
  and 10.92M to 4.60M characters (58% saved), with all 165 citations still
  matched (measured, prior offline review, exp2).
- Filed stories (non-empty `filed_in`) leave through the gate
  (`exclude_filed`). No filed story was cited in 10 bundles (0 of 165,
  measured, exp2). `filed_in` leaves the rows.
- `focus`, `topics` and `quality` are unchanged. `quality` counts the flat
  rows.

### HN floor change (summary)

- daily: unchanged floor, plus the exemption `judge_score` >= 0.80.
- weekly: off (`min_points: 0`; today 10).
- Playbook: off (today it reads the default of 10).
- Foundations: on, exempt known publisher or `judge_score` >= 0.85 (today:
  the default with no exemption).
- wiki: on, exempt `judge_score` >= 0.50 (today: the default with no
  exemption).
- Remove the defaults `deck_bundle.HN_MIN_POINTS` and `HN_MIN_AGE_HOURS` for
  unconfigured desks. Every builder reads `desk_order.desks.<desk>.hn_floor`.

### Deleted in the same change (rule 5)

- `pipeline/deck_importance.py`, `config/importance.yaml`,
  `tests/test_deck_importance.py`, `tests/test_deck_importance_wiring.py`,
  `docs/product-specs/deck-importance.md`.
- `pipeline/deck_reader.py`: it moves into `pipeline/desk_order.py`, and
  `tests/test_deck_reader.py` becomes `tests/test_desk_order.py`.
  `tests/test_recap_reader_wiring.py` is updated to the new call.
- `config/decks.yaml` `reader_order` (including `must_consider_min_score` and
  `reason_at`; `reason_at` moves into `desk_order` if `reasons` stays) and
  `decks.<deck>.bundle.hn_min_points`.
- The per-builder known-drop filters and `--include-dropped` flags (Gate,
  above). `rank_by_importance` and `floor_hn` wrappers in `playbook_common.py`.
- `scripts/desk_replay.py`: the `importance` order part and
  `IMPORTANCE_CONFIG`. `desk_defaults` reads `desk_order` instead.
  Experiment variants that name `importance` are deleted, or that part is
  removed from them.
- Docs: the `deck_importance.py` and `config/importance.yaml` entries and
  "`floor_hn`, applied by all five desk builders" in `AGENTS.md`; the bundle
  `importance` fields in `docs/generated/db-schema.md`; the decision-log
  entries stay as history, with a new ADR that supersedes them.

### Docs in the same change

- `docs/product-specs/desk-order.md` (new): this spec's behaviour, the five
  desk orders, gates, floors, must_consider and the agent's fields.
- `docs/design-docs/decision-log.md`: an ADR dated 2026-12-08, with decision,
  rationale (link this file), impact and rollback. Rollback is a revert of the
  change plus `desk_fit.enabled: false`.
- `AGENTS.md`: replace the `deck_reader.py` and `deck_importance.py` entries
  with `desk_order.py` and `desk_fit.py`; add `config/desk_fit.yaml`,
  `data/processed/desk_fit.json` and the `desk_order` block.
- `docs/generated/db-schema.md`: the bundle row fields (`credible`, wiki
  `stories` and `areas`, no `importance`), the pool row's `desk_fit`, the
  new store.
- `docs/how-to/deck-selector-benchmark.md` "Desk replay": the `production`
  variant and the `check` command (below).
- The five SKILL.md files (above). Mark steps done in the exec plan.

### Tests that prove each behaviour

Run all of them under `python -m unittest discover -s tests -p 'test_*.py'`.

- **`tests/test_desk_order.py`**
  - Config: every desk in `DESKS` has all four blocks. Parts are a subset of
    `judge_score, reader_score, desk_fit, newest`. The factor is null or in
    (0, 1]. The loaded values equal the "Final decisions" table, pinned so
    that a change needs a deliberate edit.
  - Gate:
    - Weekly removes a `release_note` row and keeps a `drop` row.
    - Daily keeps a `drop` row.
    - Playbook removes a non-release `drop` row and keeps a release `drop`
      row. It also removes `business_policy` and `off_topic` rows.
    - Foundations removes 0.64, keeps 0.65, keeps an unjudged row, and
      removes a release row at 0.30 (no exemption).
    - Wiki removes a filed story.
  - HN floor:
    - Daily removes a community row at 5 points, 13 h old, judge 0.79. It
      keeps the same row at judge 0.80, and keeps it at 11 h.
    - Weekly and Playbook keep a 1-point, 2-day-old community row.
    - Foundations keeps an `anthropic.com` URL and a row at judge 0.85, and
      removes one at 0.84.
    - Wiki keeps a row at judge 0.50.
    - A row with no stored points stays on every desk.
  - Percentiles: ties take the mid rank, `n < 2` gives 1.0, and a missing
    value is skipped.
  - Score:
    - A Playbook row without desk fit scores the mean of its judge and
      newest percentiles. This regression test guards the "missing part
      counts as 0" bug fixed in the offline review.
    - A daily unlabelled row scores its judge percentile.
    - Credibility multiplies only the rows that are not credible.
    - Rows with no part go last, newest first.
    - Ties sort newest first, then by URL.
    - The same input always gives the same output.
  - Credible:
    - A `first_party`, `launch`, `search` or `release` role is credible.
    - A `community` row with 9 points is not credible; with 10 points it is.
    - A `research` arXiv row with `arxiv_accepted: 1` is credible.
    - A known-publisher URL is credible.
    - Patching `traction._get` to raise shows that the build never goes to
      the network.
  - must_consider:
    - The list stops at `k`.
    - It skips judge 0.59 and lists an unjudged row.
    - `require_credible` skips a row that is not credible.
    - Foundations skips a row with `cited_in`.
    - It lists one entry per `event_group`, per `story_key` and per X
      account.
    - There is no reader-score minimum.
  - Fail-open: when the pool load raises, the result is newest first, `[]`,
    and the error in the diagnostics.
- **`tests/test_desk_fit.py`** (mirrors `tests/test_reader_labels.py`):
  - The request config holds exactly the two questions, with the reader
    sentence and the wording loaded from `config/desk_fit.yaml`, and the
    reader request's model and timeouts.
  - Answers are stored and keyed so that a second run is cached.
  - With the pass off, or on a failed or unusable answer, the item has no
    `desk_fit`.
  - The gate's scores and stores are byte-identical with the pass on and off.
  - `judged_pool` keeps `desk_fit` on the pool row.
  - The wording in `config/desk_fit.yaml` equals the trial file's
    `playbook` and `foundations` questions.
- **Builder wiring** (one test per builder, replacing
  `test_deck_importance_wiring.py`):
  - Each builder calls `desk_order.rank_bundle` with its desk name.
  - The bundle has no `importance` key.
  - `deck_filters` holds `gate` and `hn_floor`.
  - Every row has `credible`.
  - No row has `desk_fit`.
  - Wiki: `stories` is flat with one row per sid, `areas` is non-empty, no
    row is filed, and there is no `stories_by_area`.
- **`tests/test_desk_replay.py`** additions:
  - The `production` variant resolves from `config/decks.yaml`
    `desk_order`.
  - On a fixture bundle, the replay's order and must_consider for that
    variant equal `desk_order`'s. This is the parity test: the harness and
    production cannot drift.
- **Deletion**: `importlib.util.find_spec("deck_importance")` is None, and no
  file under `pipeline/`, `scripts/`, `.agents/skills/` or `config/` names
  `importance.yaml` or `deck_importance`.
- **Skill text**: no desk SKILL.md mentions `importance.score`,
  `stories_by_area` or "relevance hint".

### The replay check each rebuilt bundle must pass

1. **Production variant on the cached pairs.** Run
   `scripts/desk_replay.py run --name production --variant production` in
   all four data sets. It must reproduce the "settled spec replayed end to
   end" table: lost 0 on every desk in every data set, and the same AUC, R@30,
   top-30 credible and must_consider counts. The rows are the same, so the
   numbers must be equal, not just close. A difference is an implementation
   bug.
2. **Rebuild the newest bundle of each desk** with the new builder, for the
   same window as the newest committed bundle whose window the stores still
   hold (the pool keeps 14 days). Then run
   `scripts/desk_replay.py check <bundle> --cited-from <committed output>`,
   a new command, which asserts:
   - The bundle's row order equals `desk_order` recomputed from its rows, and
     so does its `must_consider`.
   - Every story the committed output cited that is in the rebuilt window is
     in the rebuilt bundle (lost 0).
   - The cited stories' AUC under the rebuilt order is above their AUC under
     the committed bundle's own order.
   - `judge_score` covers at least 90% of rows, reader labels at least 90%
     of daily rows, and `credible` 100% of rows.
   - Playbook and Foundations print their desk-fit coverage. It is expected
     to be low until the hourly pass has run for the window's 14 days, and
     must reach 80% after that.
   - No `importance` key exists. Wiki: one row per sid, no filed row, and
     every row has `areas`.
3. **Two weeks after shipping**, run `pairs` and `run --variant production`
   again on the new pairs. Report AUC and R@30 against the "production
   fields" rows above. Do not retune in between (rule 5, no shadow).

## Commands (settlement)

From the repo root, with `PY=/Users/danu/myhome/repos/ai-sota-feed-bot/.venv/bin/python`,
`S=data/quality/desk_benchmark/runs/settle-2026-12-08` and
`T=data/quality/desk_trial/2026-12-08`. The run directory is gitignored. Its
scripts produced every number in parts 1 and 2 that is not credited to a
review or to part 3.

```bash
$PY $S/gate_both.py                                   # settled gates (reads decide-2026-12-08 gates-live, gates-prod)
(cd $S && $PY gen_settled.py && $PY gen_mc_settled.py && $PY gen_hn_settled.py)
$PY scripts/desk_replay.py run --name orders-lookup --out $S/orders-lookup --variant $S/variants/orders.yaml --trial $T/answers.json --traction $T/traction.json
$PY scripts/desk_replay.py run --name orders-build --out $S/orders-build --variant $S/variants/orders.yaml --trial $T/answers.json
$PY scripts/desk_replay.py run --name orders-prod-last3 --out $S/orders-prod-last3 --variant $S/variants/orders.yaml --last-bundles 3
(cd $S && $PY order_settled.py orders-lookup/report.json orders-build/report.json v)
(cd $S && for d in daily weekly playbook foundations wiki; do $PY paired.py $d; done)   # paired diffs and leave-one-out
$PY scripts/desk_replay.py run --name mc-lookup --out $S/mc-lookup --variant $S/variants/must_consider.yaml --trial $T/answers.json --traction $T/traction.json
$PY scripts/desk_replay.py run --name mc-build --out $S/mc-build --variant $S/variants/must_consider.yaml --trial $T/answers.json
# HN floor, four data sets: hn-build-live (no flags), hn-build-stored (--trial-blocks reader,desk_fit),
# hn-lookup-live (--traction), hn-lookup-stored (both); each with --variant $S/variants/hn.yaml --trial $T/answers.json --reps 0
(cd $S && $PY hn_settled.py)
(cd $S && $PY mix.py playbook foundations)
# The settled spec end to end: final-live-lookup, final-live-build, final-stored-build, final-stored-lookup
# (the same flag sets), final-prod (no --trial) and final-prod-last3 (--last-bundles 3)
$PY scripts/desk_replay.py run --name final-live-lookup --out $S/final-live-lookup --variant $S/variants/final.yaml --trial $T/answers.json --traction $T/traction.json
$PY $S/final_table.py $S/final-live-lookup $S/final-live-build $S/final-stored-build $S/final-stored-lookup $S/final-prod $S/final-prod-last3
```

## Rule-based pass (before the reviews)

This part applies the decision rule as first read, to the desk replay with the
live Jev trial. It is unchanged from the version the three reviews checked.
Its picks are superseded where "Final decisions" says so; its tables remain
the evidence for the rows that part does not change. The commands below are
for the run directory `runs/decide-2026-12-08/`.

### Setup

- Bundles: 10 bundle and output pairs per desk from git history
  (`scripts/desk_replay.py pairs`). Cited: daily 135, weekly 369, Playbook 65
  (34 in the 5 unbiased `pre_judge` bundles, 31 in the 5 `judged` ones),
  Foundations 37, wiki 165.
- Live overlay: `answers.json` (gate, reader labels, desk fit for 4,779 of
  4,849 rows; 70 rows were under the evidence floor and keep their stored
  fields). `traction.json` (3,445 URLs checked 2026-12-08) merges into each
  row's traction: for each signal the larger of the pair's own count and the
  lookup wins, and nulls are ignored.
- Credible: the site's vouch rule (`reader_rank.vouch_factor` is 1): a
  source role outside `score.vouch.roles` (community, research, aggregator),
  a URL on a `score.vouch.publishers` site, or traction at a vouch threshold.
  This replaces the harness's earlier first_party/practitioner list, so
  `launch`, `search`, `release` and `default` rows now count as credible. The
  credibility numbers in the earlier offline review are not comparable.
- Orders are scored on each desk's chosen gate (step 1), without the HN floor.
  Wiki rows are one per story with filed stories removed (settled by exp2).

Commands (from the repo root; `PY` is the repo venv python):

```bash
R=data/quality/desk_benchmark/runs/decide-2026-12-08; T=data/quality/desk_trial/2026-12-08
(cd $R && $PY gen_gates.py && $PY gen_orders.py && $PY gen_mc.py && $PY gen_hn.py)
$PY scripts/desk_replay.py run --name gates-live --out $R/gates-live --variant $R/variants/gates.yaml --trial $T/answers.json --traction $T/traction.json --reps 0
$PY scripts/desk_replay.py run --name gates-prod --out $R/gates-prod --variant $R/variants/gates.yaml --trial $T/answers.json --trial-blocks reader,desk_fit --traction $T/traction.json --reps 0
$PY scripts/desk_replay.py run --name orders-live --out $R/orders-live --variant $R/variants/orders.yaml --trial $T/answers.json --traction $T/traction.json
$PY scripts/desk_replay.py run --name orders-prod-last3 --out $R/orders-prod-last3 --variant $R/variants/orders.yaml --last-bundles 3
$PY scripts/desk_replay.py run --name mc-live --out $R/mc-live --variant $R/variants/must_consider.yaml --trial $T/answers.json --traction $T/traction.json
# HN floor: four runs, build-time points (no --traction) or looked-up points (--traction), stored or live judge fields
$PY scripts/desk_replay.py run --name hn-pair-prod --out $R/hn-pair-prod --variant $R/variants/hn.yaml --desk daily --desk weekly --reps 0 --trial $T/answers.json --trial-blocks reader,desk_fit
(cd $R && $PY gate_rule.py gates-live/report.json gates-prod/report.json && $PY order_rule.py orders-live/report.json v && $PY hn_rule.py hn-*/report.json)
```

The run directory is gitignored; its scripts (`gen_*.py`, `gate_rule.py`,
`order_rule.py`, `hn_rule.py`, `tables.py`, `render_md.py`) produced every
table here.

### Decisions at a glance (superseded by "Final decisions")

| desk | gate | order | must_consider | credibility | HN floor |
|---|---|---|---|---|---|
| daily | none | judge + reader (vouch 0.5), credibility 0.5 | top 6, credible only | factor 0.5 in the order; must_consider credible only | exempt judge_score >= 0.80 |
| weekly | exclude `release_note` | judge + reader (vouch 0.5), credibility 0.75 | top 10 | factor 0.75 in the order | exempt judge_score >= 0.10 (in effect, no floor); see step 5 |
| Playbook | drop verdict `drop` (release exempt), exclude `business_policy`, `off_topic`, floor 0.05 | judge + reader (vouch 0.5), credibility 0.75 | top 8 | factor 0.75 in the order | n/a |
| Foundations | exclude `frontier_product`, `business_policy`, floor 0.70 | judge + newest, credibility 0.5 | top 8 | factor 0.5 in the order | n/a |
| wiki | one row per story, filed stories out, exclude `business_policy`, `off_topic`, floor 0.50 | judge + newest, credibility 0.9 | top 8 not filed, credible only | factor 0.9; must_consider credible only | n/a |

No desk-fit question ships (rule 4): no desk's pick uses `desk_fit`. Read
"Ambiguous or surprising" before implementing: the rule's credibility
tiebreak picks orders with lower recall than the best order on Playbook and
Foundations, and the Playbook unbiased slice favours desk fit.

### Step 1: gates

Grid: every subset of the four off-lens categories (`frontier_product`,
`release_note`, `business_policy`, `off_topic`), verdict `drop` removed or
not, release exemption on or off, and no floor or a judge floor from 0.05 to
0.95 in 0.05 steps (1,280 gates per desk). Strictest = most rows removed with
no citation lost in any bundle. Gates that tie on rows removed are broken by
the rows they still remove after the margin step, then the higher floor, then
fewer categories (this tiebreak is not in the rule). The floor then steps down
one notch.

| desk | strictest (live) | after the margin step (pick) | rows removed, live | chars removed | cited lost | same gate on stored judge fields |
|---|---|---|---|---|---|---|
| daily | floor 0.10 (removes no row) | none (floor 0.05 removes no row) | 0 / 443 | 0% | 0 / 135 | 0 removed, 0 lost |
| weekly | exclude `release_note`, no floor | same | 5 / 2,253 (0.2% [0.0, 0.4]) | 0.2% | 0 / 369 | 3 removed, 0 lost |
| Playbook | drop verdict (release exempt) + `business_policy`, `off_topic`, floor 0.10 | same, floor 0.05 | 407 / 3,214 (12.7% [7.0, 20.5]) | 8.9% | 0 / 65 | 14 removed, 0 lost |
| Playbook `pre_judge` (live only) | | | 331 / 1,290 (25.7% [23.6, 27.2]) | 28.8% | 0 / 34 | no stored fields |
| Playbook `judged` | | | 76 / 1,924 (4.0% [1.7, 7.5]) | 2.7% | 0 / 31 | |
| Foundations | `frontier_product`, `business_policy`, floor 0.75 | same, floor 0.70 | 2,618 / 7,880 (33.2% [32.2, 34.3]) | 34.1% | 0 / 37 | 2,592 removed, 0 lost |
| wiki | `business_policy`, `off_topic`, floor 0.55 | same, floor 0.50 | 977 / 3,576 (27.3% [25.0, 30.1]); of which 689 filed, 268 floor, 20 category | 27.9% | 0 / 165 | 1,008 removed, **3 / 165 lost** (11-28: 2, 12-02: 1) |

Where the next notch loses (live, same categories): daily floor 0.15 removes 7
rows and loses 1; weekly floor 0.05 loses 5 (all in the W40 to W43 bundles);
Playbook floor 0.15 loses 2; Foundations floor 0.80 loses 1 (12-04); wiki
floor 0.60 loses 1.

The strictest gate on stored fields alone differs (`gate_rule.py
gates-prod/report.json gates-live/report.json`): Playbook `frontier_product` +
floor 0.80 (it loses 11 of 34 unbiased citations under the live judge, and
stored fields cannot see that slice); Foundations three categories + floor
0.65; wiki three categories, no floor (floor 0.15 loses 1 on stored fields).

**Playbook floors by slice** (verdict drop, release exempt; live; `$PY
scripts/desk_replay.py run ... gates.yaml`, read per slice):

| gate | all: removed / lost | `pre_judge`: removed / lost | `judged`: removed / lost | stored fields: removed / lost |
|---|---|---|---|---|
| `business_policy`, `off_topic`, no floor (pick, before its 0.05 floor) | 407 / 0 of 65 | 331 / 0 of 34 | 76 / 0 of 31 | 14 / 0 |
| same + floor 0.15 | 528 / 2 | 406 / 2 | 122 / 0 | 22 / 0 |
| same + floor 0.50 | 814 / 4 | 560 / 4 | 254 / 0 | 152 / 0 |
| same + floor 0.80 | 1,620 / 9 | 793 / 9 | 827 / 0 | 734 / 0 |
| same + floor 0.85 | 1,893 / 15 | 855 / 15 | 1,038 / 0 | 933 / 0 |
| four categories + floor 0.80 (the offline proposal) | 2,134 / 11 | 1,038 / 11 | 1,096 / 0 | 974 / 0 |
| four categories, no floor | 1,136 / 3 | 694 / 3 | 442 / 0 | 357 / 0 |

### Step 2: orders

Candidates: the current order (`shipped`), newest, judge score, reader score
at vouch 0.5 and 1.0 (recomputed from the live labels and the merged
traction), desk fit (knowledge desks), and the averaged combinations
judge+newest, judge+reader (vouch 0.5 and 1.0), judge+fit, fit+newest and
judge+fit+newest, each with no credibility factor or a factor of 0.5, 0.75 or
0.9 (a row that is not credible keeps that share of its percentile score).
A row with no score for a single order falls to the bundle order. Ties: the
candidate's AUC CI overlaps the best one's. Then: keep ties whose top-30
credible share is at least the current order's; take the highest credible
share; then the fewest parts (a credibility factor counts as a part); then the
higher AUC. "parts" below counts that way.

#### daily

| order | AUC [95% CI] | R@30 [CI] | cited median rank [CI] | top-30 credible [CI] | parts | rule |
|---|---|---|---|---|---|---|
| judge+reader-v0.5 | 0.782 [0.747, 0.809] | 88% [82%, 94%] | 11 [8, 13] | 59% [45%, 72%] | 2 | best AUC |
| judge+reader-v0.5 cred0.9 | 0.782 [0.743, 0.813] | 88% [82%, 94%] | 11 [8, 13] | 60% [46%, 73%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.75 | 0.781 [0.746, 0.819] | 87% [81%, 94%] | 11 [8, 14] | 62% [46%, 75%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.75 | 0.775 [0.737, 0.807] | 87% [81%, 93%] | 11 [8, 13] | 57% [41%, 70%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.5 | 0.769 [0.739, 0.805] | 87% [79%, 95%] | 11 [9, 13] | 62% [47%, 77%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.9 | 0.766 [0.721, 0.798] | 86% [81%, 93%] | 11 [8, 13] | 55% [40%, 67%] | 3 | tied |
| judge+reader-v0.5 cred0.5 | 0.762 [0.718, 0.815] | 87% [78%, 95%] | 11 [10, 14] | 66% [51%, 80%] | 3 | PICK |
| judge+reader-v1.0 | 0.757 [0.704, 0.793] | 87% [82%, 93%] | 12 [8, 14.5] | 54% [40%, 66%] | 2 | tied |
| judge | 0.744 [0.694, 0.782] | 84% [78%, 93%] | 12 [9, 16] | 55% [40%, 67%] | 1 | tied |
| reader-v0.5 | 0.721 [0.659, 0.767] | 83% [77%, 90%] | 13 [10, 16] | 62% [46%, 75%] | 1 | tied, keeps cred |
| reader-v1.0 | 0.709 [0.644, 0.757] | 80% [75%, 87%] | 13 [10, 17] | 54% [40%, 66%] | 1 | tied |
| judge+newest cred0.5 | 0.694 [0.619, 0.784] | 84% [69%, 96%] | 14 [11, 20] | 64% [51%, 77%] | 3 | tied, keeps cred |
| judge+newest cred0.75 | 0.687 [0.637, 0.766] | 81% [70%, 93%] | 13 [9, 20.5] | 57% [45%, 67%] | 3 | tied |
| judge+newest cred0.9 | 0.674 [0.631, 0.751] | 79% [67%, 92%] | 14 [10, 19] | 55% [43%, 65%] | 3 | tied |
| judge+newest | 0.662 [0.616, 0.735] | 77% [64%, 90%] | 14 [11, 19.5] | 54% [42%, 64%] | 2 |  |
| shipped | 0.592 [0.520, 0.660] | 75% [65%, 87%] | 17 [12, 22] | 57% [44%, 70%] | 1 | current |
| newest | 0.495 [0.428, 0.615] | 72% [60%, 86%] | 18 [13, 24] | 53% [43%, 63%] | 1 |  |

Pick: **judge+reader-v0.5 cred0.5**. Best AUC is judge+reader-v0.5 (0.782),
14 candidates tie, 8 keep the current 57% credible share, and the pick has the
highest (66%).

#### weekly

| order | AUC [95% CI] | R@30 [CI] | cited median rank [CI] | top-30 credible [CI] | parts | rule |
|---|---|---|---|---|---|---|
| judge+reader-v0.5 | 0.792 [0.757, 0.821] | 42% [39%, 46%] | 40 [35, 47] | 84% [77%, 91%] | 2 | best AUC |
| judge+reader-v0.5 cred0.9 | 0.792 [0.762, 0.816] | 41% [38%, 44%] | 41 [36, 48] | 93% [88%, 97%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.75 | 0.791 [0.760, 0.818] | 40% [37%, 44%] | 41 [35, 48] | 94% [89%, 98%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.9 | 0.787 [0.749, 0.820] | 40% [36%, 44%] | 40 [36, 47] | 76% [65%, 88%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.75 | 0.785 [0.761, 0.805] | 40% [36%, 44%] | 45 [38, 55] | 100% [100%, 100%] | 3 | PICK |
| judge+reader-v1.0 | 0.780 [0.736, 0.818] | 40% [35%, 44%] | 45 [38, 50.5] | 65% [52%, 79%] | 2 | tied, keeps cred |
| judge | 0.779 [0.726, 0.825] | 37% [32%, 41%] | 46 [37, 53] | 62% [50%, 76%] | 1 | tied, keeps cred |
| judge+reader-v1.0 cred0.5 | 0.777 [0.755, 0.798] | 39% [34%, 44%] | 48 [37, 62] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.5 | 0.766 [0.737, 0.794] | 40% [36%, 44%] | 45 [37, 65] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+newest cred0.75 | 0.744 [0.710, 0.775] | 31% [28%, 35%] | 54 [48, 58] | 90% [86%, 95%] | 3 | tied, keeps cred |
| judge+newest cred0.9 | 0.735 [0.689, 0.776] | 31% [27%, 35%] | 56 [49, 62.5] | 70% [62%, 78%] | 3 | tied, keeps cred |
| judge+newest cred0.5 | 0.735 [0.709, 0.760] | 31% [28%, 36%] | 55 [49, 65] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+newest | 0.726 [0.672, 0.772] | 30% [25%, 35%] | 58 [49, 69] | 56% [46%, 67%] | 2 | tied |
| reader-v0.5 | 0.720 [0.694, 0.745] | 33% [27%, 40%] | 59 [46, 70] | 100% [100%, 100%] | 1 |  |
| reader-v1.0 | 0.719 [0.692, 0.748] | 36% [31%, 41%] | 55 [46, 69] | 74% [62%, 86%] | 1 |  |
| shipped | 0.577 [0.536, 0.613] | 16% [12%, 21%] | 91 [84, 103] | 61% [48%, 75%] | 1 | current |
| newest | 0.552 [0.511, 0.590] | 14% [11%, 18%] | 101 [89, 108] | 59% [47%, 70%] | 1 |  |

Pick: **judge+reader-v0.5 cred0.75** (100% credible, 3 parts, the higher AUC
of the 100% ties). Best AUC is judge+reader-v0.5 (0.792, 84% credible).

#### Playbook

| order | AUC [95% CI] | R@30 [CI] | cited median rank [CI] | top-30 credible [CI] | parts | rule |
|---|---|---|---|---|---|---|
| judge+reader-v1.0 | 0.849 [0.774, 0.897] | 49% [42%, 56%] | 32 [21.5, 39] | 60% [49%, 70%] | 2 | best AUC |
| judge+reader-v1.0 cred0.9 | 0.840 [0.770, 0.884] | 46% [38%, 55%] | 35 [25, 47] | 76% [69%, 84%] | 3 | tied, keeps cred |
| judge+reader-v0.5 | 0.834 [0.767, 0.875] | 43% [36%, 52%] | 39 [27, 46] | 86% [79%, 93%] | 2 | tied, keeps cred |
| judge+fit cred0.9 | 0.833 [0.777, 0.888] | 55% [43%, 70%] | 28 [22.5, 46] | 55% [47%, 65%] | 3 | tied |
| judge+fit | 0.830 [0.777, 0.887] | 45% [31%, 61%] | 34 [21, 52] | 39% [31%, 49%] | 2 | tied |
| judge+fit+newest cred0.9 | 0.825 [0.786, 0.868] | 45% [29%, 61%] | 36 [20, 56] | 56% [48%, 64%] | 4 | tied |
| judge+fit+newest | 0.825 [0.778, 0.870] | 46% [31%, 62%] | 34 [23, 54] | 37% [29%, 47%] | 3 | tied |
| judge | 0.825 [0.764, 0.875] | 40% [26%, 54%] | 42 [25.5, 49] | 49% [40%, 57%] | 1 | tied |
| judge+fit cred0.75 | 0.820 [0.758, 0.871] | 43% [31%, 54%] | 38 [21, 48] | 83% [80%, 87%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.75 | 0.818 [0.756, 0.857] | 35% [23%, 48%] | 49 [35, 54] | 98% [96%, 100%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.9 | 0.816 [0.758, 0.855] | 35% [26%, 44%] | 46 [35, 55] | 94% [89%, 97%] | 3 | tied, keeps cred |
| judge+fit+newest cred0.75 | 0.804 [0.762, 0.843] | 40% [27%, 54%] | 43 [24, 64] | 84% [80%, 88%] | 4 | tied, keeps cred |
| judge+newest | 0.784 [0.728, 0.835] | 35% [25%, 44%] | 39 [34, 52] | 47% [39%, 55%] | 2 | tied |
| judge+reader-v0.5 cred0.75 | 0.781 [0.732, 0.823] | 32% [20%, 44%] | 62 [36, 75] | 100% [100%, 100%] | 3 | PICK |
| judge+newest cred0.9 | 0.777 [0.730, 0.826] | 34% [26%, 43%] | 41 [36, 55] | 64% [57%, 70%] | 3 | tied |
| judge+fit cred0.5 | 0.774 [0.706, 0.830] | 40% [26%, 53%] | 58 [30, 82] | 100% [100%, 100%] | 3 | tied, keeps cred |
| reader-v1.0 | 0.771 [0.693, 0.823] | 35% [28%, 41%] | 49 [40, 77] | 76% [67%, 87%] | 1 | tied, keeps cred |
| judge+newest cred0.75 | 0.758 [0.715, 0.806] | 40% [29%, 52%] | 44 [29, 76] | 88% [84%, 93%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.5 | 0.756 [0.708, 0.803] | 34% [20%, 47%] | 80 [39.5, 88] | 100% [100%, 100%] | 3 | tied, keeps cred |
| fit | 0.745 [0.655, 0.828] | 40% [29%, 52%] | 51 [26.5, 88] | 35% [28%, 44%] | 1 | tied |
| fit+newest | 0.731 [0.673, 0.796] | 26% [11%, 44%] | 55 [35, 81.5] | 40% [32%, 49%] | 2 | tied |
| judge+fit+newest cred0.5 | 0.730 [0.664, 0.794] | 38% [25%, 52%] | 60 [29, 112.5] | 100% [100%, 100%] | 4 | tied, keeps cred |
| fit+newest cred0.9 | 0.726 [0.666, 0.793] | 26% [11%, 44%] | 52 [38, 90] | 54% [47%, 61%] | 3 | tied |
| judge+reader-v0.5 cred0.5 | 0.720 [0.668, 0.774] | 32% [20%, 44%] | 87 [36, 119] | 100% [100%, 100%] | 3 | tied, keeps cred |
| reader-v0.5 | 0.713 [0.662, 0.773] | 29% [17%, 40%] | 75 [59, 95.5] | 100% [99%, 100%] | 1 |  |
| fit+newest cred0.75 | 0.709 [0.637, 0.781] | 34% [21%, 47%] | 59 [34, 108.5] | 85% [81%, 90%] | 3 | tied, keeps cred |
| judge+newest cred0.5 | 0.696 [0.633, 0.756] | 35% [22%, 47%] | 77 [35, 113] | 100% [100%, 100%] | 3 |  |
| fit+newest cred0.5 | 0.658 [0.574, 0.744] | 32% [21%, 45%] | 71 [34, 142] | 100% [100%, 100%] | 3 |  |
| shipped | 0.577 [0.512, 0.651] | 12% [3%, 22%] | 89 [67, 117] | 70% [64%, 74%] | 1 | current |
| newest | 0.577 [0.512, 0.651] | 12% [3%, 22%] | 89 [67, 117] | 70% [64%, 74%] | 1 |  |

Pick: **judge+reader-v0.5 cred0.75**. Best AUC is judge+reader-v1.0 (0.849,
R@30 49%); 25 candidates tie (the CI of the best spans 0.774 to 0.897); the
pick has 100% credible and R@30 32%.

Playbook slices (measured, `order_rule.py`; slice blocks of
`orders-live/report.json`):

| order | `pre_judge` AUC (34 cited, unbiased) | `pre_judge` R@30 | `judged` AUC (31 cited) | `judged` R@30 |
|---|---|---|---|---|
| shipped | 0.625 [0.551, 0.721] | 24% | 0.551 [0.455, 0.639] | 0% |
| judge | 0.742 [0.665, 0.804] | 38% | 0.871 [0.821, 0.927] | 42% |
| fit | 0.790 [0.704, 0.854] | 50% | 0.719 [0.596, 0.836] | 29% |
| judge+fit | 0.800 [0.726, 0.848] | 50% | 0.846 [0.776, 0.917] | 39% |
| judge+fit+newest | 0.819 [0.771, 0.868] | 53% | 0.829 [0.767, 0.890] | 39% |
| judge+reader-v1.0 | 0.730 [0.660, 0.780] | 41% | 0.914 [0.874, 0.945] | 58% |
| judge+reader-v0.5 cred0.75 (pick) | 0.726 [0.658, 0.775] | 38% | 0.811 [0.763, 0.868] | 26% |

On the unbiased slice alone the rule would pick judge+fit cred0.5 (best there:
judge+fit+newest cred0.75, 0.835 [0.810, 0.867]), and desk fit would ship.

#### Foundations

| order | AUC [95% CI] | R@30 [CI] | cited median rank [CI] | top-30 credible [CI] | parts | rule |
|---|---|---|---|---|---|---|
| judge+fit+newest cred0.9 | 0.872 [0.743, 0.960] | 57% [38%, 79%] | 20 [13, 64] | 43% [38%, 48%] | 4 | best AUC |
| judge+fit+newest | 0.867 [0.721, 0.962] | 54% [36%, 73%] | 19 [12, 56] | 22% [18%, 26%] | 3 | tied |
| judge+fit+newest cred0.75 | 0.861 [0.764, 0.938] | 32% [13%, 56%] | 43 [27, 60.5] | 84% [81%, 88%] | 4 | tied, keeps cred |
| judge+fit cred0.9 | 0.847 [0.674, 0.958] | 46% [26%, 70%] | 38 [13, 75] | 46% [42%, 51%] | 3 | tied, keeps cred |
| judge+fit | 0.847 [0.668, 0.961] | 46% [26%, 70%] | 34 [13, 71] | 24% [18%, 28%] | 2 | tied |
| judge+newest cred0.9 | 0.839 [0.769, 0.912] | 38% [19%, 58%] | 54 [24, 105] | 54% [48%, 58%] | 3 | tied, keeps cred |
| judge+fit cred0.75 | 0.836 [0.683, 0.942] | 38% [19%, 59%] | 44 [23.5, 76] | 77% [73%, 80%] | 3 | tied, keeps cred |
| judge+newest | 0.836 [0.753, 0.915] | 30% [10%, 54%] | 52 [29, 105] | 31% [26%, 36%] | 2 | tied |
| judge+newest cred0.75 | 0.834 [0.786, 0.894] | 24% [11%, 41%] | 76 [38, 94.5] | 88% [84%, 92%] | 3 | tied, keeps cred |
| fit+newest cred0.9 | 0.830 [0.713, 0.930] | 38% [22%, 56%] | 41 [26, 126] | 43% [38%, 48%] | 3 | tied, keeps cred |
| fit+newest cred0.75 | 0.826 [0.736, 0.910] | 30% [16%, 49%] | 56 [32, 108] | 78% [73%, 85%] | 3 | tied, keeps cred |
| fit+newest | 0.823 [0.692, 0.932] | 41% [22%, 59%] | 34 [23.5, 115.5] | 24% [19%, 28%] | 2 | tied |
| judge+fit+newest cred0.5 | 0.819 [0.781, 0.868] | 19% [7%, 36%] | 97 [78, 107] | 100% [100%, 100%] | 4 | tied, keeps cred |
| judge+reader-v0.5 | 0.815 [0.756, 0.882] | 22% [10%, 38%] | 78 [38.5, 122] | 78% [69%, 86%] | 2 | tied, keeps cred |
| judge | 0.812 [0.691, 0.921] | 41% [18%, 67%] | 49 [11, 115] | 32% [28%, 36%] | 1 | tied |
| judge+reader-v1.0 cred0.9 | 0.810 [0.718, 0.887] | 24% [9%, 43%] | 79 [52, 126] | 65% [57%, 72%] | 3 | tied, keeps cred |
| judge+reader-v1.0 | 0.808 [0.706, 0.889] | 22% [9%, 38%] | 71 [43.5, 137] | 37% [31%, 42%] | 2 | tied |
| judge+reader-v1.0 cred0.75 | 0.805 [0.741, 0.873] | 16% [5%, 31%] | 83 [48, 104] | 93% [89%, 97%] | 3 | tied, keeps cred |
| fit | 0.805 [0.610, 0.918] | 46% [31%, 61%] | 31 [22, 103] | 21% [17%, 24%] | 1 | tied |
| judge+reader-v0.5 cred0.9 | 0.803 [0.752, 0.864] | 22% [10%, 38%] | 93 [44, 132] | 94% [90%, 97%] | 3 | tied, keeps cred |
| judge+newest cred0.5 | 0.794 [0.746, 0.848] | 16% [7%, 28%] | 106 [74.5, 130] | 100% [100%, 100%] | 3 | PICK |
| judge+fit cred0.5 | 0.794 [0.687, 0.880] | 22% [10%, 37%] | 89 [76, 117.5] | 100% [100%, 100%] | 3 | tied, keeps cred |
| fit+newest cred0.5 | 0.792 [0.749, 0.842] | 16% [5%, 33%] | 93 [90.5, 111] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.75 | 0.781 [0.726, 0.839] | 19% [9%, 30%] | 112 [70, 154] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+reader-v1.0 cred0.5 | 0.775 [0.730, 0.827] | 14% [5%, 24%] | 113 [79.5, 142] | 100% [100%, 100%] | 3 | tied, keeps cred |
| judge+reader-v0.5 cred0.5 | 0.744 [0.675, 0.807] | 19% [9%, 30%] | 147 [108, 177] | 100% [100%, 100%] | 3 | tied, keeps cred |
| shipped | 0.731 [0.600, 0.836] | 24% [3%, 49%] | 116 [31, 199] | 42% [31%, 56%] | 1 | tied, keeps cred, current |
| reader-v1.0 | 0.693 [0.634, 0.755] | 8% [0%, 23%] | 145 [112, 169] | 38% [34%, 42%] | 1 | tied |
| newest | 0.690 [0.590, 0.769] | 11% [0%, 24%] | 153 [100.5, 203] | 38% [30%, 46%] | 1 | tied |
| reader-v0.5 | 0.683 [0.610, 0.762] | 8% [0%, 18%] | 166 [95, 226] | 100% [99%, 100%] | 1 | tied, keeps cred |

Pick: **judge+newest cred0.5**. Best AUC is judge+fit+newest cred0.9 (0.872
[0.743, 0.960]); 30 candidates tie, including the current order; the pick has
100% credible but R@30 16% against 24% for the current order and 57% for the
best.

#### wiki

| order | AUC [95% CI] | R@30 [CI] | cited median rank [CI] | top-30 credible [CI] | parts | rule |
|---|---|---|---|---|---|---|
| judge+newest | 0.906 [0.881, 0.927] | 61% [56%, 69%] | 21 [14, 28] | 45% [42%, 48%] | 2 | best AUC |
| judge+newest cred0.9 | 0.895 [0.872, 0.914] | 58% [50%, 67%] | 25 [20, 30.5] | 59% [56%, 61%] | 3 | PICK |
| judge+fit+newest | 0.892 [0.859, 0.919] | 60% [53%, 68%] | 22 [13, 28] | 34% [31%, 39%] | 3 | tied |
| judge+fit+newest cred0.9 | 0.886 [0.856, 0.911] | 57% [49%, 66%] | 23 [14, 31.5] | 50% [47%, 52%] | 4 | tied |
| fit+newest | 0.868 [0.840, 0.898] | 53% [45%, 65%] | 27 [17, 37] | 29% [25%, 34%] | 2 | tied |
| fit+newest cred0.9 | 0.864 [0.841, 0.893] | 49% [40%, 62%] | 31 [17, 40] | 45% [41%, 48%] | 3 | tied |
| judge+newest cred0.75 | 0.860 [0.842, 0.878] | 41% [36%, 50%] | 36 [30, 45] | 84% [75%, 90%] | 3 |  |
| judge+fit+newest cred0.75 | 0.857 [0.832, 0.879] | 49% [42%, 58%] | 31 [25, 40] | 78% [70%, 82%] | 4 |  |
| fit+newest cred0.75 | 0.843 [0.826, 0.868] | 43% [34%, 55%] | 36 [26, 50] | 71% [64%, 77%] | 3 |  |
| newest | 0.831 [0.800, 0.875] | 41% [30%, 59%] | 41 [24, 53] | 49% [43%, 56%] | 1 |  |
| judge+reader-v1.0 | 0.811 [0.771, 0.850] | 47% [40%, 58%] | 39 [21.5, 49] | 45% [40%, 50%] | 2 |  |
| judge+reader-v1.0 cred0.9 | 0.803 [0.765, 0.841] | 45% [40%, 55%] | 37 [27, 51] | 60% [54%, 65%] | 3 |  |
| judge+fit | 0.795 [0.741, 0.839] | 41% [32%, 53%] | 44 [28, 67] | 27% [23%, 32%] | 2 |  |
| judge+fit cred0.9 | 0.793 [0.741, 0.836] | 42% [35%, 53%] | 45 [28, 65] | 45% [43%, 48%] | 3 |  |
| judge+reader-v0.5 | 0.790 [0.750, 0.831] | 38% [33%, 47%] | 43 [32, 55] | 77% [69%, 83%] | 2 |  |
| judge | 0.788 [0.735, 0.836] | 40% [31%, 54%] | 43 [25, 54] | 44% [39%, 48%] | 1 |  |
| judge+fit cred0.75 | 0.778 [0.733, 0.815] | 37% [30%, 48%] | 45 [32, 54] | 71% [66%, 75%] | 3 |  |
| judge+reader-v1.0 cred0.75 | 0.777 [0.742, 0.812] | 29% [24%, 39%] | 46 [40.5, 56] | 90% [80%, 96%] | 3 |  |
| judge+fit+newest cred0.5 | 0.775 [0.750, 0.802] | 30% [23%, 40%] | 64 [56, 79] | 96% [86%, 100%] | 4 |  |
| judge+newest cred0.5 | 0.773 [0.746, 0.803] | 29% [23%, 38%] | 71 [60, 80.5] | 96% [86%, 100%] | 3 |  |
| judge+reader-v0.5 cred0.9 | 0.771 [0.732, 0.810] | 27% [23%, 37%] | 50 [42, 63] | 88% [80%, 93%] | 3 |  |
| fit+newest cred0.5 | 0.765 [0.738, 0.795] | 27% [21%, 37%] | 65 [52, 79] | 96% [86%, 100%] | 3 |  |
| reader-v1.0 | 0.750 [0.728, 0.779] | 35% [28%, 46%] | 51 [37, 58] | 59% [53%, 65%] | 1 |  |
| judge+reader-v0.5 cred0.75 | 0.741 [0.705, 0.775] | 24% [18%, 34%] | 64 [57, 78] | 96% [86%, 100%] | 3 |  |
| judge+fit cred0.5 | 0.732 [0.695, 0.766] | 26% [20%, 35%] | 68 [52, 76] | 96% [86%, 100%] | 3 |  |
| judge+reader-v1.0 cred0.5 | 0.729 [0.695, 0.761] | 24% [18%, 34%] | 71 [63, 85] | 96% [86%, 100%] | 3 |  |
| fit | 0.723 [0.670, 0.767] | 33% [27%, 42%] | 65 [42.5, 84.5] | 25% [20%, 32%] | 1 |  |
| judge+reader-v0.5 cred0.5 | 0.696 [0.662, 0.728] | 24% [18%, 34%] | 86 [79, 104] | 96% [86%, 100%] | 3 |  |
| reader-v0.5 | 0.694 [0.670, 0.724] | 22% [14%, 34%] | 79 [65, 94.5] | 95% [86%, 100%] | 1 |  |
| shipped | 0.556 [0.497, 0.593] | 19% [12%, 29%] | 127 [78, 141] | 54% [42%, 68%] | 1 | current |

Pick: **judge+newest cred0.9**. Best AUC is judge+newest (0.906), but its
top-30 credible share (45%) is under the current order's (54%); of the 6 ties
only the pick keeps it (59%).

#### The newest 3 bundles with production fields only

No trial overlay and no later traction lookup: what a production builder
reads. Gate as chosen, applied to stored fields. `$PY scripts/desk_replay.py
run --name orders-prod-last3 ... --last-bundles 3`. Coverage counts rows as
the bundle holds them (wiki: one row per area copy).

daily:

| order | AUC [CI] | R@30 | median rank | top-30 credible | rows scored |
|---|---|---|---|---|---|
| shipped | 0.669 [0.618, 0.973] | 77% | 12 | 72% | 152 |
| judge | 0.742 [0.725, 0.883] | 77% | 11.5 | 72% | 152 |
| reader-v0.5 | 0.706 [0.655, 0.973] | 80% | 11.5 | 79% | 152 |
| judge+reader-v0.5 | 0.765 [0.742, 0.980] | 82% | 10.5 | 76% | 152 |
| judge+reader-v0.5 cred0.5 | 0.687 [0.652, 0.917] | 77% | 11.5 | 84% | 152 |

| bundle | rows | judge_score | reader labels | traction | desk fit | credible |
|---|---|---|---|---|---|---|
| 2026-12-04 | 89 | 100% | 100% | 19% | 0% | 84% |
| 2026-12-05 | 38 | 100% | 100% | 26% | 0% | 82% |
| 2026-12-06 | 25 | 100% | 100% | 48% | 0% | 64% |

weekly:

| order | AUC [CI] | R@30 | median rank | top-30 credible | rows scored |
|---|---|---|---|---|---|
| shipped | 0.581 [0.448, 0.708] | 17% | 93.5 | 57% | 696 |
| judge | 0.752 [0.620, 0.815] | 41% | 42.5 | 47% | 657 |
| reader-v0.5 | 0.830 [0.333, 0.831] | 17% | 107 | 59% | 129 |
| judge+reader-v0.5 | 0.757 [0.620, 0.830] | 40% | 40.5 | 50% | 657 |
| judge+reader-v0.5 cred0.75 | 0.782 [0.714, 0.821] | 40% | 37 | 77% | 657 |

| bundle | rows | judge_score | reader labels | traction | desk fit | credible |
|---|---|---|---|---|---|---|
| 2026-W47 | 250 | 92% | 0% | 0% | 0% | 52% |
| 2026-W48 | 230 | 98% | 2% | 43% | 0% | 30% |
| 2026-W49 | 218 | 99% | 58% | 13% | 0% | 95% |

Playbook:

| order | AUC [CI] | R@30 | median rank | top-30 credible | rows scored |
|---|---|---|---|---|---|
| shipped | 0.505 [0.411, 0.644] | 0% | 170 | 61% | 1111 |
| judge | 0.851 [0.796, 0.913] | 21% | 52 | 14% | 1071 |
| fit | - | 0% | 170 | 61% | 0 |
| judge+reader-v1.0 | 0.850 [0.796, 0.913] | 16% | 52 | 13% | 1071 |
| judge+reader-v0.5 cred0.75 | 0.875 [0.829, 0.934] | 37% | 50 | 48% | 1071 |
| judge+fit+newest | 0.752 [0.672, 0.823] | 26% | 64 | 28% | 1111 |

| bundle | rows | judge_score | reader labels | traction | desk fit | credible |
|---|---|---|---|---|---|---|
| 2026-11-10 | 396 | 95% | 0% | 0% | 0% | 36% |
| 2026-11-17 | 381 | 95% | 0% | 0% | 0% | 39% |
| 2026-12-01 | 344 | 99% | 4% | 33% | 0% | 29% |

Foundations:

| order | AUC [CI] | R@30 | median rank | top-30 credible | rows scored |
|---|---|---|---|---|---|
| shipped | 0.849 [0.594, 0.979] | 50% | 39 | 53% | 1665 |
| judge | 0.666 [0.436, 0.982] | 40% | 121.5 | 12% | 1641 |
| fit | - | 50% | 39 | 53% | 0 |
| judge+fit+newest cred0.9 | 0.789 [0.662, 0.933] | 40% | 78 | 30% | 1665 |
| judge+newest | 0.749 [0.581, 0.918] | 20% | 98 | 18% | 1665 |
| judge+newest cred0.5 | 0.896 [0.839, 0.926] | 30% | 47.5 | 100% | 1665 |

| bundle | rows | judge_score | reader labels | traction | desk fit | credible |
|---|---|---|---|---|---|---|
| 2026-11-27 | 846 | 99% | 1% | 9% | 0% | 22% |
| 2026-12-02 | 859 | 99% | 3% | 20% | 0% | 21% |
| 2026-12-04 | 783 | 99% | 17% | 13% | 0% | 25% |

wiki:

| order | AUC [CI] | R@30 | median rank | top-30 credible | rows scored |
|---|---|---|---|---|---|
| shipped | 0.584 [0.565, 0.619] | 18% | 121 | 79% | 939 |
| judge | 0.785 [0.753, 0.805] | 43% | 48 | 33% | 937 |
| newest | 0.791 [0.763, 0.818] | 27% | 63 | 58% | 939 |
| judge+newest | 0.893 [0.859, 0.913] | 54% | 28 | 37% | 939 |
| judge+newest cred0.9 | 0.885 [0.859, 0.899] | 48% | 34 | 50% | 939 |
| judge+fit+newest | 0.893 [0.859, 0.913] | 54% | 28 | 37% | 939 |

| bundle | rows | judge_score | reader labels | traction | desk fit | credible |
|---|---|---|---|---|---|---|
| 2026-12-03 | 776 | 100% | 12% | 22% | 0% | 33% |
| 2026-12-04 | 905 | 100% | 35% | 18% | 0% | 33% |
| 2026-12-07 | 1206 | 100% | 67% | 48% | 0% | 38% |

Desk fit has 0% coverage in production (never asked there), so a `fit` order
falls back to the bundle order. Reader labels cover the newest daily bundles
fully, and the knowledge desks only partly (Playbook 0 to 4%, Foundations 1 to
17%, wiki 12 to 67%): there a judge+reader combo is mostly the judge score
(inferred from coverage).

### Step 3: must_consider

Top-K on the chosen order, K = today's size (daily 6, weekly 10, the knowledge
desks 8), today's judge floor (0.6); with or without requiring credibility,
and excluding filed stories on the desks that file (Foundations, wiki).
"Today's" credible share is the must_consider lists the desks shipped, pooled
over the bundles that have one. `mc-today-reader` replays today's daily and
weekly rule (deck_reader on reader score, vouch 0.5) for comparison; the rule
does not choose among it.

daily (today: 8 of 10 cited, 80% credible, 5 bundles):

| must_consider | per bundle | precision [CI] | cited/listed | credible [CI] | already filed |
|---|---|---|---|---|---|
| mc-shipped | 1.0 | 80% [62%, 100%] | 8/10 | 80% [43%, 100%] | 0% |
| mc-top | 6.0 | 68% [50%, 87%] | 41/60 | 93% [83%, 100%] | 0% |
| mc-top-cred | 5.8 | 69% [54%, 84%] | 40/58 | 100% [100%, 100%] | 0% |
| mc-today-reader | 4.0 | 75% [61%, 87%] | 30/40 | 98% [91%, 100%] | 0% |
| mc-today-reader-cred | 3.9 | 74% [59%, 87%] | 29/39 | 100% [100%, 100%] | 0% |

Pick: **top 6, credible only** (69% precision, 100% credible). Both top-6 rules
clear 80% credible; the credible-only one has the higher precision by one
citation.

weekly (today: W49 only, 3 of 3 cited, 100% credible):

| must_consider | per bundle | precision [CI] | cited/listed | credible [CI] | already filed |
|---|---|---|---|---|---|
| mc-shipped | 0.3 | 100% [100%, 100%] | 3/3 | 100% [100%, 100%] | 0% |
| mc-top | 10.0 | 63% [55%, 74%] | 63/100 | 100% [100%, 100%] | 0% |
| mc-top-cred | 10.0 | 63% [55%, 74%] | 63/100 | 100% [100%, 100%] | 0% |
| mc-today-reader | 10.0 | 61% [51%, 74%] | 61/100 | 100% [100%, 100%] | 0% |
| mc-today-reader-cred | 10.0 | 61% [51%, 74%] | 61/100 | 100% [100%, 100%] | 0% |

Pick: **top 10** (63% [55, 74], 100% credible). Requiring credibility gives the
same lists.

Playbook (today: no shipped must_consider in the 10 bundles):

| must_consider | per bundle | precision [CI] | cited/listed | credible [CI] | already filed |
|---|---|---|---|---|---|
| mc-shipped | 0.0 | - | 0/0 | - | - |
| mc-top | 8.0 | 9% [1%, 16%] | 7/80 | 100% [100%, 100%] | 0% |
| mc-top-cred | 8.0 | 9% [1%, 16%] | 7/80 | 100% [100%, 100%] | 0% |

Pick: **top 8** (9% [1, 16]). No credibility bar exists; requiring it changes
nothing.

Foundations (today: 12-04 only, 1 of 3 cited, 100% credible):

| must_consider | per bundle | precision [CI] | cited/listed | credible [CI] | already filed |
|---|---|---|---|---|---|
| mc-shipped | 0.3 | 33% [33%, 33%] | 1/3 | 100% [100%, 100%] | 0% |
| mc-top | 8.0 | 4% [0%, 8%] | 3/80 | 100% [100%, 100%] | 1% |
| mc-top-cred | 8.0 | 4% [0%, 8%] | 3/80 | 100% [100%, 100%] | 1% |
| mc-top-exfiled | 8.0 | 4% [0%, 8%] | 3/80 | 100% [100%, 100%] | 0% |
| mc-top-exfiled-cred | 8.0 | 4% [0%, 8%] | 3/80 | 100% [100%, 100%] | 0% |

Pick: **top 8** (4% [0, 8]); excluding filed stories and requiring credibility
change no precision.

wiki (today: 3 bundles, 3 of 21 cited, 100% credible, 52% already filed):

| must_consider | per bundle | precision [CI] | cited/listed | credible [CI] | already filed |
|---|---|---|---|---|---|
| mc-shipped | 2.1 | 14% [0%, 25%] | 3/21 | 100% [100%, 100%] | 52% |
| mc-top | 8.0 | 41% [36%, 46%] | 33/80 | 78% [68%, 85%] | 0% |
| mc-top-cred | 8.0 | 32% [26%, 39%] | 26/80 | 100% [100%, 100%] | 0% |
| mc-top-exfiled | 8.0 | 41% [36%, 46%] | 33/80 | 78% [68%, 85%] | 0% |
| mc-top-exfiled-cred | 8.0 | 32% [26%, 39%] | 26/80 | 100% [100%, 100%] | 0% |

Pick: **top 8 not filed, credible only** (32% [26, 39], 100% credible). Without
the credibility requirement precision is 41% but credibility falls to 78%,
under today's 100%. The gate already removes filed stories, so "not filed" is
redundant here.

### Step 4: desk fit

No pick uses `desk_fit`, so no desk-fit question ships (rule 4). See
"Ambiguous or surprising", items 1 and 3.

### Step 5: HN floor exemption (daily, weekly)

Floor as in production: community stories with under 10 HN points at 12 hours
or older leave the bundle. Exemptions: a known publisher's URL, a judge_score
bar (0.05 to 0.95), or either. The exemption is a relaxation: pick the one that
removes the most rows with no citation lost, then lower the judge bar one 0.05
notch. Gate as chosen in step 1. `hn_rule.py`.

| data | daily: no exemption | daily: strictest no-loss, then pick | weekly: no exemption | weekly: strictest no-loss, then pick |
|---|---|---|---|---|
| build-time points, stored judge | 52 removed, 4 / 135 lost | judge >= 0.85 (42), pick judge >= 0.80: 37 / 443 (8.4%), 0 lost | 77 removed (W48 only), 4 / 369 lost | publisher or judge >= 0.90 (57), pick publisher or judge >= 0.85: 46 / 2,253 (2.0%), 0 lost |
| build-time points, live judge | 52, 4 lost | judge >= 0.85 (41), pick judge >= 0.80: 34 (7.7%), 0 lost | 77, 4 lost | publisher or judge >= 0.90 (55), pick publisher or judge >= 0.85: 39 (1.7%), 0 lost |
| points looked up 2026-12-08, stored judge | 51, 4 lost | judge >= 0.85 (41), pick judge >= 0.80: 36 (8.1%), 0 lost | **817 removed (36%), 103 / 369 lost (28%)** | no exemption loses no citation (best: publisher or judge >= 0.50, 177 removed, 5 lost) |
| points looked up 2026-12-08, live judge | 51, 4 lost | judge >= 0.85 (40), pick judge >= 0.80: 33 (7.4%), 0 lost | 817, 103 lost | judge >= 0.15 (36), pick judge >= 0.10: 22 (1.0%), 0 lost, all in W40 to W43 |

Weekly loss by bundle with looked-up points and no exemption (removed / lost):
W40 35/3, W41 33/1, W42 42/1, W43 44/3, W44 116/25, W45 136/19, W46 144/22,
W47 114/22, W48 153/7.

**Decision.** Daily: exempt judge_score >= 0.80; no publisher exemption (adding it keeps 3
more rows and saves no citation, so the stricter rule without it wins).
The same answer holds in all four data sets. Weekly: the floor loses
citations in all 9 bundles where it can act; the only exemption with no
loss is a judge bar of 0.15, so the pick is judge_score >= 0.10, which removes
1% of rows. In effect: no HN floor on weekly. On W48 alone (the one bundle
with build-time points) the answer would be "known publisher or judge_score
>= 0.85".

Why the looked-up points count (inferred): a story's points only grow, so a
story under 10 points on 2026-12-08 was under 10 when its bundle was built,
and the 12-hour age test uses the same build time. The loss with looked-up
points is therefore a lower bound on the loss with build-time points, for
bundles built without the floor. Daily bundles from 12-02 on and weekly from
W49 on were built with the floor, so the stories it removed are absent and
cannot be measured.

### Ambiguous or surprising

1. **The Playbook judge floor fails on the unbiased slice.** On the 5
   bundles before the agent was told to use the judge fields, floor 0.80 loses
   9 of 34 citations and 0.85 loses 15 of 34; on the 5 later bundles both lose
   0 of 31 (measured, table above). The earlier offline gate (four categories
   + 0.80) loses 11 of 34. The judged slice's agreement with the judge is the
   instruction at work (inferred). The judged slice also inflates judge AUC
   (0.871 judged against 0.742 unbiased).
2. **The credibility tiebreak dominates the order pick.** Bundle-bootstrap AUC
   CIs are wide (Foundations best: [0.743, 0.960]; Playbook: [0.774, 0.897]),
   so most candidates tie, and the rule then takes the highest credible share.
   The picks trade recall for credibility: Foundations R@30 16% against 57%
   for the best and 24% for the current order (median cited rank 106 against
   20 and 116); Playbook R@30 32% against 49%. On Foundations and the wiki the
   agent cites rows that are less credible (35% and 33% of cited rows) than
   the current top 30 (42% and 54%), so "keep credibility" pushes against
   relevance there (measured shares; `cred_cited` in `orders-live`). The
   overlap test uses marginal CIs, not the paired difference, which makes ties
   more likely (inferred).
3. **Desk fit wins on the unbiased Playbook slice but not pooled.** Fit alone
   (0.790) beats judge (0.742) on the `pre_judge` slice, and the rule on that
   slice alone picks judge+fit cred0.5. Pooled with the judge-steered slice,
   judge combos win. The plan names the unbiased slice for the gate step only;
   it does not say which slice decides orders. Foundations' best AUC also uses
   fit (judge+fit+newest cred0.9), but it loses the credibility tiebreak.
4. **"Each also with a credibility factor".** Read as the combinations only
   (strict, used here). Read as every candidate (broad), the rule picks
   `judge cred0.5` on weekly (0.789), Playbook (0.772) and Foundations (0.777);
   daily and wiki do not change (`order_rule.py`, `[broad]` lines).
5. **Step 1 ties and no-op floors.** On Playbook, floor 0.10 without the
   verdict drop and the verdict drop with floor 0, 0.05 or 0.10 all remove the
   same 407 rows; the tiebreak keeps the gate that is still strictest after
   the margin step, so the pick includes today's verdict drop and a 0.05 floor
   that removes nothing more. On daily the strictest floors (0.05, 0.10) remove
   no row; read as no gate.
6. **Live and stored judge fields disagree enough to move one notch.** Re-judge
   agreement is high (median |difference| 0.01 per desk; 5 to 11% of rows move
   more than 0.1; verdicts differ on 2 to 5%), but the wiki floor 0.50 that
   loses nothing live loses 3 of 165 citations on the stored fields that
   production reads. One 0.05 notch of margin does not cover a re-judge.
7. **Today's weekly verdict drop costs citations.** The live judge marks 16 of
   the 158 unbiased weekly citations (W40 to W43) `drop`, mostly
   `business_policy` news (DeepSeek funding, US bans, Anthropic policy
   posts). Stored weekly rows from W44 on hold no `drop` verdict, so the bundle
   builder already removes them (inferred). The weekly agent cited such stories
   whenever it could see them.
8. **The HN floor costs the weekly recap.** See step 5: at least 103 of 369
   weekly citations (28%) were HN stories that never reached 10 points; the
   earlier estimate (4 of 29 on W48) used a store that began on 11-24.
9. **must_consider baselines are thin.** Playbook shipped none, so it has no
   credibility bar; weekly and Foundations rest on one bundle (3 entries
   each). K was fixed at today's sizes, not searched. On daily, today's reader
   rule replayed (75% precision) beats both top-K rules (68% to 69%), with
   overlapping CIs; the rule only compares top-K rules on the chosen order.
   Foundations top 8 lists 3 cited stories in 80 entries.
10. **Credibility in production.** The credibility factor reads traction, but
    production traction covers 0 to 48% of rows on the newest bundles; the
    2026-12-08 lookup used here holds arXiv acceptance and upvotes that had weeks
    to accrue; a production build sees a new row's traction when it is hours
    or days old (inferred). On the newest 3 wiki
    bundles with production fields the pick's top-30 credible share is 50%
    against 79% for the current order, so the "keeps credibility" condition
    holds over 10 bundles but not on the newest 3. On daily's newest 3, the
    0.5 factor lowers AUC from 0.765 (judge+reader-v0.5) to 0.687.
11. **Harness definitions.** Credible now follows the site's vouch rule; the
    traction merge takes the larger count; orders are scored on each desk's
    chosen gate and without the HN floor.
