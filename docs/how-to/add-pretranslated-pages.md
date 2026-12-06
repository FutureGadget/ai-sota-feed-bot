# Add pre-translated pages

Use this when adding or refreshing localized static pages such as
`/ko/daily/<date>`, `/ko/weekly/<week>`, `/ko/story/<sid>`,
`/ko/storyline/<slug>`, `/ko/topic/<slug>`, or `/ko/foundations/<slug>`.

The home page (`/` and `/ko/`) is not part of this workflow. It is one template
built for every language, and its cards are translated per card by
`build_localized_feed.py`. To change its text or add a language, use
`docs/how-to/add-ui-text.md`.

The product contract lives in
`docs/product-specs/multilingual-pretranslated-pages.md`. This is the operating
checklist.

## 1. Pick the English source page

Choose a page whose English source is already committed:

- daily recap: `data/daily/<YYYY-MM-DD>.json`
- weekly recap: `data/weekly/<YYYY-Www>.json`
- story: durable story store under `data/stories/`
- storyline: `data/storylines/<slug>.json`
- topic: compiled wiki node from `data/wiki/index.json`
- foundation: compiled concept from `data/foundations/index.json`

Prefer high 60-day page-view pages, current daily/weekly recaps, recently
updated storylines/foundations, and stories linked from translated recaps.

## 2. Export candidates for a translation system

Use the candidate exporter when another system will generate the pre-translated
artifacts:

```bash
python3 pipeline/export_i18n_candidates.py --locale ko --limit 50
```

By default it outputs missing or stale pages only. It covers all currently
renderable localized surfaces: `daily`, `weekly`, `story`, `storyline`,
`topic`, and `foundations`.

The export includes an `excluded_surfaces` section. Today it lists `feed`
because the feed is dynamic, not a stable static page artifact.

Useful variants:

```bash
# Audit existing fresh artifacts too.
python3 pipeline/export_i18n_candidates.py --locale ko --include-fresh

# Send only recap candidates.
python3 pipeline/export_i18n_candidates.py --locale ko --surface daily --surface weekly

# Include English source objects so the translation system has the payload.
python3 pipeline/export_i18n_candidates.py --locale ko --include-source --output /tmp/i18n-ko-candidates.json
```

Each item includes:

- `surface`, `id`, `source_path`, and target `artifact_path`
- `status`: `missing`, `stale`, or `fresh`. `stale` means the English changed
  since the translation, or the artifact's field record (`translated_from`)
  lacks a field the contract now names
- `source_hash` and any existing artifact hash
- title/description hints
- a surface contract listing translated fields and fields to preserve
- optional `source` when `--include-source` is set

The external system should return JSON artifacts at each item's `artifact_path`.

`--days N` drops stories, recaps and playbook editions older than N days.
Storylines, topics and foundations are durable pages and are always listed when
missing or stale.

## 2a. Or translate with Claude

`scripts/translate.py` reads the same candidates and writes the artifacts
itself. It sends only the fields whose English changed since the page's last
translation and reuses the rest
(`docs/how-to/translation-budget-and-quota.md`, section 2a):

```bash
# See the reuse plan per page, without calling the API.
python3 scripts/translate.py --locale ko --surface topic --dry-run

# Translate one page.
python3 scripts/translate.py --locale ko --surface topic --id agent-memory

# Every non-English language, as the daily workflow does.
python3 scripts/translate.py --limit 400 --days 2 --max-minutes 30
```

## 3. Create the translation artifact

Put the artifact under the matching path:

```text
data/i18n/<locale>/daily/<YYYY-MM-DD>.json
data/i18n/<locale>/weekly/<YYYY-Www>.json
data/i18n/<locale>/story/<sid>.json
data/i18n/<locale>/storyline/<slug>.json
data/i18n/<locale>/topic/<slug>.json
data/i18n/<locale>/foundations/<slug>.json
```

Required fields:

```json
{
  "locale": "ko",
  "source_path": "/weekly/2026-W27",
  "source_hash": "<hash from current English source>",
  "translated_at": "2026-07-05T00:00:00Z",
  "model": "<translation model>",
  "review_status": "machine",
  "title": "...",
  "description": "..."
}
```

`scripts/translate.py` also writes `translated_from`, the hash of the English
each translated field came from. An artifact without it is valid; its next
Claude translation sends every field once.

Daily and weekly artifacts should be field-complete when possible:

- `title`
- `description`
- `intro`
- `highlights`
- `categories[].name`
- `categories[].summary`
- `categories[].articles[].title`
- `categories[].articles[].summary`

Do not translate or rewrite URLs, source names, publication dates, slugs, story
links, model names, product names, code identifiers, benchmark names, or other
evidence fields.

## 4. Compute and verify `source_hash`

`pipeline/render_static_pages.py` recomputes the source hash from the committed
English source. If the artifact hash is stale, the localized page is omitted.

The fastest verification path is:

```bash
python3 -m unittest tests.test_i18n_static_pages
```

If the test reports a stale hash, inspect the expected value with the renderer
helpers or refresh the artifact from the current English source.

## 5. Render static pages

Regenerate static output:

```bash
python3 pipeline/render_static_pages.py
```

Keep the commit scoped. The renderer can touch many generated pages and OG
cards. If the only intended output is a localized page, restore unrelated
generated output before staging:

```bash
git restore -- web/daily web/weekly web/story web/storyline web/topic web/foundations web/og web/index.html web/map.html web/foundations.html web/sitemap.xml
```

Do not restore the intended `web/<locale>/...` page.

## 6. Validate exposure

Run:

```bash
python3 -m py_compile pipeline/render_static_pages.py
python3 -m unittest tests.test_i18n_static_pages tests.test_site_chrome
git diff --check
```

Check the rendered page contains:

- `<html lang="<locale>">`
- canonical URL for the localized page
- `hreflang` links for localized, English, and `x-default`
- `data-language-link` action back to English
- translated body fields for daily/weekly pages

English source pages expose the localized language action only when the artifact
is fresh. `web/site-chrome.js` reveals that action only when the reader's
browser language matches the target locale.

## 7. Playbook overlays

Do not show English Playbook overlay cards on localized recaps.

Today `data/playbook/source-index.json` is English-only and there is no
`data/i18n/<locale>/playbook/source-index.json` contract. Localized daily and
weekly pages suppress Playbook overlays until a locale-specific source index
exists.

## 8. Commit

Stage only the intended files:

- translation artifact under `data/i18n/<locale>/...`
- rendered localized page under `web/<locale>/...`
- renderer/test/doc changes, if any

Keep these changes separate from runtime feed data commits.
