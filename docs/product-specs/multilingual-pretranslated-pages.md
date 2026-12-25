# Multilingual pre-translated pages

## Goal

Make high-value LLM Digest pages discoverable and readable in non-English
languages by publishing pre-translated static pages. Do not depend on live
browser translation controls or client-side translation APIs.

The first target locale is Korean (`ko`). Additional locales use the same data
and routing contracts once the Korean path is proven.

## Non-goals

- Live client-side translation UI.
- Browser `Translator` API integration.
- Fully localized application chrome in v1.
- Translating source articles hosted by third parties.
- Personal language preference or account state.
- Localized live feed (`/ko/`) under this static-page contract. The feed is
  client-rendered from `/api/feed` and hourly ranking data, so it needs the
  separate localized feed-data/API contract in
  `docs/product-specs/localized-live-feed.md`.

## URL Contract

Localized pages live under a locale prefix and keep the English page shape:

| English | Korean |
|---|---|
| `/daily/2026-07-05` | `/ko/daily/2026-07-05` |
| `/weekly/2026-W27` | `/ko/weekly/2026-W27` |
| `/story/<sid>` | `/ko/story/<sid>` |
| `/storyline/<slug>` | `/ko/storyline/<slug>` |
| `/foundations/<slug>` | `/ko/foundations/<slug>` |
| `/topic/<slug>` | `/ko/topic/<slug>` |

The bare `/ko/daily` and `/ko/weekly` URLs serve the newest Korean edition
(`web/ko/daily/index.html`, `web/ko/weekly/index.html`, written by
`render_i18n_pages`), as `/daily` and `/weekly` do for English. The Korean
welcome email's button links there. Unlike the English hubs, the copy keeps
the dated page's canonical, so each edition stays one indexed URL.

The canonical URL remains the current page's language. Each localized page
emits `hreflang` alternates for available languages plus `x-default` pointing to
English.

## Data Model

Store translations as generated-but-reviewable artifacts separate from the
English source data:

```text
data/i18n/
  ko/
    manifest.json
    daily/2026-07-05.json
    weekly/2026-W27.json
    story/<sid>.json
    storyline/<slug>.json
    foundations/<slug>.json
    topic/<slug>.json
```

Each translation file includes:

- `locale`
- `source_path`
- `source_hash`
- `translated_at`
- `model`
- translated fields keyed by the source field name
- optional `review_status`: `machine`, `reviewed`, or `needs_update`
- optional `translated_from`: `{"version": <n>, "fields": {"<address>": "<hash>"}}`,
  the hash of the English each translated field came from (written by
  `scripts/translate.py`; the renderer ignores it)

`source_hash` is computed from the English fields that feed the localized page.
If it changes, the translation is stale and the localized page should either be
regenerated or omitted from the localized manifest.

Regenerating a stale page re-translates only what changed. The unit of
translation is the field: a field whose English hash appears in the old
artifact's `translated_from` keeps its translation, and only the rest go to the
model. A daily wiki edit that adds one entry to a topic page sends that entry,
not the page's 280 other fields. A change to untranslated data only (a
reordered list, a new evidence link) refreshes the artifact with no model call.

## Translation Scope

Translate reader-facing editorial text:

- recap titles, intros, highlights, category names, summaries, article
  summaries, and an article's action line (`do_this`)
- story brief titles, summaries, why-it-matters text, release highlights, and
  related-section labels
- storyline editorial overlays and item notes
- wiki/foundation page prose

Preserve exact technical terms unless the locale has an established translation:

- model names, company names, product names, library names
- acronyms such as RAG, MCP, RLHF, GPU
- code identifiers, URLs, dates, prices, percentages, and benchmark names

## Prioritization

Translate pages in this order:

1. Pages with the highest 60-day page views from PostHog.
2. Current daily and weekly recap pages.
3. Storyline and foundation pages with recent updates.
4. Story permalinks linked from the translated recaps.
5. Long-tail archive pages as budget allows.

The selector should write an input bundle with `path`, `surface`, `views_60d`,
`last_modified`, `source_hash`, and current translation status so the translation
routine can spend model calls only where they improve reader reach.

Current implementation note: `pipeline/export_i18n_candidates.py` exports
missing/stale translation candidates for the six static surfaces, with optional
English source payloads for an external translation system. It does not yet join
PostHog view counts; that is the next prioritization input to add. It orders
candidates by surface (playbook, storyline, foundations, topic, story), stale
before missing.

`i18n-translate.yml` translates every non-English language in
`config/locales.json`, one after another, with at most 400 pages and 30 minutes
per language. It runs after each push that changes the English of a storyline,
topic, concept or Playbook edition, and daily at 23:30 UTC. A changed page so
shows its English for about the time a run and a deploy take (14 minutes from
the storyline routine's push to the live translation on 2026-12-08), where it
waited up to 24 hours for the nightly run until then. Storylines, foundations
and topics are durable and always eligible, so a new language catches up on
them within about three runs.
Stories are eligible only within 2 days of publication, so the archive of about
10,000 stories is not translated. Budget and arithmetic:
`docs/how-to/translation-budget-and-quota.md`, sections 2a and 2b.

## Publishing Flow

1. Build an i18n candidate bundle from committed English data plus recent
   PostHog page-view counts.
2. Translate missing or stale candidates with a small language model.
3. Validate JSON shape, placeholder preservation, URL preservation, and
   `source_hash` alignment.
4. Render locale-prefixed static pages from `data/i18n/<locale>/`.
5. Emit `hreflang` alternates and include localized pages in `sitemap.xml`.
6. Commit translation data and rendered pages separately from runtime feed data
   when practical.

Agents should use `.agents/skills/add-translated-page/SKILL.md` for one-page
translation publishing. Do not add or refresh translated pages unless the user
explicitly asks for that work.

## Fallback Behavior

If a translation is missing or stale, do not serve a half-translated page. Link
to the English page and let normal browser translation remain a reader-owned
fallback outside the site UI.

A localized page keeps the full structure of its English page. A storyline,
topic or foundations page is rendered by the English page's own renderer from
the English source with the translated fields in place, so a field without a
translation stays in English and no section is dropped. A story page is still
the English page with its title, description and language actions localized. Do
not use a generic reduced translated-summary template that drops page-specific
sections.

APIs remain English in v1. Localized static pages are the first product surface
because they give crawlers, shares, and readers stable translated content.

## Current Implementation

The first Korean slice is implemented as one checked-in artifact per page type:

```text
data/i18n/ko/daily/2026-07-04.json
data/i18n/ko/weekly/2026-W27.json
data/i18n/ko/story/ee2eab4f35a2124a.json
data/i18n/ko/storyline/claude-fable.json
data/i18n/ko/topic/agent-cost.json
data/i18n/ko/foundations/context-compaction-safety.json
```

The daily and weekly artifacts are field-complete for their source recaps: they
translate the title, intro, highlights, category names/summaries, article
titles/summaries, and `do_this` on each article whose English version has one. The renderer overlays those fields onto the English recap
object and preserves source URLs, publication dates, source names, slugs, and
story links from the English data.

To add more translated pages, put the translated JSON in the matching
`data/i18n/<locale>/<surface>/...` path, set `source_path` to the English URL
path, and compute `source_hash` from the English source object the renderer
uses. `pipeline/render_static_pages.py` omits stale artifacts whose hash no
longer matches, then writes localized HTML under `web/<locale>/...`. Daily and
weekly pages render from localized recap objects so nested recap content is
translated. Storyline, topic and foundations pages render from the English
source with the artifact's translated fields in place (see "Translated page
bodies" below). Story pages adapt the complete English static page for that
URL. Fresh localized URLs are added to `web/sitemap.xml`, except a storyline
that is no longer in the served index: its page stays, its entry does not.

Recap Playbook overlays are locale-specific content. Today
`data/playbook/source-index.json` is English-only and there is no
`data/i18n/<locale>/playbook/source-index.json` contract, so localized recap
pages do not render Playbook overlay cards. Add the locale-specific index before
showing those cards on translated pages.

Today, the Worker exposes Korean pages for `/ko/daily[/<date>]`,
`/ko/weekly[/<week>]`, `/ko/story/<sid>`, `/ko/storyline/<slug>`,
`/ko/topic/<slug>`, and `/ko/foundations/<slug>`.

The live feed page remains English-only in this slice. The planned `/ko/` feed
is specified separately in `docs/product-specs/localized-live-feed.md`: it uses
a complete Korean snapshot of the default Brief feed, up to 20 cards, rather
than mixed per-card fallback as the normal localized experience.

When an English page has a fresh translated counterpart, the renderer emits a
hidden language action in the shared page actions. `site-chrome.js` reveals that
icon only when the target locale matches the reader's browser language, using
`navigator.languages` / `navigator.language`. For example, a reader with a
Korean browser on `/daily/2026-07-04` sees a compact `KO` globe link to
`/ko/daily/2026-07-04`. Korean pages emit the inverse `EN` action, which shows
to every reader whatever their browser language, so a reader who lands on a
translation can always go back to English.

### Language suggestion (2026-12-05)

On every page that carries language links (the generated home, subscribe and
Playbook pages, and every page `render_static_pages.py` builds), `site-chrome.js`
can add one line directly under the site bar, above the page heading:

> 이 페이지는 한국어로도 볼 수 있습니다. **한국어로 읽기 →** [Keep English]

- It appears when the reader has not chosen a language yet and the first
  language in `navigator.languages` that this page exists in is not the
  page's own language. A Korean browser (`ko-KR, ko, en-US, en`) on an English
  page sees it; `en-US, ko` does not, and neither does a browser with no
  edition of the page (`zh-CN` with only a `zh-tw` edition).
- The sentence and the link are in the suggested language; the button keeps
  the current page's language and is written in it. The link goes to the same
  page in that language. Nothing ever redirects.
- Keeping, accepting, or picking a language from the globe menu stores the
  chosen locale in `localStorage` (`ai_feed_language_choice_v1`, moved to the
  Home Screen app as a `keep` key, `web/reader-transfer.js`), and the line is
  never shown again.
- It is inserted while the chrome boots, before the bar's fixed-position
  spacer, so it is in place when the page first paints. One line on desktop;
  it wraps on a phone.
- The strings are `language.offer`, `language.read` and `language.keep` in
  every `config/ui/<code>.json`. One function, `render_home.language_link`,
  writes every language link for every page type and carries the target
  language's sentence and link text as `data-language-offer` and
  `data-language-read`; `language.keep` reaches scripts through the page
  dictionary (`tr()`), whose English fallback serves English static pages.
- Analytics: `language_suggestion_shown`, `language_suggestion_accepted` and
  `language_suggestion_kept`, each with `suggested` and `page_locale`.
- Tests: `tests/test_site_chrome_language.mjs`.

## Translated page bodies (2026-12-06)

`pipeline/i18n_fields.py` holds the one table of translated fields per page
kind (`SURFACE_CONTRACTS`) and the walk over them. The exporter lists a page's
fields from it, `scripts/translate.py` sends them, and the renderer puts the
translations back.

For a fresh storyline, topic or foundations artifact the renderer:

1. Copies the English source object and replaces each string the contract names
   with the artifact's string at the same address (`i18n_fields.overlay`).
   Nothing else is read from the artifact, so slugs, dates, links and evidence
   always come from the English source.
2. Renders that object with the English page's renderer
   (`storyline_page_html`, `topic_page_html`, `foundation_page_html`).
3. Localizes the result as before: language attribute, header and footer,
   canonical URL, alternates, share card and language links.

An `html` field is written into the page as it is, and a translation is model
output over text from untrusted articles. The overlay takes a translated `html`
field only when it holds exactly the tags of the English field, attributes
included (`i18n_fields.same_markup`). Inline tags may change order with the
word order. One thing may differ since 2026-12-08: how many times the field
uses bare `<strong>` and `<em>`, closed in order, where the English field uses
that tag too. A bold phrase often becomes two in another word order. A field
with any other new, changed, missing or unclosed tag stays in English. On the Korean artifacts fresh on 2026-12-06, 255 of 255 `html` fields
passed.

Not translated yet:

- Labels the page renderers write themselves, such as "Latest change",
  "Builder action", "Evidence trace" and "+ Follow this story". They are not in
  `config/ui/`.
- Section headings on topic and foundations pages (`sections[].heading`).
- Evidence notes on foundations pages, and entries a topic page shows from
  other topics.
- Story page bodies (`summary`, `why_it_matters`).

### Storyline narrative

Until 2026-12-06 the storyline contract named `editorial`, an object, and a
field path collects strings only, so the translator sent none of the narrative:
only `days[].items[].editor_note` was translated. The contract now names each
string the page shows: `editorial.tldr`, `whats_new`, `why_it_matters`,
`take_for_builders`, `status.state`, `status.detail`, `status.reenable`,
`beats[].kicker`, `beats[].headline`, `beats[].summary` and `open_questions[]`.

A contract that gains a field must reach pages already translated. The exporter
therefore lists an artifact as `stale` when its English is unchanged but its
field record (`translated_from`) lacks a string the contract names
(`i18n_fields.is_complete`). The translator reuses every stored field and sends
only the missing ones. An artifact without a record, written by hand or by a
recap agent, is still judged by its source hash alone.

The foundations contract gained `question` on 2026-12-08, the sentence the home
page shows for a concept. Where the question is the title, the stored
translation of that sentence is reused and nothing is sent.

### Retired translators

An artifact records the translator that wrote it in `model`. A name listed
under `retired_translators` in `config/translation.json` makes the exporter
list that artifact as `stale`, so the next run writes it again with the current
model, reusing none of its text. The first two names are `google-translate-v2`
and `google/gemma-4-e4b`. Google Translate wrote the Korean Playbook editions
of 2026-11-03, 11-10 and 11-17: the second reads "단일 상담원" for "single
agent", and all three were current by hash, so no run would ever have replaced
them. Only artifacts inside the run's window
are redone: old story and recap pages by those translators stay as they are.

## Acceptance Criteria

- No page loads `web/local-translate.js` or exposes live translation controls.
- `/ko/daily/<date>` can be generated from a checked-in translation artifact.
- Korean pages include `hreflang` links for Korean, English, and `x-default`.
- English pages with fresh translations expose a compact language action when
  the target locale matches the browser language.
- Korean pages always show the `EN` action.
- The sitemap includes localized URLs only when translations are fresh, and a
  localized storyline only while the storyline is in the served index. A
  localized story is listed only when its English page is indexed.
- Translation validation fails on lost URLs, placeholders, model names, or stale
  `source_hash` values.

## Recaps are translated by the recap agent (2026-11-19)

Daily and weekly recaps are no longer sent to Google Translate. The recap
routines write the Korean artifact themselves, in the same run as the English
recap, with `pipeline/recap_i18n.py` (`skeleton` → translate → `write`); the
artifact format is unchanged. `scripts/translate.py` skips `daily` and `weekly`
unless `--surface daily`/`weekly` is passed explicitly. Story, storyline,
topic, and foundations pages, and the live `/ko/` feed, still use Google
Translate.

The source hash ignores top-level fields attached after publication
(`I18N_VOLATILE_KEYS`, currently `video`), so a recap's Korean version stays
fresh when the video routine adds its video. Artifacts written with the older
full-object hash stay fresh (`i18n_hash_matches`).

## Recap article briefs (2026-12-04)

Every recap article with an archived brief shows it behind a "Read the brief"
toggle under its summary, on the daily and weekly pages in every language,
English included. The toggle is closed by default. An article with no brief
shows no toggle. On a daily page under 560px the brief stacks under the
summary in the article's single column. In weekly scan mode the brief stays
hidden with the summary until the reader expands the article.

The brief is in the page's language: English pages read
`data/i18n/en/briefs/`, written by the English card summaries
(`pipeline/summaries.py`), and each localized page reads its own
`data/i18n/<locale>/briefs/`, written by the localized feed builder. A page
never shows a brief in another language. The archive outlives the stores that
write it (30 days for the English summary store, 14 for the per-card
translations), so a recap keeps its briefs after its stories leave the feed.
Briefs exist only for cards summarized since 2026-12-01, so older recaps have
none.

![English daily recap at 1280px with one brief open, light theme](../assets/recap-briefs-2026-12-04/daily-en-1280-light-open.png)

![English daily recap at 390px with one brief open, dark theme](../assets/recap-briefs-2026-12-04/daily-en-390-dark-open.png)
