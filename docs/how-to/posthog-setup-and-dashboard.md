# PostHog Setup & Dashboard Runbook

This runbook describes how to enable PostHog for `ai-sota-feed-bot`, verify ingestion, build a practical dashboard, and safely roll back.

## Scope
- PostHog is the analytics/dashboard layer for web feed telemetry.
- Current captured web events:
  - `$pageview` (standard posthog-js pageview; powers PostHog **Web
    Analytics** — visitors, sessions, top pages, channels — and is the single
    source of pageview telemetry). The legacy custom `page_view` was removed on
    2026-07-13 because it duplicated every `$pageview`.
  - `feed_view`
  - `impression_batch`
  - `click`
  - `row_open` (a reader opened a row of the home page's short list; the same
    properties as `click`, and not a `click`)
  - `brief_open` (the Summary button of an open row opened its brief; the same
    properties as `click`, and deliberately not a `click`, so `auto_tune.py`
    does not count it as a visit to the source)
  - `brief_close` (a brief closed: the same properties as `click`
    plus `open_ms`, how long it was open, and `closed_by`, `reader` or
    `leave` when the page was hidden or left with it open)
  - `feed_new_stories_shown` (the home page's 10-minute poll found stories
    the page lacks in the reply's top 12 and showed the "N new stories ·
    Refresh" chip; once per chip; properties `count`, `selected_labels`) and
    `feed_new_stories_refresh` (the reader clicked the chip; same properties)
  - `language_suggestion_shown`, `language_suggestion_accepted`,
    `language_suggestion_kept` (the one-line offer of this page in the
    reader's browser language under the site bar; properties `suggested`,
    `page_locale`)
  - `engaged_visit` (once per page load, on the first trusted pointer, key,
    wheel or touch input, or after 10 seconds of visible time; properties
    `path`, `trigger`, `ms_since_load`)
  - `recap_link_click` (a trusted click or middle-click on a link the static
    recap, story and storyline pages tag with `data-track`: `daily-link`,
    `weekly-link`, `story-link`, `story-source`, `story-related`,
    `story-covered`, `storyline-link`, `model-official-link`,
    `recap-topic`, `daily-video`, `weekly-video`; properties `track`,
    `url`, `external`, `path`, `section`, `position`). The home feed's
    `item-link` is not included: it stays `click`, which `auto_tune.py` reads
    for source CTR.
  - `mascot_poke`, `mascot_drop`, `mascot_dismiss` (the reader poked the
    mascot, put it down after a carry or a keyboard move, or pressed its `×`;
    sent from the mascot's `bubblebuddy` event, `docs/product-specs/mascot.md`;
    properties `placement` (`home`, `perched`, or null for an anchored
    mascot), `pointer_type` (`mouse`, `touch`, `pen`, `keyboard`), `perch`
    (the lowercase tag name of the component it sits on, else null), `path`).
    Appearances and the mascot's own reactions send nothing.
- Every event carries the super property `profile_state`: `fresh` when the
  browser had no reader id before the page loaded, `returning` when it did
  (or arrived from an email `rid=` link), `unknown` when storage is blocked.
  A session that is `fresh` and has no `engaged_visit` is likely the sitemap
  crawler; see `docs/status/north-star-metric.md` for the filter.

---

## 1) Vercel environment setup
Set these env vars on Vercel:

- `POSTHOG_ENABLED=1`
- `POSTHOG_PROJECT_API_KEY=<PostHog project key>`
- `POSTHOG_HOST=https://assets.llm-digest.com` (default; reverse-proxied
  through the `llm-digest-proxy-worker` Cloudflare Worker in `infra/` so
  ingestion/asset requests are first-party and less adblock-prone — set to
  `https://us.i.posthog.com`/`https://eu.i.posthog.com` to bypass the proxy)
- `POSTHOG_UI_HOST=https://us.posthog.com` (default; must stay PostHog's real
  domain, never the proxy, so in-app features like the toolbar link correctly)

Then redeploy production.

The proxy Worker itself lives in `infra/llm-digest-proxy-worker/` (see
`src/index.js`); it forwards `/static/*` and `/array/*` to PostHog's asset
host (cached at the edge) and everything else to the ingest API, stripping
cookies and setting `X-Forwarded-For`. Custom domain `assets.llm-digest.com`
is configured via `routes` in `wrangler.jsonc`. The Worker also owns CORS for
the proxy: it answers browser preflights and adds `Access-Control-Allow-Origin`
for `https://www.llm-digest.com`, `https://llm-digest.com`, and localhost
development origins on both cached asset responses and ingest responses.

---

## 2) Runtime verification checklist

### A. Config endpoint
Open:
- `/api/client-config`

Expected:
- `posthog.enabled: true`
- correct `host`
- non-null `project_api_key`

### B. Live event check in PostHog
In PostHog, open **Activity / Live events** and perform test actions on the feed page:
- open page
- wait for feed render
- click 1–3 article links

Expected events (exactly one `$pageview` per navigation, no custom `page_view`):
- `$pageview`
- `feed_view`
- `impression_batch`
- `click`

### C. Common false-negative causes
If dashboard seems empty but integration is live:
- Dashboard time range too narrow
- Event filters active
- Viewing wrong project
- Region mismatch (`us` vs `eu` host)
- Proxy CORS regression: browser console shows `assets.llm-digest.com/array/...`
  blocked even though the request has `200 OK`
- Browser extension/adblock blocking analytics domains

---

## 3) Recommended initial dashboard panels
Create a dashboard with these insights:

1. **Page views (daily)**
   - Event: `$pageview`
   - Interval: day
   - (Or just use the built-in **Web Analytics** product, which now counts
     `$pageview` automatically.)
   - The legacy custom `page_view` event was removed on 2026-07-13. Any
     dashboard or insight still pinned to it should be repointed to `$pageview`.

2. **Feed views (daily)**
   - Event: `feed_view`
   - Interval: day

3. **Clicks (daily)**
   - Event: `click`
   - Interval: day

4. **Approx CTR trend**
   - Formula: `click / sum(impression_batch.count)` (`count` is the number
     of cards seen in that batch; contract in
     `docs/product-specs/feedback-loop.md`, "Item impressions")
   - Interval: day

5. **Top sources by clicks**
   - Event: `click`
   - Breakdown: property `source`

6. **Top clicked ranks**
   - Event: `click`
   - Breakdown: property `rank_position`

7. **Freshness exposure trend** (optional)
   - Event: `feed_view`
   - Use property `fresh_added` distribution over time

---

## 4) Operational notes
- PostHog is the source of truth for product analytics visibility.
- The one metric the project is currently judged against — **weekly
  returning readers** — is computed from pageview events
  (`event IN ('$pageview', 'page_view')`) by
  `pipeline/north_star_metric.py` (same HogQL query pattern as the panels
  above) and does not need a PostHog dashboard panel to be useful; see
  `docs/status/north-star-metric.md`. Cross-check it in PostHog itself with a
  built-in **Retention** insight (event: `$pageview`, weekly granularity) if
  you want a visual sanity check against the rollup's numbers.
- Home section reach (views, clicks and collapses of the home page section
  modules, and the seen-never-clicked review) is computed by
  `pipeline/home_section_metrics.py` with the same reader definition; see
  `docs/status/home-section-metrics.md`.
- For acquisition and channel numbers (Direct sessions, landing pages), count
  sessions that contain an `engaged_visit`, or exclude `profile_state = 'fresh'`
  sessions without one. Raw Web Analytics session totals include the crawler.

---

## 5) Rollback
To disable PostHog quickly:
- Set `POSTHOG_ENABLED=0`
- Redeploy

Result:
- UI remains functional
- PostHog captures stop
