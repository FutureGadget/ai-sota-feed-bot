# Feedback Loop (v1.3)

## User intent
Let readers rate feed quality in one tap, and let operators add quick manual
signal — accumulating events that future tuning (v1.3 auto-tuning plan) can
consume for source/ranking weight updates.

## Reader feedback (web UI)
Every feed card on `/` shows a one-tap feedback row:
`Was this useful?  👍 Useful · 👎 Not relevant · 🫧 Hype`

- Tap sets the signal; tapping the same button again retracts it; tapping a
  different button changes it.
- The choice is remembered locally (`localStorage` key `ai_feed_feedback_v1`)
  so cards keep showing the reader's rating across visits.
- Each tap emits a PostHog `item_feedback` event with:
  `item_id`, `signal` (useful|irrelevant|hype), `action` (set|unset),
  `prev_signal`, `url`, `source` (feed source), `title`, `rank_position`,
  `run_id`.
- Works in both the live feed and the Saved view. No-op when PostHog is
  disabled (the local UI state still works).

## Item impressions (web UI)
The home feed reports which ranked cards a reader actually saw, so clicks can
later be divided by real exposure and corrected for position. Nothing reads
these events yet (exec plan `2026-12-05-feed-value-score.md`, phase 1).

- **Seen:** a ranked story card counts once at least half of it is on screen,
  or half the viewport for a card taller than that, for 1 continuous second
  (`IMPRESSION_MIN_VISIBLE`, `IMPRESSION_DWELL_MS` in
  `ui/templates/index.html`). Cards under the closed "More from the past 24
  hours" fold are never on screen, so they count only after the reader opens
  it. The Saved view and the catch-up list carry no rank and send nothing.
- **Once:** a card counts once per page load per position. The position is the
  lens (view, range, search on or off) plus the rank. Scrolling back to a card
  adds nothing; the same story at a new rank after a view switch or a refresh
  is a new impression.
- **Human only:** nothing is sent before the page's `engaged_visit` (the first
  trusted pointer, key, wheel or touch input, or 10 seconds of visible time,
  `web/posthog-client.js`). Sightings before it wait in memory; a page that
  closes without it sends nothing.
- **Event:** one `impression_batch` per lens and flush, with at most 20 cards.
  The page flushes 5 seconds after the last new sighting, at 20 queued cards,
  and when the tab is hidden or closed.

  ```json
  {
    "view": "brief",
    "range": "1",
    "searching": false,
    "count": 2,
    "items": [
      {"item_id": "201a613060483fc7", "source": "vllm_blog", "rank_position": 1, "run_id": "2026-12-05T09:07:29.763147+00:00"},
      {"item_id": "50f2822b3ff5df28", "source": "hackernews_ai", "rank_position": 2, "run_id": "2026-12-05T09:07:29.763147+00:00"}
    ]
  }
  ```

  `view` is the view key (`brief`, `all`, a More view, or `custom` for a
  multi-topic selection). `range` is the preset day count (`1`, `3`, `7`,
  `30`, `all`) or `custom`. Each entry uses the field names and values a
  `click` on that card sends: both read them from the card's link
  (`itemLinkFields`), so `rank_position` is the same 1-based position among
  the rendered, unhidden cards. A click joins its impression on `item_id` and
  `rank_position` within the same session.
- Before 2026-12-05 the event carried only `count` (every item in the feed
  reply, seen or not) and `run_id`. Counts across that date do not compare.
- **Reader-order preview:** on `/?order=reader` every home page event,
  `impression_batch` and `click` included, adds `brief_order: "reader"`. A
  rank there is a position in the engineer's order, not the served order, so
  exclude those events from any served-order rate
  (`docs/product-specs/reader-order.md`).

## Brief order preference (owner check)
The unlinked `/reader-order` page shows the Brief as served next to the
engineer's order and asks "Which would you rather have read today?". Each tap
sends one `brief_order_preference`:

```json
{
  "choice": "reader",
  "run_id": "2026-12-05T13:07:07.133754+00:00",
  "served_ids": ["201a613060483fc7", "..."],
  "reader_ids": ["76764ede79aa6648", "..."],
  "labelled": 71,
  "total": 78
}
```

`choice` is `served`, `reader` or `no_difference`. `run_id` is the newest run
in the window. `served_ids` and `reader_ids` are the item ids of the two
twelve-story lists, in order (the same ids a `click` sends). `labelled` and
`total` count the window's cards. A changed answer sends another event; the
latest one per day is the answer. Nothing reads these events yet.

## Email feedback (one-tap deep link)
Each item in the daily email brief carries `👍 Useful · 👎 Not relevant` links
(`publish/publish_email.py` → `feedback_row`). They point at the feed with the
item highlighted and a feedback signal:
`/?item=<encoded url>&fb=<useful|irrelevant>&utm_source=email`.

- On landing, the feed client (`web/index.html` → `applyEmailFeedback`) resolves
  the item via the existing share-landing `?item=<url>` path and records the
  **same** `item_feedback` event the on-page buttons fire (with `via: 'email'`),
  so no new endpoint or storage is involved — it flows through the same
  PostHog → `sync-posthog` → `auto_tune` loop.
- Idempotent: re-clicking an already-set signal does not re-fire. The vote is
  reflected in the card UI (the reader sees it registered) and remembered in
  the same `localStorage` state as on-page taps.

## Manual input (CLI)
`python pipeline/feedback.py add --url <item_url> --signal useful|irrelevant|hype [--note <text>]`

## Sync (PostHog → repo)
`python pipeline/feedback.py sync-posthog [--days N]`

- Pulls `item_feedback` events via the PostHog HogQL query API and appends
  them to `data/feedback/events.jsonl` (de-duplicated by PostHog event uuid;
  re-queries with a 30-minute overlap from the last synced web event).
- Env: `POSTHOG_PERSONAL_API_KEY`, `POSTHOG_PROJECT_ID`, optional
  `POSTHOG_API_HOST` (default `https://us.posthog.com` — the query API host,
  not the `*.i.posthog.com` ingest host). Missing credentials → clean no-op.
- Runs daily via `.github/workflows/feedback-sync.yml` (21:45 KST), which
  commits new events with the standard runtime-data commit script.

## Storage format
`data/feedback/events.jsonl`, append-only, one JSON object per line:

| field | meaning |
| --- | --- |
| `ts` | ISO timestamp |
| `url` | item URL |
| `signal` | `useful` \| `irrelevant` \| `hype` |
| `source` | event channel: `manual` (CLI) or `web` (synced) |
| `note` | optional free text (manual only) |
| `item_id` | feed item key (web only) |
| `item_source` | feed source, e.g. `openai_blog` (web only) |
| `user` | anonymous reader id (web only) |
| `action` | `set` \| `unset` — retractions (web only) |
| `uuid` | PostHog event uuid for sync de-dup (web only) |

## Aggregation
`python pipeline/feedback.py summary [--days N]`

- Reduces raw events to net state (latest set/unset per reader+item; manual
  events count individually) and reports counts by signal and by item source.

## Consumption: source weight auto-tuning (v1.3)
`pipeline/auto_tune.py` turns accumulated signal into per-source score
adjustments applied by the ranking pipeline:

- **Explicit signal:** net feedback per source within the rolling window;
  score = (useful − irrelevant − hype) / n, scaled by `explicit_weight`.
  Requires `min_explicit_events` before a source moves.
- **Implicit signal (CTR blend), off since 2026-12-05:** `ctr_enabled: false`
  keeps every `delta_ctr` at 0. `apply` still computes and records each
  source's `ctr_ratio` in `details`, and the file's `config.ctr_enabled`
  says the part is off, so the reader-tuning banner, the "Reader-boosted"
  badge and the ops summary reflect explicit votes only. Turn it back on only
  when the client logs item-level impressions with positions (exec plan
  `2026-12-05-feed-value-score.md`, phase 1) with enough volume, and the
  `sync-ctr` click query filters bots. When on: per-source clicks pulled from PostHog
  (`auto_tune.py sync-ctr` → `data/feedback/ctr_clicks.json`) divided by
  rank-weighted exposure (1/log2(rank+1)) computed from
  `data/processed/runs/` snapshots — the web client only reports batched
  impression counts, so the denominator is derived locally. Empirical-Bayes
  smoothing pulls low-sample CTRs toward the global rate; `ctr_weight` is the
  delta per doubling/halving vs global CTR; requires `min_exposure`.
- **Guardrails:** combined delta hard-capped at `±max_abs_adjustment`
  (default 0.15, below the hand-tuned `source_bias` magnitudes); the rolling
  `window_days` acts as decay; ranking ignores artifacts older than
  `max_age_days`. Knobs live in `config/ranking.yaml` under `auto_tune:`.
- **Flow:** `auto_tune.py report` (dry-run table) / `apply` (writes
  `data/feedback/source_adjustments.json`). The daily feedback-sync workflow
  runs sync → sync-ctr → apply → commit. `pipeline/ranking.py` adds the
  per-item `source_tune` delta into the slot score next to `source_bias`,
  and the daily ops summary reports `source_tuning` (top deltas) for
  observability.
