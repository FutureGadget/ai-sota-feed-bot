# Deck importance packet

Status: wired into all five desk bundle builders and their `SKILL.md` files
(2026-12-03). The served Brief stores the packet on every card and ranks by it
at weight 0 (2026-12-05, see [The served Brief](#the-served-brief)).

## Problem

The five editor desks (daily recap, weekly recap, Playbook, wiki, Foundations)
read input bundles sorted newest-first with one number per article, Jev's
`judge_score`. It saturates and ranks at chance against owner grades (AUC 0.53).
The site already holds better signals and never passed them on. Stories are
grouped by a title-based `story_key`, so 1 of 2,384 story groups was
multi-source and GLM-5.4 had 15 articles under 15 keys.

## Packet

`pipeline/deck_importance.py` builds an `ImportanceIndex` for a window and
returns an `Importance` per article.

| Field | Meaning |
|---|---|
| `publishers` | Distinct publishers covering the same event in the window. Search-role sources count by `publisher_domain`; Hacker News counts once; copies on one host count once. |
| `first_party` | The article's source role is `first_party`. |
| `launch` | A first-party source, or a source in the `frontier_official` / `frontier_corporate` ranking slots, whose title names one model with a version (`deck_select.event_tokens`). |
| `hn_points` | Highest HN points among the event's items in `data/processed/hn_signal.json`; `None` without a read. The store keeps about 10 days. |
| `recap_days` | Daily recaps in the window (`data/daily/<date>.json`) that carried any article of the event. |
| `event_id` | Same for every article of one event within a build. |
| `score` | Sum of the tier weights below. |
| `reasons` | Plain-English lines for each tier that added points. |

`judge_score` is not an input.

## Events

Every item published in the window is grouped before any deck filter or search
quarantine, from `data/raw/<date>/items.json`, the feed runs
(`data/processed/runs_index.json`) and the judged pool
(`data/quality/pool/<date>.json`), one row per normalized URL. Grouping is the
feed's own clustering (`editorial._same_story_features`, anchor-greedy, with a
shared-token index so the pair check stays fast), then clusters whose titles
share a `model|version` anchor merge. Comparison headlines naming two models
stay apart. A source file that is missing or unreadable is skipped, and a
clustering error leaves each item its own event; both are recorded in
`index.diagnostics["errors"]` and never raise into a bundle build.

## Score

All weights are in `config/importance.yaml`:

- publishers: 2 -> 1, 3 -> 2, 5 -> 3
- first party +1, launch +2 (a lab's own launch post starts at 3)
- HN points: 30 -> 1, 75 -> 2, 200 -> 3
- recap days: 1 -> 1, 2 -> 2, switched per deck. The daily desk ignores it,
  because an earlier recap there means follow-up, not importance.

## API

- `annotate(articles, index, deck)` sets `article["importance"]`.
- `rank(articles)` orders by score, then newest first. Stable.
- `must_consider(articles, deck)` returns `{url, title, source, score, reasons}`
  for one article per event with score at or above the deck's `min_score`, at
  most `max_items`. Prefers the highest score, then a first-party article, then
  the earliest.

## How each desk uses it

`rank_bundle(deck, articles, start, end)` is the one call every builder makes.
It builds one `ImportanceIndex` over [the earlier of `start` and the oldest
article, the later of `end` and the newest article], so a late arrival
published up to 3 days before the window is scored against the coverage around
its own publication. It annotates the articles, orders them with `rank` and
returns the `must_consider` list and a diagnostics block. The builder writes
them to the bundle as `articles` (ranked), `must_consider` and `importance`
(`items`, `events`, `errors`, `build_seconds`, `config_version`, `window`).

It fails open. If the index or the annotation raises, the bundle builds with
the old order, no `importance` on the articles, `must_consider: []` and the
error in `importance.errors`. A missing module (`ImportError`) still stops the
routine. A degraded index (a source file unreadable, clustering failed) is
recorded in the same `errors` list, and its packets stay valid with
`publishers` at 1.

| Desk | Bundle | Window | Ranked list |
|---|---|---|---|
| `daily` | `data/daily/input/<date>.json` | the day (+ late arrivals) | `articles` |
| `weekly` | `data/weekly/input/<week>.json` | the ISO week (+ late arrivals) | `articles` |
| `playbook` | `data/playbook/input/<date>.json` | the lookback window | `articles` |
| `wiki` | `data/wiki/input/latest.json` | `--days` back from now | each `stories_by_area[area]`, ranked once over all stories |
| `foundations` | `data/foundations/input/latest.json` | `--days` back from now | `candidate_stories` |

Each `SKILL.md` tells the agent that articles arrive ranked by
`importance.score` with `importance.reasons` saying why, to read `must_consider`
first and give each entry a card or entry unless it is off the audience lens,
already covered (Playbook and Foundations also: lacks the evidence the desk
requires), to list each skipped entry with a reason in the run report, and that
`judge_score` is a junk filter, not a rank. The daily recap leads with a
frontier-lab or major open-weight launch in `must_consider` and opens
`highlights` with it. The weekly recap leads with the week's biggest events
from `must_consider`, then the pattern categories.

The Playbook, wiki and Foundations builders also apply the Hacker News vote
floor (`deck_bundle.floor_hn`, the recap builders' rule: under 10 points, only
for stories at least 12 hours old, no stored read keeps the story) after
joining HN reads. Those decks have no entry in `config/decks.yaml`, so they
read the defaults. The drops are in `deck_filters.hn_floor.dropped`.

## The served Brief

The Brief ledger (`pipeline/brief_ledger.py`) reads the same index on every
feed run, through two functions:

- `brief_index(run_at)` groups the `brief.window_days` (3) before the run into
  events. It never attaches recap days: the Brief is upstream of the recaps,
  and the recaps are the label the Brief's ranking is measured against.
  `brief` is its own key in `config/importance.yaml`, not a `decks` entry,
  because it is not a desk and has no must-consider list.
- `brief_packet(index, card)` is the packet a card stores as `importance`:
  the fields above without `recap_days`.

The ledger applies it promote-only (`docs/product-specs/live-feed.md`,
"Importance, the one part that moves"). `as_of` on `ImportanceIndex.build`
rebuilds the index a past run would have had: raw items collected, runs
finished and pool rows first seen by that time, and Hacker News reads checked
by then. `hn_latest` keeps the store's current reads. The offline replay uses
both (`docs/how-to/feed-replay.md`).

Measured on 2026-12-05 over the 15 replayed ledgers (862 Brief cards, packet
as of each card's last served run):

- 712 cards (83%) score 0. 124 (14%) score 1, 115 of them from the flat
  first-party tier. 26 (3%) score 2 or more.
- 32 cards (3.7%) sit in an event with two or more publishers, 0 to 7 a day.
- 19 of those are `search_cn_open_weight_labs` results, where a DeepSeek
  story reached 10 to 27 publisher domains.
- The `model|version` join merges different stories about one model once it
  has launched: four unrelated DeepSeek V4.1 headlines became one event with 4
  publishers, three posts by one X author and a search result became a Gemini 4
  Neon event with 2, and a Show HN side project that names Qwen4 took the
  Qwen 4 launch's 4 publishers.

So in the Brief the term is today mostly a first-party bonus plus Hacker News
points, and the publisher tier is right for a real launch (Qwen 4: lab post,
vLLM day-0 post, the Hugging Face release) and wrong for follow-up chatter
about a launched model. The weight stays 0 until owner grades say otherwise.

## Known limits

- `launch` reads titles only, so a first-party customer story that names a model
  version ("Hebbia sees improvements ... with GPT-6 Astra") counts as a launch.
- A publisher count measures coverage, not importance. Business stories with many
  search echoes score as high as a launch with the same count.
- HN reads exist only for roughly the last 10 days.
