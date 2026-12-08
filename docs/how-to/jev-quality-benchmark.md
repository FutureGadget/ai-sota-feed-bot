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

## Reader labels

After the gate, the same model answers four more questions about every item
the gate scored: `reader_job` and `reader_distance` (choice), `reader_measured`
and `reader_actionable` (noul). They order the served Brief and never feed
the gate. Contract: `docs/product-specs/live-feed.md`, "Reader labels", and
`docs/product-specs/reader-order.md`.

- The questions, the label weights and the composition numbers are in
  `config/reader_rank.yaml`. The switch and the request budget are
  `reader_labels` in `config/judge.yaml`.
- `pipeline/reader_labels.py` sends the reader questions in a request of their
  own, one per item, with the gate's model, state and evidence rules. The
  request carries no rubric overlay, so an opinion gets the same four
  questions as an article.
- Answers are stored in `data/processed/reader_labels.json`, keyed like a gate
  judgment. A build asks only about items with no stored answer.
- Each build logs one line, for example
  `reader_labels labelled=3 cached=137 failed=0 skipped=0 judged=140 store_entries=4210 seconds=1.4 reason=ok`.
  `failed` counts requests that errored or answered outside the label words.
  `skipped` counts gate-judged items that were not asked (`reason` says why:
  `disabled`, `not_configured`, `time_budget`).

### Check the questions against live Jev

`scripts/reader_label_trial.py` asks live Jev about the 71 cards of the
2026-12-05 Brief through the production request. It compares the answers with
the labels and scores Jev gave the same cards that day
(`tests/fixtures/reader_rank_trial.json`) and with a second round. Run it
after any change to the question wording. It does not compose an order:
`lib/reader-order.js` owns that rule, so compare orders through the feed API.

`OPENROUTER_API_KEY` is set only in an interactive shell on the owner's Mac.
Start one for the command, with single quotes, and never print the key:

```bash
zsh -ic 'cd /path/to/ai-sota-feed-bot && python3 scripts/reader_label_trial.py run --out data/quality/reader_trial/<name>'
```

Each round costs about half a cent. `report` rebuilds the report from saved
rounds with no API call. The rounds hold the labels per card and the usage
totals, and no raw API response.

Results on 2026-12-05 (`data/quality/reader_trial/2026-12-05/`), two rounds of
71 cards:

| Measure | Result |
|---|---|
| Cards labelled | 71 of 71 in both rounds, no errors |
| Same answer in both rounds | job 71 of 71, distance 71 of 71, probabilities within 0.05, `reader_score` within 0.015 |
| Same answer as the reference run that day | job 71 of 71, distance 70 of 71, probabilities within 0.07 |
| The one distance flip | served position 23 went from adjacent to core, which moved its `reader_score` from 0.204 to 0.373 |
| `job` | new 51, proven 12, noise 6, changed 2 |
| `distance` | core 53, adjacent 9, far 9 |
| `measured` | 10th percentile 0.04, median 0.76, 90th percentile 0.97 |
| `actionable` | 10th percentile 0.13, median 0.29, 90th percentile 0.64 |
| Cost the API reported | $0.0041 a round: 98,429 input tokens, 8,754 output tokens |

The owner's comparison used the composition rule of that day's trial: up to 3
changed stories, up to 3 new stories with distance core, then proven stories.
Under it the reference labels put 8 of the owner's own 12 stories in the top
12 and none of the six served stories the owner would drop. The served order
shared 4, Haiku labels 6 and Sonnet labels 8. Both rounds above gave the same
8 and none under that rule. The rule has since changed and lives in
`lib/reader-order.js`.

Two things to know when reading a result. Jev flattens these questions when
they are asked as choices: a first version asked for `evidence` (numbers,
detail, claim, none) and `use` (apply, inform, curio) and got "numbers" and
"apply" for most cards, which is why both became yes or no questions. And
`actionable` is compressed, so it separates cards less than `job` and
`distance` do. A `distance` flip between runs is rare and costly: core against
adjacent changes a score by 45%.

## Desk trial

`scripts/desk_jev_trial.py` asks live Jev three question sets about every row
the editor desks read (daily, weekly, Playbook, Foundations, wiki input
bundles), so `scripts/desk_replay.py --trial` can score gates and orders
against what each desk's agent published from the same rows. It writes:

- `data/quality/desk_trial/<name>/rows.json`: the rows, one per normalized URL
  (`judged_pool.normalize_url`), with the text the judge reads and the bundles
  each row came from.
- `data/quality/desk_trial/<name>/answers.json`: one block per question set
  per row, in the format the replay reads (below).
- `data/quality/desk_trial/<name>/report.md`: counts, errors, label
  distributions and the spend.
- `data/quality/desk_trial/<name>/traction.json`: each row's outside pickup
  as read on the day of the trial (below). It asks Jev nothing.

`data/quality/desk_trial/<name>/cache/` holds the answer log, the fetched page
text and the raw API responses. It is gitignored, and so is `rows.json`,
which copies article text and which `select` rebuilds from git history.
Commit `answers.json`, `report.md` and `traction.json`.

### The question sets

| Set | Request | Answer block |
|---|---|---|
| `gate` | The production gate: `config/judge.yaml` through `judge.OpenRouterSystemOneProvider`, with the rubric overlay per item type (an X post gets `opinion-quality-v1`) | `{"score", "verdict", "category"}` |
| `reader` | The production reader request: `reader_labels.request_config` | `{"job", "distance", "measured", "actionable", "rubric"}` |
| `desk_fit` | The production desk-fit request (`desk_fit.request_config`: the reader request's model and state, the `config/judge.yaml` `desk_fit` timeouts) with one yes or no question per desk from `data/quality/desk_trial/desk_fit.yaml` | `{"playbook", "foundations", "wiki"}`, each the probability of yes |

The desk questions come from each desk's skill and product spec: Playbook
asks for one concrete technique with a stated result, Foundations for evidence
about how a mechanism in LLM or agent systems works and why, and the wiki for
a specific obstacle agents hit or a solution to one. Each asks only what the
item's own text can show. The Playbook and Foundations questions won their
desk orders in the 2026-12-08 trial and ship word for word in
`config/desk_fit.yaml`, asked hourly by `pipeline/desk_fit.py`
(`tests/test_desk_fit.py` keeps the two files equal). The wiki question did
not ship. Edit the wording in `desk_fit.yaml`; a wording change asks again
on the next trial run. Change the Playbook or Foundations wording in both
files at once, and only after a replay with the new answers shows the win.

The 2026-12-08 trial (`data/quality/desk_trial/2026-12-08/`: 4,849 rows from
50 bundles, $0.92) settled the desk order; the decisions and every number
are in `data/quality/desk_benchmark/decisions-2026-12-08.md`, the product
contract in `docs/product-specs/desk-order.md`.

### The evidence

A row's text is what the feed build judged, not the bundle's 600-character
copy:

- `select` joins each row to the raw item the collector stored. The hourly
  collector rewrites `data/raw/<day>/items.json`, so most arXiv and Hacker
  News items are only in an earlier commit of the day file. `select` reads the
  working-tree files first, then the history of the day files around the
  row's `published` day. The build's mechanical enrichment runs on the raw
  item (Hacker News boilerplate is stripped). A row with no raw item keeps the
  bundle's summary, and `report.md` counts those rows.
- `evidence` (or the start of `run`) fetches page text with
  `content_fetch.build_paragraph_map` and the gate's `content_fetch` settings.
  It skips X posts (their own text is the whole post) and the items the
  fetcher always skips (arXiv papers, GitHub releases, search results, videos
  with no transcript).
- A row under the gate's 300-character evidence floor is not asked any of the
  three sets. Its `answers.json` entry has every block null and
  `error: "insufficient_evidence"`. Release rows are exempt from the floor, as
  in the feed.

Three differences from the feed build:

- The trial never reads `data/processed/judgments.json`. Every answer is new.
- `verdict` is the verdict for the score. The build's batch cap on drops
  (`ranking.max_drop_share`) is not applied.
- `source_role` is the role the build stamps today (`editorial.source_role`).
  Bundles from before 2026-10-27 carry no role.

### Run it

`OPENROUTER_API_KEY` is set only in an interactive shell on the owner's Mac.
Only `run` needs it. Start a shell for that command with single quotes, and
never print the key.

```bash
# 1. Rows: merge bundles into one trial. Each call adds to rows.json.
python3 scripts/desk_jev_trial.py select --name <name> --desk playbook --until 2026-10-26 --last 5
python3 scripts/desk_jev_trial.py select --name <name> --desk foundations --last 10
python3 scripts/desk_jev_trial.py select --name <name> --desk wiki --last 3
python3 scripts/desk_jev_trial.py select --name <name> --desk weekly --last 5

# 2. Evidence: fetch page text (no Jev call). Saved after each batch of 80 rows.
python3 scripts/desk_jev_trial.py evidence --name <name>

# 3. Cost: request count and estimated USD per set (no call).
python3 scripts/desk_jev_trial.py estimate --name <name>

# 4. Ask. --max-usd is required.
zsh -ic 'cd /path/to/ai-sota-feed-bot && python3 scripts/desk_jev_trial.py run --name <name> --max-usd 1.00'

# 5. Rebuild answers.json and report.md from the cache (no call).
python3 scripts/desk_jev_trial.py report --name <name>

# 6. Outside pickup: HN points, GitHub stars, HF upvotes, venue acceptance (no Jev call).
python3 scripts/desk_jev_trial.py traction --name <name>
```

`--sets gate,reader` limits a command to some of the sets. `--desk playbook`
limits `evidence`, `estimate` and `run` to the rows from one desk's bundles,
and `--limit 50` to a sample of 50 rows, spread over every source by a hash
order. Use a small `--limit` first and read `report.md` before a full run.

Before `evidence` has run, `estimate` prints a range: low asks each row on its
own text, high gives every row the 2,500-character excerpt a fetch can add.
After `evidence`, it prints one number. The estimate is the payload size in
JSON characters, divided by 3.5 characters a token, at $0.042 per million
input tokens. Both recorded Jev runs match that rate (the 2026-10-24 gate
benchmark and the 2026-12-05 reader trial), and the reader trial's payloads
average 3.5 characters a token. `estimate` also prints the cost at the
recorded per-request rates. There is no recorded run of the desk questions.

`run` sends a request only while the spend so far, plus the worst case of the
requests in flight, plus its own worst case stays within `--max-usd`. The worst
case is every attempt of the request at its estimate. The spend is the cost the
API reported, or the estimate when it reported none.

A run can be stopped and started again. Each answer is logged as it arrives,
keyed by row, set, rubric version and a hash of the question wording. A rerun
asks only what has no answer, so a failed request is asked again and an
answered one never is. Each request is retried twice with backoff (2 then 4
seconds; `--retries`, `--backoff`), on top of the client's own retries. Then the
error goes on the row's `error`, and the other sets keep their answers. Eight
requests run at once (`--workers`).

To check the harness without the key or the network, use the fixture
provider. It answers through the production client with only the HTTP call
replaced, and `report.md` marks its answers as synthetic. A trial keeps one
provider, so use a scratch name:

```bash
python3 scripts/desk_jev_trial.py run --name scratch-fixture --provider fixture --no-fetch --max-usd 1
```

### answers.json

```json
{"name": "<name>", "created_at": "<iso>",
 "rubrics": {"gate": "feed-quality-v3;opinion:opinion-quality-v1", "reader": "reader-v1", "desk_fit": "desk-fit-v1"},
 "rows": {"<normalized url>": {
   "gate": {"score": 0.82, "verdict": "keep", "category": "agent_engineering"},
   "reader": {"job": "proven", "distance": "core", "measured": 0.91, "actionable": 0.42, "rubric": "reader-v1"},
   "desk_fit": {"playbook": 0.71, "foundations": 0.33, "wiki": 0.64},
   "evidence_chars": 2500, "error": null}}}
```

A null block was not asked (a set left out, the budget, the evidence floor)
or not answered (`error` says why). `answers.json` covers every row in
`rows.json`, so a run with `--desk` or `--limit` leaves the other rows null.

### traction.json

The replay counts a row from an open route (`community`, `research`,
`aggregator`) as credible when its outside pickup passes a vouch threshold
(`config/reader_rank.yaml` `score.vouch.signals`). The traction and HN
stores keep ten days, so a bundle older than that has no pickup on record.
`traction` reads it again for every row:

- GitHub stars, Hugging Face upvotes and venue acceptance with the fetchers,
  URL parsing, batch sizes and request spacing of `pipeline/traction.py`
  (`SIGNALS`). Without `GITHUB_TOKEN` or `GH_TOKEN`, stars come from
  `gh api graphql`, 100 repositories a query, because unauthenticated REST
  allows 60 requests an hour.
- Hacker News points and comments with `hn_signal.fetch_item`, for a row
  from the Hacker News source and for any other row whose URL the Hacker News
  collector carried, as `traction.card_traction` joins them. The item id is in
  the raw item's comments link, so `traction` looks it up in the raw day files
  the way `select` does.

```json
{"checked_at": "<iso>",
 "rows": {"<normalized url>": {"hf_upvotes": 12, "arxiv_accepted": 0}},
 "errors": {"<normalized url>": {"github_stars": "RuntimeError: ..."}}}
```

A row holds only the counts that apply to its URL. A null count is a read of
nothing known: no Hugging Face page, a repository GitHub does not resolve, a
dead or deleted HN story. `arxiv_accepted` is 0 or 1, as in the traction
store, because the vouch check counts numbers only. A failed read goes to
`errors` and is read again on the next run; a count already read never is.
The run saves every 25 requests, so it can be stopped and started again. It
prints the coverage per field and the rows past each vouch threshold.

## Desk-fit backfill

The hourly desk-fit pass (`pipeline/desk_fit.py`) answers only the items of
the day's run, so the judged pool days before it shipped have no `desk_fit`,
and the Playbook and Foundations orders run on judge score and recency until
the pass has covered their windows (7 and 14 days). `scripts/desk_fit_backfill.py`
stamps those days once, with the production request
(`desk_fit.apply` with `desk_fit.request_config`). Decision:
`data/quality/desk_benchmark/decisions-2026-12-08-round2.md`, "1c".

Rules the script enforces:

- It writes only `data/quality/pool/<day>.json` from today-13 to today-1
  (UTC), and checks the range again right before each file is written.
  Today's file is the hourly run's; the file at today-14 is the next prune's.
  The default range is today-12 to today-1. A file that left the range during
  the run is skipped with `desk_fit_backfill_skip day=<d> reason=bot_owned|prune_edge`.
- It changes only the `desk_fit` field of gate-scored rows with no
  `desk_fit` of the current `config/desk_fit.yaml` version, so the diff is the
  `desk_fit` lines (same writer as the hourly run, `judged_pool.write_pool_file`).
- Its answers go to `data/quality/desk_fit_backfill/<name>/store.json`
  (gitignored), never to the hourly `data/processed/desk_fit.json`; it stops
  before any call when the two are the same path.
- Each item is built the way the desk trial builds its rows (above, "The
  evidence"): the raw item cut at the judge's state size, the page text the
  gate's fetch reads, and the gate's evidence floor. The pool row's
  400-character `excerpt` is never sent.

`OPENROUTER_API_KEY` is set only in an interactive shell on the owner's Mac.
Run on `main` after `git pull --rebase origin main`:

```bash
# 1. Rows, items and a cost range (no Jev call, no fetch, writes nothing).
zsh -ic 'cd /Users/danu/myhome/repos/ai-sota-feed-bot && .venv/bin/python scripts/desk_fit_backfill.py estimate'

# 2. Fetch, ask and stamp. --max-usd is required.
zsh -ic 'cd /Users/danu/myhome/repos/ai-sota-feed-bot && .venv/bin/python scripts/desk_fit_backfill.py run --max-usd 0.30'

# 3. Stage only the pool files the run listed, never `git add data`.
git add data/quality/pool/<day>.json ...
git commit -m "chore(data): backfill desk fit for pool days <since>..<until>"
git pull --rebase origin main && git push origin HEAD:main   # before the printed push_before
```

`run` prints one line,
`desk_fit_backfill days= rows= unique= thin= cached= labelled= failed= skipped= stamped= files= usd= budget_stop=`,
then the files it wrote and `push_before=<next 00:00 UTC>`. `skipped` counts
the items it did not ask (the budget or the time budget). Each batch of up to
200 items reserves every request's worst case (its estimate for every
attempt) and meters the cost the API reported, so the spend stays under
`--max-usd`. `log.jsonl` in the state directory has one line per batch.

A run can be stopped and started again: answered items come from its store
with no call, stamped rows are skipped and an unchanged file is not written.
A run also reads the answers and saved page text of every other run directory
of the same provider, so a rerun under another `--name`, or on the next UTC
day (whose default name is that day), asks and fetches nothing twice. A
saved page record with no text that is under the evidence floor is what a
failed or timed-out fetch leaves, so the next run fetches that row again.
If it stops on budget, run it again with the rest of the budget. If the push
misses `push_before`, undo the local commit and restore the pool files
(`git reset --keep HEAD~1 && git checkout -- data/quality/pool`), pull, run
`run` again with the first run's range (`--since <since> --until <until>` from
its `days=`; no calls) and stage only the files it lists then.

`--max-usd` must be a positive, finite amount. `--since`/`--until` set the
range inside the limits, `--name` the state
directory (default the start date), `--no-fetch` asks every item on its own
text, `--workers` (8) the concurrent requests. To check the path without the
key, `--provider fixture` answers through the production client with the HTTP
call replaced; it keeps its answers in `store-fixture.json` and writes no pool
file (`dry_run=true`):

```bash
.venv/bin/python scripts/desk_fit_backfill.py run --name scratch-fixture --provider fixture --no-fetch --max-usd 1
```

On 2026-12-08, `estimate` counted 6,195 rows to stamp (3,807 items) over
2026-11-26..2026-12-07, 1,294 items under the evidence floor on their own
text, and $0.093 to $0.192 for the other 2,513 (measured on the worktree's
pool files with
`.venv/bin/python scripts/desk_fit_backfill.py estimate --name estimate-check`;
the range closes once `run` has fetched). After the push, the hourly pass asks
again any backfilled item that shows up in a later run, because its store has
no entry for it.
