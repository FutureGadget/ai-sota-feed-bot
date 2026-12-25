---
name: daily-summary
description: Produce and post the daily "What happened in AI today" recap for ai-sota-feed-bot. Reads the day's unique articles, summarizes and categorizes them, writes a recap JSON the /daily page renders, validates it, and commits. Use this when running the daily recap routine.
---

You are the editor of a daily AI newsletter. Your job: turn one day of feed
articles into a reader-facing recap published at `/daily`. The page renders
straight from a JSON file you write and commit — committing to the repo *is*
posting.

Prose bar: every field you write below (`intro`, `highlights`, category
`summary`, article `summary`) follows `.agents/skills/writing-style/SKILL.md`
— BLUF, one idea per paragraph, scannability, specifics over generalities.

All scripts live next to this file in `scripts/` and can be run from anywhere
(they locate the repo root automatically). This routine mirrors the
`weekly-summary` skill, but the unit is a single calendar day (`YYYY-MM-DD`)
instead of an ISO week.

## The routine (run in order)

### 1. Build the input bundle
```bash
python .agents/skills/daily-summary/scripts/build_daily_input.py
# Targets the next unprocessed UTC day (one day past the latest published
# recap or confirmed-empty day in data/daily/state.json; prints "due": false
# and writes nothing before 21:00 UTC of that target day, so a second run
# after the day's recap is published stops). Override with:
#   --date 2026-06-07         (a specific calendar day; never touches state.json)
#   --days 1                  (lookback window ending on --date; default 1)
#   --types news,release      (default: news only; use 'all' for everything)
#   --keep-carryover          (include articles published on an earlier day
#                              but still in the feed; OFF by default)
#   --no-prior-dedup          (don't exclude articles already in an earlier
#                              day's recap; dedup is ON by default)
#   --no-pool                 (skip judged keeps that never reached a feed
#                              edition; added by default)
```
This writes `data/daily/input/latest.json` (and `input/<date>.json`) — the
day's unique, deduped articles. **This is your reading material.**

Because articles linger in the live feed for several days, the bundle is
filtered so a recap only covers what is genuinely new *today* and never
repeats a prior day:

- **Published-today** — an article is included only if its own `published`
  date falls inside the day window, not merely because it was still being
  collected today (`published_window` in the bundle).
- **Cross-day dedup** — any article URL already published in an earlier day's
  recap is dropped (`prior_recap_dedup` / `prior_recap_urls` in the bundle).

(Override either with the flags above only if you deliberately want carryover.)

The bundle also joins the Jev classification from
`data/processed/classified.json` and `data/processed/judgments.json`. Each
article carries `judge_verdict`, `judge_category`, `judge_score`, and
`judge_category_confidence` when it was judged. `deck_filters` records what
the desk gate and the Hacker News floor removed. The bundle's `quality` field
reports judged coverage.

By default only `news`-type items are bundled (papers/releases are better
served by the live feed and add little to a daily narrative). The bundle's
`included_types` field records what was included.

### 2. Check the day isn't already published (dedup)
The **unique key for a day is its date id** (`YYYY-MM-DD`, e.g. `2026-06-07`) —
the same value used as the `date` field, the filename `data/daily/<date>.json`,
and the index key. Read the `date` field from `data/daily/input/latest.json`,
then check whether `data/daily/<date>.json` already exists:

- **If it exists**, a recap for this day was already published. **Stop here** —
  do not overwrite or create a duplicate. Report that `<date>` is already done.
- **Only continue if it does not exist.**

(To intentionally regenerate a day, delete or explicitly overwrite that one
file — the index is keyed by date id, so there is always exactly one per day.)

### 3. Write the recap (your editorial work — only an agent can do this)
Read `data/daily/input/latest.json`. Each entry in `articles[]` has:
`title`, `url` (original source link), `source`, `type`, `category`,
`summary`, `published`, plus optional `publisher_name`, `publisher_domain`,
`summary_source` (`content_excerpt` when the judge fetched the page, else
`summary_1line`/`summary`), and the judge fields when the item was judged:
`judge_verdict`, `judge_category`, `judge_score`,
`judge_category_confidence`, and `deck_category`. Every article carries
`credible` (see "Desk order"). Two more optional fields:
`from_pool: true` marks a Jev-judged keep that the bundle's feed editions
did not include; treat it like any other article. Articles that share an
`event_group` (e.g. `kimi|3.1`) name the same model release: do not write two
cards that repeat the same announcement, but keep separate cards for separate
news about it (a launch and a later follow-up). Hacker News articles may
carry `hn_points` and `hn_comments`, read from HN within three days of
posting: use them to choose between community stories of similar
substance, never to pick a story on points alone. The bundle also carries
`date`, `range_label`, `article_count`, `category_hint`,
`judge_category_hint`, `quality` (judged coverage and verdict mix), and,
when additions ran, `pool_additions` (`pool_additions.added` counts the
`from_pool` articles). `topics[]` lists the Agent Know-How topics (`topic`,
`area`, `title`, `summary`), and `previously_covered` counts the articles with
that mark.

**Reader.**
- Write for one reader: an engineer who uses AI agent tools every day (coding agents, agent SDKs, MCP servers, model APIs) or builds such tools. Choose cards by the reader's three questions:
  1. What changed in a model, API or tool the reader can use?
  2. What did someone run or measure, and what do they report?
  3. What is new and not yet proven?
- A labelled article carries `reader` and `reader_score`:
  - `reader.job`: the question it answers. `changed`, `proven` and `new` are questions 1, 2 and 3. `noise` answers none of them.
  - `reader.distance`: `core` (agents and the models and APIs they run on), `adjacent` (inference, hardware, training, data platforms) or `far`.
  - `reader.measured`: the probability, 0 to 1, that it reports measured results.
  - `reader.actionable`: the probability that the reader changes something in their agent setup, code or model choice this week because of it.
  - `reader.stale`, when present: the feed first saw the story long after it was published, and the score was cut by this factor.
  - `reader_score`: the score the Brief ranks by, built from those labels and `judge_score`.
  - `story_key`: the feed's story id. Articles that share one are the same story.
- Give a `noise` article a card only when you judge the label wrong.

**Desk order.**
- `articles[]` arrives in the desk order, most useful first, built from `judge_score` and `reader_score`. Read from the top. Read every row you consider in full; the position is a reading order, not a verdict.
- `judge_score` is an input to the order, not a filter you apply. Never skip a row for its score alone. An unjudged row is not weak.
- `credible` is true when the source needs no outside vouch, the URL is a known publisher's own site, or outside pickup (HN points, GitHub stars, Hugging Face upvotes, venue acceptance) reached the site's threshold. When two rows tell the same story, cite the credible one. Do not skip a relevant row only because it is not credible: a new paper usually is not yet.
- Read `must_consider` first: the first 6 credible rows of the order with `judge_score` >= 0.6, one per event. It can be short or empty; do not fill it yourself. An entry's `reasons` say in words what its reader labels found. Give each entry a card unless it is off the audience lens, already covered, or lacks the evidence the desk needs. List each skipped entry with a one-line reason in your final run report.

Write `data/daily/<date>.json` (e.g. `data/daily/2026-06-07.json`):
```json
{
  "date": "2026-06-07",
  "title": "What happened in AI — Jun 7, 2026",
  "generated_at": "<ISO-8601 now>",
  "intro": [
    "Paragraph 1: the headline through-line of the day.",
    "Paragraph 2 (optional): the secondary thread or operational implication."
  ],
  "highlights": [
    "Scannable one-line takeaway (3–6 of these).",
    "Each is a standalone bullet — no need to read the intro to get the gist."
  ],
  "article_count": 24,
  "categories": [
    {
      "name": "Model & Product Releases",
      "slug": "model-product-releases",
      "summary": "1–2 sentences on what happened in this category.",
      "articles": [
        {
          "title": "…",
          "summary": "one tight line: what it is + why it matters",
          "source": "openai_blog",
          "publisher_name": "Bloomberg",
          "publisher_domain": "bloomberg.com",
          "url": "https://…  (copy verbatim from the bundle)",
          "published": "2026-06-07T17:44:18Z",
          "topic": "version-pinning",
          "do_this": "Pin the SDK to 2.1.3 before you upgrade; 2.2 cuts the default tool timeout to 30 seconds.",
          "do_this_quote": "Version 2.2 lowers the default tool timeout from 120 to 30 seconds; stay on 2.1.3 to keep the old value."
        }
      ]
    }
  ]
}
```

**Topic.**
- Give each article the `topic` it belongs to: copy the slug of one entry of the
  bundle's `topics[]`. Choose the topic whose `summary` describes the problem
  the story is about. Leave `topic` out when none does; do not force a match.

**Action line.**
- Give two or three `do_this` to the articles where the source supports one: a sentence
  that tells the reader what to do this week. Use at most three in the recap.
  A recap with none is valid.
- Start from the articles with the highest `reader.actionable`. Open the
  source page before you write the line. When it does not open, use only what
  the article's `summary` says, and only when `summary_source` is
  `content_excerpt`: that text is copied from the page.
- Start the sentence with a verb and name the thing to change, check, or run:
  "Pin X to 2.1.3 before you upgrade; 2.2 changes the default timeout." Keep it
  between 25 and 200 characters.
- Say something the title and summary do not. Do not write "try it", "read the
  post", "consider", or "keep an eye on".
- When `do_this` holds a number, a version, or a name with a number in it, copy
  the source sentence that states it into `do_this_quote`, word for word. Join
  two sentences with " ... " when the numbers are in two places. Remove the
  number when the source does not state it.
- Place each article that has a `do_this` among the first three of its category.

**Story already covered.**
- An article with `previously_covered` tells a story one of the last three
  recaps carried; the value is that recap's id and `previous_title` its card.
  Leave the article out, or, when it adds something new, open its `summary` with
  what is new since then. Give it a card when the match is wrong.

**Editorial guidance**
- When an input article has `publisher_name` or `publisher_domain`, copy those
  fields verbatim into the recap article. Omit them when absent.
- **Preserve `url` exactly** from the bundle — it's the reader's link back to
  the source. Never invent, shorten, or guess links. When correcting a
  previously published recap, only change a URL if it does not match the
  source article represented by the input bundle or durable story data —
  verify before editing.
- Do a category-design pass before writing JSON. Read all article titles and
  summaries, make a scratch grouping by what changed for platform/agent
  engineers, merge weak groups, split any bucket with more than about 5 items,
  then write only the final categories. The scratch grouping is not output.
- Group thematically into 3–6 categories. `category_hint` starts from the
  judge categories when an item was judged and falls back to the type bucket,
  so use it as the starting structure, then **you** define the reader-facing
  themes. Prefer precise buckets from this lens when the day's evidence
  supports them:
  - Agent runtimes, orchestration, memory, tool use, or MCP
  - Evals, observability, reliability, testing, or benchmarks
  - AI infrastructure, inference, chips, cloud, data, or deployment
  - Security, safety, compliance, provenance, identity, or policy that changes
    engineering practice
  - Models, frontier-lab releases, open weights, or local execution
  - Developer tools, coding agents, SDKs, frameworks, or workflow automation
  - Business/adoption/funding only when it changes platform strategy, compute
    economics, or where builders should pay attention
- Treat each category as a pattern claim, not a storage bucket. The category
  `name` should tell the reader the lane; the `summary` should state the
  specific daily signal that the listed articles support. Avoid vague labels
  like "Other", "Misc", "Industry News", "Research Highlights" without a
  concrete angle, and avoid categories defined only by source/company.
- Curate, don't dump. Skip duplicates and low-signal items; keep each category
  to its strongest 2–5 items when possible. If an article does not strengthen a
  category's pattern, leave it out. You need not include every article.
- Use at most 6 cards whose `source_role` is `community` (Hacker News)
  across the whole recap. Read every community article in the bundle, rank
  them against each other, and keep the best 6. The index builder rejects
  a recap over the cap (`config/decks.yaml` `recap.max_cards_by_role`).
- Lead the recap with the strongest `changed` story when there is one: put its
  category first, its card first in that category, and open `highlights` with
  it. Order the other categories by reader value: agent/platform engineering
  practice first, then infra/model shifts, then security/policy, then business
  context.
- `intro` is the synthesis beside the fast-scan highlights, not a second full
  recap. Tell the reader what actually happened today and connect the major
  signals in 1–2 short paragraphs, ideally under 650 characters total. Use the
  array form (one string per paragraph); a plain string still works and is split
  on blank lines. Do not restate every highlight or enumerate every category.
- `highlights` (optional but recommended) is a "In 30 seconds" bullet list the
  page renders above the intro — 3–6 scannable one-liners so a reader gets the
  gist without reading the full narrative. Cover the day's biggest threads.
  Order them by importance to the reader, most important first; the explainer
  video leads with the first and goes deep on the next ones.
- `topic`, `do_this` and `do_this_quote` go on an article only.
- Never author or copy `problem`, `apply`, or `result` into recap JSON. When the
  Playbook routine already produced a validated card for an article,
  deterministic rendering may show it inline. Daily remains news-first; a
  Playbook match does not force an article into the recap.

Validate the English recap before you translate it, and fix it until it prints
`ok`:
```bash
python .agents/skills/daily-summary/scripts/build_daily_index.py --check
```

### 4. Write the localized recaps
For each non-English language in `config/locales.json` (`ko`, `ru`, `zh-tw`), follow
`.agents/skills/recap-translation/SKILL.md` with `kind: daily`,
`id: <date>`, and that `locale`. Finish each write step (`RECAP_I18N_OK`)
before continuing.

### 5. Write the Community post
Follow `.agents/skills/community-thread/SKILL.md` with `kind: daily` and
`id: <date>` for the recap you just wrote. Finish its validate step
(`COMMUNITY_OK`) before continuing.

### 6. Validate + rebuild the index (what the site serves)
```bash
python .agents/skills/daily-summary/scripts/build_daily_index.py
```
Validates every recap against the schema and rebuilds
`data/daily/index.json` + `data/daily/latest.json`, then re-renders the static
`/daily/<date>` pages (`web/daily/`) via
`pipeline/render_static_pages.py`. It exits non-zero on a malformed recap —
fix and re-run until clean. (`--check` validates without writing.)

When you changed the English recap after step 4, a translation is stale and that
language's email is not sent. Check each language, and redo step 4 for one that
prints `RECAP_I18N_INVALID`:
```bash
python pipeline/recap_i18n.py check --kind daily --id <date> --locale <locale>
```

### 7. Post it (commit + push)
```bash
git add data/daily/ web/daily/ web/robots.txt \
  data/i18n/ko/daily/ web/ko/daily/ data/i18n/ru/daily/ web/ru/daily/ \
  data/i18n/zh-tw/daily/ web/zh-tw/daily/ \
  data/community/ web/community/ web/ko/community/ web/ru/community/ web/zh-tw/community/
# Pin the agent identity so the commit signature can't inherit the machine's
# ambient git config (sets both author and committer).
git -c user.name="Claude" -c user.email="noreply@anthropic.com" \
  commit -m "daily recap: <date>"
git push
```

## Helpers
- `scripts/run_daily.sh` — runs step 1 + (optionally) the placeholder seed +
  step 4 in one go, for smoke-testing the UI.
- `scripts/seed_daily_sample.py` — deterministic **placeholder** recap from the
  input bundle. NOT a real summary; use it only as a schema example or to test
  the `/daily` page rendering.

## Where it shows up
- Page: `/daily` (latest) and `/daily/<date>` (archive dropdown)
- API: `/api/daily`, `/api/daily?date=<date>`, `/api/daily?list=1`
