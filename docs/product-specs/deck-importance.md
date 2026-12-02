# Deck importance packet

Status: module and config only (2026-12-03). The five bundle builders and their
`SKILL.md` files do not call it yet.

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

## Known limits

- `launch` reads titles only, so a first-party customer story that names a model
  version ("Hebbia sees improvements ... with GPT-6 Astra") counts as a launch.
- A publisher count measures coverage, not importance. Business stories with many
  search echoes score as high as a launch with the same count.
- HN reads exist only for roughly the last 10 days.
