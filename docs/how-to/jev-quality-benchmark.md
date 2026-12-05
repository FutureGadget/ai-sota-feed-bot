# Test Jev as a feed quality judge

This runbook covers the small benchmark in
`data/quality/benchmark/`. The goal is to decide whether Jev is a useful
coarse quality gate before it touches the production feed.

## 1. Review the labels first

Open `data/quality/benchmark/labels.md` and read the 50 rows. The labels are
assistant-authored and provisional. Correct any row where the expected label
is wrong, especially:

- a corporate announcement that actually contains a useful engineering change
- a search result that is a genuine scoop rather than SEO
- a practitioner post that is off-mission despite the source
- a research paper that is too niche for the platform-engineering lens

Edit `data/quality/benchmark/items.json` directly, then regenerate the table:

```bash
python3 scripts/build_quality_benchmark.py
```

If you change the excerpt or add an item, keep the `id`, `slice`, `expected`,
and `expected_label` fields. The benchmark runner uses those fields.

## 2. Validate the harness without Jev

```bash
python3 pipeline/quality_benchmark.py run \
  --provider fixture \
  --scores data/quality/benchmark/fixture_scores.json
```

This proves the report, metrics, and review packet work. The fixture is
synthetic; the report labels it as such. Run the deterministic baseline too:

```bash
python3 pipeline/quality_benchmark.py run --provider heuristic
```

The heuristic is a source/title rule, not a judge. It exists to give Jev a
bar to beat on the same labels. Because the labels are assistant-authored,
the heuristic may share some of the label author's biases; treat it as a
sanity baseline, not an independent gold standard.

## 3. Configure the provider

The recommended path is OpenRouter's System One API. OpenRouter exposes Jev as
a typed decision model, not a chat model:

```text
POST https://openrouter.ai/api/v1/systemone
{
  "model": "jev-1.14",
  "state": "Title: ...\nSource: ...\nExcerpt: ...",
  "questions": {
    "keep":              { "type": "noul", "instructions": "Does this item belong in the default Brief?" },
    "platform_relevant": { "type": "noul", "instructions": "Is it platform/agent engineering rather than a domain application?" },
    "release_lane":      { "type": "noul", "instructions": "Is it a routine release note or bare version bump?" },
    "corporate_marketing": { "type": "noul", "instructions": "Is it a marketing or corporate announcement without a concrete change?" }
  }
}
```

Each `noul` question returns `answers.<id>.noul`. The benchmark uses `keep` as
the primary score and the other three as hard gates: a high `release_lane` or
`corporate_marketing`, or a low `platform_relevant`, clamps the item to a low
score. This hybrid beat both the single-question prompt and the heuristic
baseline in the 2026-10-24 run.

Export the key:

```bash
export OPENROUTER_API_KEY="..."
# optional overrides
export OPENROUTER_SYSTEMONE_ENDPOINT="https://openrouter.ai/api/v1/systemone"
export OPENROUTER_JEV_MODEL="jev-1.14"
```

`config/judge.yaml` already contains the hybrid setup:

```yaml
provider: openrouter
openrouter:
  endpoint: https://openrouter.ai/api/v1/systemone
  model: jev-1.14
  api_key_env: OPENROUTER_API_KEY
  score_mode: hybrid
  use_holistic_keep: true
  questions:
    platform_relevant: { type: noul, instructions: "..." }
    release_lane:      { type: noul, instructions: "..." }
    corporate_marketing: { type: noul, instructions: "..." }
  hybrid:
    primary: keep
    drop_if_above:
      release_lane: 0.6
      corporate_marketing: 0.7
    drop_if_below:
      platform_relevant: 0.35
    gate_score: 0.1
```

Use `jev-1.13` if you want the exact version Hamel Husain tested; `jev-1.14`
is the current release. The bare ID is mapped to `typesafe/jev-1.14` by
OpenRouter. Jev's OpenRouter listing shows a 262,144-token context and
$0.042 per million input tokens, so the benchmark's 2,500-character excerpts
are far below the limit.

If you have direct TypeSafe Decisions API access, fill the top-level
`endpoint` and `JEV_API_KEY`, then use `--provider jev`. That path sends the
structured `version` / `question_id` / `type` / `instructions` / `criteria`
request from Hamel's example.

Inspect the exact requests before spending on a run:

```bash
python3 pipeline/quality_benchmark.py run --provider openrouter --request-only
```

This writes one JSON payload per item to `runs/openrouter-<timestamp>/requests/`.
Send one manually to the API and check the response shape.

## 4. Run Jev

```bash
python3 pipeline/quality_benchmark.py run --provider openrouter
```

The runner caches every response under `data/quality/cache/openrouter/` by
payload hash, so reruns and threshold changes do not make new API calls. It
prints:

```text
BENCHMARK_OK provider=openrouter items=50 auc=... precision=... recall=... f1=...
threshold=... brier=... ece10=... false_pos=... false_neg=... report=...
```

## 5. Read the report

Open `data/quality/benchmark/runs/<provider>-<timestamp>/report.md`.

- **AUC** measures ranking quality, not calibration.
- **Brier** and **ECE(10)** measure probability calibration. A judge can
  rank well and still be badly calibrated.
- **At 0.50** is the default threshold. Do not ship on it.
- **Tuned** is the threshold chosen from the sweep. The runner prefers a
  threshold that clears 80% precision and 80% recall when one exists.
- **By slice** shows where the judge fails. A good overall F1 can hide a
  collapsed `search_seo` or `off_topic_domain` slice.
- **Review** points to `review.md`.

For the feed, precision matters more than recall. A junk card costs a story
slot; a missed good post costs one item. A reasonable first policy is a
high-precision drop threshold plus a gray band for a generative judge.

## 6. Adjudicate the review packet

Open `review.md`. It lists:

- false positives: Jev kept, the label says drop
- false negatives: Jev dropped, the label says keep
- ambiguous scores in the 0.35-0.65 band

For each case, mark one:

- `label_error`: the benchmark label is wrong. Fix `items.json` and rerun.
- `judge_error`: the label is right and Jev is wrong. Record the failure mode.
- `ambiguous`: the item is genuinely borderline; leave it for the owner.

The packet is deliberately compact and includes the title, source, score,
expected label, rationale, URL, and a 700-character excerpt. It is designed
to be pasted into a chat with the assistant for a second opinion.

## 7. Decide

The Jev 1.14 runs are recorded in
`docs/status/jev-quality-benchmark-2026-10-24.md` (v1 baseline) and
`docs/status/jev-quality-recalibration-2026-10-26.md` (feed-quality-v2). The
v1 hybrid four-question gate scored AUC 0.969, F1 0.927 at 0.25, Brier 0.095,
ECE 0.114. The v2 recalibration added an evidence floor, an evidence-aware
store key, and hard-positive examples for availability/price/API changes; it
scores AUC 1.000, F1 1.000 at 0.35, Brier 0.024 on the same 50 items, 50
requests for about $0.003.

Treat the perfect v2 score as partly in-sample: the rubric examples were
adjusted on these same labels. The next step is a fresh labeled week, not a
larger claim. The production operating point is 0.35
(`config/judge.yaml -> ranking.keep_at`,
`config/ranking.yaml -> judge_ranking.headroom_min_score`).

Jev is worth wiring into the pipeline only if all of these hold:

- it beats the heuristic baseline on the same labels;
- it clears the precision and recall floors at a usable threshold;
- it holds up on the hard slices (`first_party_marketing`, `search_seo`,
  `off_topic_domain`);
- Brier and ECE are acceptable, or a calibration step fixes them;
- the false positives and false negatives in the review packet are mostly
  judge errors we can tolerate, not systematic failures.

If it passes, the next step is shadow mode in the pipeline: score candidates,
log the verdict, and do not change ranking until a larger reviewed sample
confirms the threshold. If it fails, the harness still gives us a labeled set
for a different decision model or a generative judge.

## Troubleshooting

- `openrouter_not_configured`: export `OPENROUTER_API_KEY`.
- `jev_not_configured`: for the direct provider, set `endpoint` and export the
  key named by `api_key_env`.
- `No noul probability in System One response`: inspect the cached raw
  response under `data/quality/cache/openrouter/`; the expected shape is
  `answers.<question_id>.noul`.
- `openrouter_http_429` / `jev_http_429`: the runner retries with backoff.
  Reduce concurrency or wait.
- A short excerpt: search results and some first-party feeds only expose a
  teaser. The benchmark keeps the title and teaser rather than inventing
  body text. This is a fair representation of what the live gate would see.

## Opinion (X post) benchmark

A post from a watched X account (`type: opinion`) is judged by its own
rubric, `rubrics.opinion` in `config/judge.yaml` (`opinion-quality-v1`). It
asks whether a platform or agent engineer would learn something from the
post or change a decision after reading it, plus a `filler` gate (chatter,
thanks, jokes, hiring, event logistics, promotion with no claim) and the
article rubric's `platform_relevant` question, which gates nothing here.
Every other item type keeps the article rubric unchanged.

The labeled set is `data/quality/benchmark/opinion_items.json`: every post
browsed from 2026-11-28 to 2026-12-04 (155), rebuilt with the collector's
`collect_from_x_watch` so `excerpt` is exactly the text the judge reads (the
post, then the quote, link card and thread). Each row has `expected`
(`keep`/`drop`), a `slice` (`take`, `first_hand`, `pointer`; `chatter`,
`promo`, `bare_share`, `off_lens`, `hype`, `listicle`, `event_hiring`,
`context_missing`), a one-line `notes` reason, and `current_judge`: the
production verdict from `data/quality/pool/` at build time.

The labels are agent labels against the owner's bar and are provisional.
Adjust them in place, then rebuild:

```bash
python3 scripts/build_opinion_benchmark.py
```

The builder keeps every label, adds newly browsed posts under `unlabeled`
(the benchmark scores only `items`), keeps rows whose day file was pruned,
and prints how the current production verdicts agree with the labels at two
operating points: admission to the Opinions view (the Brief ledger's own
`gate_reason`) and the judge's keep line (score >= 0.35). On the committed
set (article rubric `feed-quality-v3`, 134 judged posts, 26 labeled keep):
admission precision 0.53, recall 0.77; keep line precision 0.73, recall
0.42.

Run the opinion rubric against the labels. With a key, locally:

```bash
export OPENROUTER_API_KEY="..."
python3 pipeline/quality_benchmark.py run --provider openrouter \
  --items data/quality/benchmark/opinion_items.json --threshold 0.1
```

Without a local key, use the on-demand workflow, which reads the
repository's `OPENROUTER_API_KEY` secret, commits nothing, and puts
`report.md` in the run summary and the full run in a `judge-benchmark`
artifact:

```bash
gh workflow run judge-benchmark.yml \
  -f items=data/quality/benchmark/opinion_items.json -f threshold=0.1
gh run list --workflow judge-benchmark.yml --limit 1
```

The workflow can be dispatched only once `judge-benchmark.yml` is on
`main`. Leave `threshold` empty to let the sweep pick one. Compare the
report's precision and recall with the builder's `current_judge` lines; the
report's `rubrics` line confirms every row went through
`opinion-quality-v1`. `--request-only` writes the payloads without a key.

The admission line matters most: the Brief ledger admits an opinion unless
its verdict is `drop` or its score is under 0.10, so `--threshold 0.1`
measures what the Opinions view would hold.

### First live run (2026-12-04)

Run 47305694084 judged all 155 labeled posts with `opinion-quality-v1`: AUC 0.967, Brier 0.066. The score separates takes from filler well; the cutoff decides how much filler gets in:

| Cutoff | Precision | Recall | Admitted in 7 days | Filler | Takes missed |
|---|---|---|---|---|---|
| 0.10 | 0.34 | 1.00 | 83 | 55 | 0 |
| 0.20 | 0.49 | 1.00 | 57 | 29 | 0 |
| 0.40 | 0.77 | 0.86 | 31 | 7 | 4 |
| 0.50 | 0.87 | 0.71 | 23 | 3 | 8 |

`config/brief.yaml` `opinion.min_admit_score` is 0.40 from this run. The labels are agent labels; relabel `data/quality/benchmark/opinion_items.json`, rerun the workflow, and re-read this table before moving the cutoff.

## Production gate

The same provider and config power the edition builder:

1. Stage A prefilter produces the candidate pool.
2. `pipeline/editorial_judge.py` checks the durable judgment store
   (`data/processed/judgments.json`) by item identity + model + rubric +
   prompt fingerprint. Stored scores are merged back onto the item.
3. Only missing or expired items fetch paragraph excerpts and make one System
   One request. The request returns `keep`, `platform_relevant`,
   `release_lane`, `corporate_marketing`, and a `category` choice. An
   opinion's request uses the opinion rubric instead (`keep`, `filler`,
   `platform_relevant`; no category), and the rubric is part of the store
   key, so a rubric change re-judges only its own item type.
4. The hybrid score is a continuous Stage C weight plus a headroom floor.
   Release items are exempt so the Releases view still fills.
5. The store is pruned to `judgment_store.ttl_days` (default 14) and
   `max_entries` (default 6000), then saved. The compact artifact is written
   to `data/processed/classified.json` for the daily/weekly/wiki/playbook/
   foundations routines.

In a normal two-hour cycle, a no-delta run makes zero Jev calls. A run with
new items reuses the store for unchanged candidates and only calls Jev for
genuinely new or changed ones.

The gate fails open. If `OPENROUTER_API_KEY` is missing, the build logs
`judge_skipped reason=not_configured` and the deterministic editorial policy
and ranking run unchanged.
