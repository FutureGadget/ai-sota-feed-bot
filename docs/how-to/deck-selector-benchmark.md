# Replay and grade the deck selector

The deck selector (`pipeline/deck_select.py`, `config/decks.yaml`) picks a
recap shortlist from the Jev-judged candidate pool. This runbook replays it
against published recaps, produces label files for owner grading, and scores
both lists once they are graded. Plan:
`docs/exec-plans/active/2026-10-29-deck-candidate-selector.md`.

## 1. Replay

```bash
python3 scripts/deck_replay.py --deck daily --from 2026-10-24 --to 2026-10-27 --packet
python3 scripts/deck_replay.py --deck weekly --week 2026-W44 --packet
```

Each window rebuilds the judged candidates (`pipeline/deck_candidates.py`:
the committed `data/quality/pool/` files plus a backfill from
`data/processed/judgments.json`, run snapshots and `data/raw`), joins the
served Brief ledger (`data/brief/`) as `in_brief`, applies the bundle
builder's filters, and runs the selector at the published recap's size. The
pool remains the recall superset; `in_brief` is a small utility lift for
stories the reader could actually have seen.
Judge fields exist from 2026-10-24 onward; earlier windows have no scores to
replay.

The report goes to `data/quality/deck_benchmark/runs/<deck>-<stamp>/`
(`report.md`, `report.json`; gitignored):

- **Funnel**: Jev keeps in the deck's item types -> in any feed edition -> in
  the recap bundle -> in the published recap, and keeps in the shortlist.
- **Published vs selector**: overlap, top sources, and silver must-cover
  recall (multi-source stories and storyline members). Silver favors the
  selector, which scores coverage, and is tiny on single days; it is a smoke
  test, not the benchmark.
- **Labeled metrics** once grades exist.

## 2. Grade

`--packet` writes `data/quality/deck_benchmark/labels/<deck>-<window>.json`
with every story either list picked. For each story:

| field | value |
|---|---|
| `grade` | `2` must-read (the recap is wrong without it), `1` useful, `0` should not be in the recap |
| `same_as` | `story_id` of another story in the file about the same event, else `null` |
| `note` | optional |

`picked_by` says which list chose it. Stories both lists picked are prefilled
with grade `1`; change them only when that is wrong. Disagreements are `null`
and are the ones to grade. Grade the story, not the list: open the URL when
the title is not enough.

Rerunning `--packet` appends new stories and never changes an existing grade.

## 3. Score

Rerun the same replay command. The report adds, for both the published recap
and the selector at the same K:

- **must-cover recall@K**: share of grade-2 stories in the list. This is the
  recall guard; the selector must not lose to the published recap here.
- **alpha-nDCG@K** (alpha 0.5): graded relevance with a discount for repeat
  cards about one event (`same_as`). This is the quality metric.
- **grade sum** and **drops** (grade-0 cards in the list).

Ship gate for turning the selector on for a deck: must-cover recall@K no worse
than the published recap and alpha-nDCG@K better, over the graded windows.

## 4. Tune

Change `config/decks.yaml` (weights, `min_utility`, `max_per_source`, role
and category caps), rerun step 1, and compare. The bench in each selection
names the constraint that kept a story out (`source_cap:<source>`,
`role_cap:<role>`, `category_cap:<category>`, `budget`, `below_min_utility`),
so a binding cap is visible without reading the solver.

## Bundle flag

`build_daily_input.py --selector` and `build_weekly_input.py --selector` add a
`selection` object (shortlist, bench, diagnostics) to the bundle. `articles`
and every other field are unchanged, and the recap skills do not read
`selection` yet.

## Setwise comparison against the owner grades

`scripts/setwise_eval.py` tests whether ranking stories against each other
separates the graded stories better than Jev's pointwise `judge_score`. It
puts each graded story in about four groups of eight, asks Claude to rank each
group (`pipeline/setwise.py`), fits Bradley-Terry scores per day, and prints
AUC for useful (grade 1-2) against not-for-the-recap (grade 0), per day and
pooled, next to Jev's AUC on the same stories.

```bash
python3 scripts/setwise_eval.py                          # claude-sonnet-5-5
python3 scripts/setwise_eval.py --model claude-haiku-5-5 --rounds 6
```

It needs the translator's Anthropic credentials and records spend in
`data/i18n/translation_spend.json`.

Without local credentials, use the on-demand workflow. It authenticates with
the repository's workload identity, which works only on `main`, commits
nothing, and puts the per-day and pooled lines in the run summary and the
report in a `setwise-eval` artifact. Its spend is printed and not added to
the committed ledger:

```bash
gh workflow run setwise-eval.yml -f model=claude-sonnet-5-5 -f rounds=4
gh run list --workflow setwise-eval.yml --limit 1
```
 The 70 graded stories take 44 calls
(well under $1 on Sonnet). The report goes to
`data/quality/deck_benchmark/runs/setwise-<stamp>/report.json` (gitignored).

Read the pooled line first. Jev scored AUC 0.53 on these grades
(decision log, 2026-10-29). Wire setwise scores into anything only if they
clear Jev clearly on the pooled AUC and on most days. With 12 grade-0 stories,
a difference of a few points is noise.

## Desk replay: the five editor desks against what their agent cited

`scripts/desk_replay.py` measures the input bundles of all five editor desks
(daily, weekly, Playbook, Foundations, wiki) against what each desk's agent
published from them. `deck_replay.py` above replays the selector over a pool
rebuilt from today's artifacts, for the two recap decks; this tool reads the
bundles as they were committed, so it measures what the agent was shown. It
never calls the network.

```bash
python3 scripts/desk_replay.py pairs --last 10        # all desks, or --desk wiki
python3 scripts/desk_replay.py run --name baseline     # every file in variants/
python3 scripts/desk_replay.py run --name trial-a --trial data/quality/desk_trial/a/answers.json
python3 scripts/desk_replay.py compare baseline trial-a --desk playbook --slice judged
python3 scripts/desk_replay.py run --name production --variant production --variant my-change.yaml
```

**Pairs.** `pairs` takes the last N bundle and output pairs of each desk from
git history into `data/quality/desk_benchmark/cache/<desk>/` (gitignored;
`--refresh` rebuilds). A story is cited when the output names it:

| desk | bundle | cited |
|---|---|---|
| daily, weekly | `data/<desk>/input/<id>.json` in the commit that added the recap | the recap's cards |
| Playbook | `data/playbook/input/<date>.json` in the commit that added the edition | cards with a `source_url` or `source_sid` |
| Foundations | the dated bundle in a `foundations:` commit | evidence entries that commit added to concept pages |
| wiki | `data/wiki/input/latest.json` in a `wiki:` commit | `evidence` sids of the entries that commit added |

Rows match a citation by the sid of the normalized URL, the sha256 of the raw
URL, the normalized URL, or the row's `sid`/`source_sid`. Each pair joins the
reader labels and first sightings of the judged pool at HEAD (labels exist
from 2026-12-04) and the traction and HN stores as they were at the pair's
commit.

**Variants.** A file in `data/quality/desk_benchmark/variants/` holds one
variant (a mapping with `name`) or `defaults` plus a `variants` list. Each
variant may override any section per desk under `desks.<desk>`, and `only`
limits it to some desks. Unknown keys are refused.

| section | keys |
|---|---|
| `gate` | `exclude_categories`, `drop_verdicts`, `release_exempt` (a release row skips the verdict and floor rules), `min_judge_score` (unjudged rows stay), `drop_unjudged`, `drop_unlabelled` (keep only rows with reader labels, to compare orders on the same rows), `exclude_filed` (`filed_in`/`cited_in`) |
| `hn_floor` | `min_points` (0 or `off` turns it off), `min_age_hours`; the rule is `deck_bundle.apply_hn_floor` at the bundle's build time. `exempt_publisher` keeps a URL on a `score.vouch.publishers` site and `exempt_judge` a row with judge_score at or above the bar |
| `wiki_rows` | `story` (first area copy) or `area` (every copy) |
| `order` | `by`: `shipped`, `newest`, `judge_score`, `reader_score`, `desk_fit`, `combo`; `then` for rows with no score (`shipped`, `newest`, `judge_score`); `vouch` (the unvouched factor) and `stale` for `reader_score`; `weights` for `combo` (weighted mean of within-bundle percentiles over the parts a row has; a row with none goes to `then`); `credibility` (null, or the share of its percentile score a row that is not credible keeps, such as 0.5) |
| `must_consider` | `rule`: `shipped` (the bundle's own list), `top` (the production rule: the first rows of the variant's order with a score) or `reader` (the retired `deck_reader` rule: labelled, not `noise`, `reader_score` at least 0.35); `k`, `min_score`, `judge_floor` (default: the desk's `desk_order` values), `exclude_filed`, `require_credible` |

The grids under `variants/experiments/` (`exp1-gates.yaml` to `exp6-daily.yaml`) are not in the
default run; pass one with `--variant`. `report.json` also counts `mc_filed`, the
must_consider entries a desk has already filed.

**Trial overlay.** `--trial` reads `data/quality/desk_trial/<name>/answers.json`
(rows keyed by `judged_pool.normalize_url`). A `gate` block replaces
`judge_score`, `judge_verdict` and `judge_category`, a `reader` block replaces
the labels, and `desk_fit.<desk>` feeds the `desk_fit` order. A missing or null
block was not asked and leaves the bundle value; a row with no trial desk fit
takes the `desk_fit` of its judged pool row, as production does. Later files win.
`--min-trial-coverage 0.5` keeps only bundles the trial covers.
`--trial-blocks reader,desk_fit` lays only those blocks, so the gate reads the
judge fields production stored. `--traction data/quality/desk_trial/<name>/traction.json`
merges a later traction lookup into each row's traction (the larger count wins;
nulls are ignored), for credibility, the vouch factor and the HN floor.
`--last-bundles 3` replays only the newest bundles of each desk. Each report
lists per bundle the rows with a judge score, reader labels, traction, desk fit
and credibility.

**Report.** `run` writes `report.json` and `report.md` to
`data/quality/desk_benchmark/runs/<name>/` (gitignored), per desk and
variant, pooled and per bundle, with 95% intervals from 1000 seeded bundle
resamples (the same draws for every variant):

- rows and characters kept, cited stories lost to the gate;
- median and p90 rank of the cited stories, recall@10/30/50 (a lost story is a miss);
- AUC of the ordering score, cited against uncited, within each bundle (`AUC`)
  and across bundles (`AUC pooled`), over the rows the order scores;
- must_consider size and precision (share cited);
- credibility: the share of the top 30 and of must_consider that is credible,
  and the same share among cited stories. Credible is the site's vouch rule
  (`reader_rank.vouch_factor` is 1): a source role outside `score.vouch.roles`,
  a URL on a `score.vouch.publishers` site, or traction at a
  `score.vouch.signals` threshold.

Slices: `pre_judge` (bundle rows with no judge fields; Playbook before
2026-10-27, weekly before 2026-W44), `judged`, and `labelled` (at least half
the stories carry reader labels). Read reader orders on `labelled` bundles:
elsewhere they are mostly their `then` fallback.

**The production variant.** `--variant production` is `config/decks.yaml`
`desk_order` as a variant: each desk's gate, HN floor (missing keys: 12 hours,
no exemptions), `combo` of its order parts with equal weights, `then: newest`,
its credibility factor, and `must_consider` `rule: top` with the desk's `k`,
`judge_floor`, `require_credible` and `exclude_filed`. It is built from the
same block `pipeline/desk_order.py` reads, and `tests/test_desk_replay.py`
checks that its order and `must_consider` equal `desk_order`'s on a fixture
bundle of every desk. Name it next to a variant file to compare a change with
what ships. Its numbers on the 10 pairs per desk, with the live trial and the
traction lookup, are in `data/quality/desk_benchmark/decisions-2026-12-08.md`
("The settled spec replayed end to end"); they reproduce exactly except AUC in
the fourth decimal, because the replay rounds `reader_score` to 4 decimals as
the Brief stores it. Since round 2
(`data/quality/desk_benchmark/decisions-2026-12-08-round2.md`) Foundations has
`k: 0`, so its row shows `MC n` 0 and `MC prec` `-` and its other numbers are
unchanged (AUC 0.853, top-30 credible share 81% with the live trial and the
traction lookup).

**Check a rebuilt bundle.** After a change to a desk builder, rebuild the
newest bundle of each desk for the window of its newest committed bundle (the
judged pool keeps 14 days), then:

```bash
git show <commit>:data/daily/input/2026-12-07.json > /tmp/committed-daily.json
python3 scripts/desk_replay.py check data/daily/input/2026-12-07.json \
  --cited-from data/daily/2026-12-07.json --committed-bundle /tmp/committed-daily.json
```

`--cited-from` takes the committed output, repeatable: a recap or Playbook
edition JSON, or wiki entry and Foundations concept markdown (their
`evidence`). `--desk` names the desk when the bundle is not under
`data/<desk>/input/`. The command reads the judged pool for the bundle's
`desk_order.pool_days`, prints one `desk_check desk=<d> check=<name>
value=<v> ok=<bool>` line per check and `desk_check_done desk=<d>
failed=<names|none>`, and exits 1 when a check fails:

| check | passes when |
|---|---|
| `order_matches` | the bundle's rows are in the order the production variant gives them, and the gate and floor would remove nothing more |
| `must_consider_matches` | `must_consider` equals the recomputed list |
| `judge_share` | at least 90% of rows carry `judge_score` |
| `credible_share` | every row carries `credible` |
| `no_importance` | no `importance` key on the bundle or a row |
| `label_share` (daily) | at least 90% of rows carry reader labels |
| `desk_fit_share` (Playbook, Foundations) | reported only; with `--desk-fit-settled` (the hourly pass has covered the window's 14 days) at least 80% of rows have desk fit in the pool |
| `wiki_one_row_per_story`, `wiki_no_filed_row`, `wiki_rows_have_areas` (wiki) | one row per sid, no `filed_in`, `areas` on every row |
| `rebuilt_auc` | reported: AUC of the cited stories under the bundle's order |
| `lost` (with `--committed-bundle`) | no cited story in the committed bundle is missing from the rebuilt one |
| `committed_auc` (with `--committed-bundle`) | the rebuilt AUC is above the committed bundle's |

The 2026-12-08 baseline reproduced the earlier offline review exactly: cited
share daily 30.5%, weekly 16.4%, Playbook 2.0%, Foundations 0.47%, wiki 4.6%
(`baseline`); judge_score AUC pooled on judged bundles Playbook 0.889,
Foundations 0.874, wiki 0.733, daily 0.715 (`order-judge`); and on judged
Playbook and Foundations bundles, `gate-category` removes 18.6% and 10.2% of
rows and `gate-category-floor` 50.8% and 32.9%, losing no cited story.
