# FRONTEND.md

The primary user surface is the website at https://www.llm-digest.com, with
RSS and scheduled email as retention channels.

## Shared site chrome

Every reader-facing page uses the same responsive header contract:

1. compact LLM Digest home link;
2. optional surface-primary action (Feed Search is the current example);
3. visibly labeled Browse control;
4. More actions for page utilities;
5. page title/status;
6. visible date/week/edition context controls where applicable.

Source assets:

- `web/site-chrome.css` — layout, dialogs, safe areas, focus, responsive and
  no-JavaScript behavior
- `web/site-chrome.js` — progressive enhancement, destination grouping,
  current-route state, dialog lifecycle, scroll locking, and focus restoration
- `pipeline/render_static_pages.py` — generated-page header, canonical
  destination registry, parent-route mapping, and static archive controls

The canonical Editor's Desk order is Live feed, Daily recap, Weekly recap,
Storylines, Playbook, Agent Know-How, Foundations, Model Radar, Voices, and
Email digest. Do not define a page-specific destination subset or reorder these
links.

### Extension rules

- Put global destinations in `.site-nav-fallback`.
- Put secondary page actions in `.site-actions-fallback`.
- Keep primary content controls outside both disclosures.
- Daily, Weekly, and Playbook selectors use `.site-context` with
  Previous/Current/Next controls.
- The fallback navigation must remain usable before JavaScript initializes.
- Shared JavaScript moves existing semantic nodes into native dialogs; it does
  not create the only copy of a link or action.
- Never add horizontal scrolling to global navigation or page actions.
- A client-rendered shell (`/storylines`, `/models`, `/playbook`,
  `/playbook/lab/<slug>`) marks its
  initial placeholder `class="state state-loading"` and reserves the fold with
  `section:has(> .state-loading) { min-height:100vh; }`, so the footer never
  paints under a one-line "Loading…" and jumps when the first render lands
  (CLS 0.53-0.74 before, 0.01-0.15 after at 1280px). Error and empty states
  keep plain `.state`. While the API was pending, before and after:
  ![Storylines, 1280px](assets/shell-loading-2026-12-08/storylines-1280.jpg)
  ![Playbook, 390px dark](assets/shell-loading-2026-12-08/playbook-390-dark.jpg)
  ![Skill Lab record, 1280px](assets/shell-loading-2026-12-08/skill-lab-1280.jpg)
- Generated pages are changed only through `pipeline/render_static_pages.py`.
  The home page in every language is changed only through
  `ui/templates/index.html` and `config/ui/<code>.json`
  (`pipeline/render_home.py`; see `docs/how-to/add-ui-text.md`). The same
  holds for the subscribe, offline and Playbook pages
  (`ui/templates/{subscribe,offline,playbook}.html`). The Playbook is written
  in a language only when `data/i18n/<code>/playbook/` holds its editions, so
  `/ko/playbook` exists and `/ru/playbook` does not. Never fork a page per
  language by hand: the hand-made Korean Playbook drifted until its script
  threw on every load.

### Chrome text in every language

- The shared scripts (`site-chrome.js`, `nav-updates.js`,
  `subscribe-inline.js`, `watchlist.js` and their lazy imports) and the home
  pages' `home-sections.js` read text
  through `tr()`, which uses the page's `window.UI` and global `t()`.
- Template pages (home, subscribe, offline, Playbook) embed both.
- Pages from `pipeline/render_static_pages.py` in a language other than
  English load `/ui-text-<code>.js?v=<content hash>` before `site-chrome.js`.
  `render_home.py` writes that file from `config/ui/<code>.json` with the same
  `window.UI` shape (locale, strings, localized links) and `t()` semantics.
  `window.UI.locale` also asks `/api/updates` for the page's language and tells
  Web Push which language the reader reads.
- The static header, navigation, page actions and footer come from
  `chrome_fragments(lang, section)`. A localized page
  (`localize_static_html_page`) is rendered in the English layout, from
  translated fields for storylines, topics and foundations, and swaps each
  English fragment for the same fragment in its language, so the two paths
  cannot drift.
- Product names stay as each dictionary has them: the Korean dictionary keeps
  "Editor's Desk" in English on purpose.
- `tests/test_static_page_language.py` pins all of this.

Product contract:
`docs/product-specs/mobile-site-chrome.md`.

## Site theme

Every page uses one theme, Precision (2026-11-07, softened for reading
2026-12-25): warm paper and ink, one red accent, Geist for text, headings and
labels, Geist Mono for code only, 1px lines, 8px controls, and a dark mode
designed alongside light.

Rules for comfortable reading, all owned by `web/site-chrome.css`:

- **Reading size:** `:root { font-size: 106.25% }`, 17px at the browser default.
  Every rem scales with it and it follows the reader's browser setting. A page
  never sets its own root size.
- **One large headline per page:** an editorial page title uses `--title-size`
  (about 32px on a phone, 45px on a desktop). The section name above it
  (`.site-page-heading h1`) is 1.125rem. A page with no headline of its own
  (`/skills`) gives that name `--title-size`.
- **Red is for actions and state:** links in text and link lists use `--link`
  (ink, with an accent underline in running text). Section labels use `--label`
  (muted). The one kicker above a title, a "More" link and a primary button
  stay `--accent`.
- **Labels are sans:** `--font-mono` resolves to the sans face, and `table` and
  `time` set tabular figures. Use `--font-code` for code.
- **Reading text is at least 1rem** with a line height of 1.55 or more.

`tests/test_site_chrome.py` pins the reading size, the title size, the two
colour roles and the code face.

- `web/site-chrome.css` owns the palette tokens (`--bg`, `--card`, `--border`,
  `--line-strong`, `--separator` (inline "·" separators), `--accent`, `--on-accent` (text on an accent fill), `--muted`, `--fg`, `--signal`, `--warm`, the
  editorial washes such as `--brief-wash`) for light and dark, plus the type
  tokens `--font-display`, `--font-serif`, `--font-sans` (all Geist),
  `--font-mono` (the data and label role, drawn in the sans face) and `--font-code` (Geist
  Mono, for code), set per script profile (below). The fonts are self-hosted in `web/fonts/` (SIL
  OFL) and staged by `scripts/build_site.py`. Every page already loads it.
- Every page preloads both woff2 files before `site-chrome.css`, and each
  stack names a metric-matched local face next ("Geist Fallback" on Arial,
  "Geist Mono Fallback" on Courier New, with `size-adjust` and ascent/descent
  overrides). Text keeps its width when the web font swaps in late, so lines
  don't rewrap. A new page needs the two preload tags (`WebFontLoadingTest`).
- Text on an accent fill (a solid button, an active tab, the video play
  button, the community "OP" tag) uses `--on-accent`: white in light, the
  dark ink in dark, because white on the dark accent (`#ff6369`) measures
  2.9:1. Never pair `background: var(--accent)` with a literal colour; the
  test sweeps every page source for it. Tailwind's `--primary-foreground` is
  `--on-accent` too.
- Page-local text hues (the storyline `--t-*` tones) hold 4.5:1 on `--bg`,
  `--card` and the wash in both themes (`BroadsheetThemeTest`).
- Pages and `pipeline/render_static_pages.py` templates consume these tokens
  and never redefine them. Page-local tokens are fine for things that are not
  palette, such as storyline timeline hues (`--t-*`) or layout knobs.
- `tests/test_site_chrome.py` (`BroadsheetThemeTest`, named for the previous
  theme) enforces both rules and checks that text tokens hold 4.5:1 contrast
  on `--bg`, `--card` and the wash. `--separator` holds at least 2.5:1 on
  `--bg` and `--card` while staying quieter than `--muted`; a "·" painted with
  `--border` disappears in dark mode, and the test rejects one.
- Avoid the old broadsheet devices when you touch a page: monospace all-caps
  kickers, left-border callouts, square controls. Use sentence-case labels and
  Basecoat components.

### Script profiles (2026-12-05)

Type adapts to the writing system through one set of tokens per profile in
`web/site-chrome.css`. The nearest `lang` attribute picks the profile, so a
language name in the language menu also renders in its own script's face.

| Profile | Languages | Sans stack after Geist | `--tight` | `--lead` | `--lead-floor` | `--display-scale` (phone) |
|---|---|---|---|---|---|---|
| default | en, ru | none named: the OS picks by `lang` | 1 | 0 | 0 | 1 (ru 0.94, phone 0.82) |
| ko | ko | Pretendard, Apple SD Gothic Neo, Noto Sans KR, Malgun Gothic | 0.3 | 0.2 | 1.25 | 0.86 (0.69) |
| zh | zh-tw | PingFang TC, Noto Sans TC, Microsoft JhengHei | 0 | 0.2 | 1.25 | 0.8 (0.69) |

- Pages consume the numeric tokens, never a language selector. Negative
  tracking is `calc(-0.02em * var(--tight, 1))`, body leading is
  `calc(1.5 + var(--lead, 0))`, display leading (display rules and any value
  under 1) is `max(0.94, var(--lead-floor, 0))`, and display sizes (28px and
  up, or a clamp whose maximum is) are `calc(<size> * var(--display-scale, 1))`.
  Each token is the identity on the default profile, so English tracking and
  leading never move. Phone is 640px and under.
- The default stack names no CJK family. Naming Korean faces first drew 96%
  of zh-tw Han text in Apple SD Gothic Neo.
- `--font-mono` is the data and label token. It is the sans face in every
  profile, so labels read like the text around them. `--font-code` is Geist
  Mono in every profile, for `code`, `pre`, `kbd` and `samp`.
- Korean wraps between words (`html:lang(ko) body { word-break: keep-all }`).
  Korean and Chinese follow strict CJK line rules (`line-break: strict`).
  Chinese has no spaces, so `site-chrome.js` marks word boundaries in zh
  headings with `<wbr>` (`Intl.Segmenter`) and `.cjk-words` keeps the words
  whole. Russian headings wrap long words (`overflow-wrap: break-word`) and
  never auto-hyphenate, which split product names ("Deep-Seek").
- Headings use `text-wrap: balance`, paragraphs and list items
  `text-wrap: pretty`.
- The size scale bottoms out at 12px (`.75rem`). Body text is 15-16px.
- `tests/test_site_chrome.py` (`ScriptProfileTest`, `TypeScaleTest`) enforces
  the stacks, the identity defaults, token ownership, and, over every page
  source, no text under 12px and no negative tracking, unitless leading or
  display size that bypasses its token.
- Localized recap pages take every chrome string from
  `render_static_pages.RECAP_COPY[locale]`; a new label needs both `en` and
  `ko` (`tests/test_readability.py`).
- Content caps keep agent-written titles readable: Korean recap title ≤ 40,
  highlight ≤ 100, category name ≤ 40 (`recap_i18n.py`); community post title
  ≤ 90 (English) / ≤ 45 (Korean) (`community.py`).

## Icons

Every icon is one set in `web/site-chrome.css`, which every page loads. Each
icon is a CSS mask painted with `currentColor`, so it takes the theme's text
color and works the same in templates, shells and JavaScript-built markup.

- Markup: `<span class="ico ico-<name>" aria-hidden="true"></span>` inside a
  control. The control keeps the accessible name (`aria-label` or visible
  text). Put a space between the icon and a text label; flex controls use `gap`.
- The set: moon, sun, globe, search, star, ellipsis, x, chevron-left,
  chevron-right, chevron-down, thumbs-up, thumbs-down, eye, eye-off, pin,
  share, mail, clipboard, zap, flame, trending-up, lightbulb, check.
- State lives in CSS: the theme button carries moon and sun and shows the one
  for the other theme; `[aria-pressed="true"] > .ico-star` fills the star with
  the accent. Scripts never swap glyphs in `textContent`.
- Shapes come from [Lucide](https://lucide.dev) (ISC License, notice in the CSS
  comment above the set): 24px grid, stroke width 1.75, round caps and joins,
  no fill except the saved star.
- To add an icon: take the Lucide SVG, set `stroke='%23000'` and
  `stroke-width='1.75'`, percent-encode `<` and `>`, and add one
  `.ico-<name> { --ico: url("data:image/svg+xml,...") }` line next to the
  others. Add only icons the markup uses.
- No emoji or glyph stand-ins in UI: not in templates, shells, scripts,
  renderers or `config/ui/*.json`. The exceptions are 🫧 (the hype flag) and
  text characters: arrows inside sentences and CTAs, and ✓ in confirmation
  copy. Dictionary strings never carry an icon; the template adds the span.
  `tests/test_icons.py` enforces this and that every used icon is defined and
  every defined icon is used.
- Touch targets: on `(pointer: coarse)` a compact control grows to a 40px hit
  box with equal padding, or a transparent border with `background-clip:
  padding-box`, and the same negative margin, so the layout does not move.
  Neighbouring hit boxes must not overlap.
- `@media (forced-colors: active)` paints icons in `CanvasText`.

## UI framework

Every page loads Tailwind CSS v4 + Basecoat, built into `web/ui.css` from
`ui/site.css` (Oat was retired 2026-11-07). `ui/site.css` supplies the bare
element defaults page CSS builds on; `<html data-ui-base="none">` opts a page
out, as `/subscribe` does. For new markup, use Basecoat classes
(`.btn`, `.input`, `.card`, `.field`, `.label`) for components and Tailwind
utilities for layout, with `text-brand`, `text-ink-muted`, `bg-wash` and
`font-display` for broadsheet colors and type. After editing `ui/site.css`,
the component list or a migrated page's classes, run `npm run build:css` and
commit `web/ui.css` (CI runs `npm run check:css`). Rules, token mapping, page
order and checklist: `docs/design-docs/ui-framework-migration.md`.

## Share images and icons

Share images use a white Precision palette (they appear outside the site) and
Geist. They did not take the 2026-12-25 paper tone: a new value redraws every
committed card.

- `pipeline/og_cards.py` draws the per-edition cards in `web/og/` during the
  feed run: brand mark and dateline, the page's red mono kicker, a Geist
  headline, a one-line summary (the recap's first highlight, or a storyline's
  latest change), and counts. No reading-time claims.
- `scripts/make_og_assets.py` draws the default card (brand, the feed
  masthead, the line under it), the "LD" logo, and the rule-mark icons. Re-run
  it when the brand, masthead or tagline changes.
- Fonts: vendored Geist in `assets/fonts/geist/` (OFL). Korean text falls back
  to Nanum Gothic from the workflow's `fonts-nanum`.
- `web/favicon.svg` is the vector rule mark (a red tile with three ruled
  lines, the same mark the header draws); keep it in step with `MARK_LINES`
  in `pipeline/og_cards.py`. `theme-color` meta tags and the web app manifests use
  the palette's paper.
- Web app manifests are generated: `pipeline/render_home.py` writes
  `web/site.webmanifest` (English) and `web/site-<code>.webmanifest` from
  `config/webmanifest.json` and each language's `meta.description`, with `id`
  and `start_url` at that language's root, and the install dialog screenshots
  in `web/install/` (`scripts/make_install_screenshots.py`). Edit the config,
  never the files.

Examples: `docs/assets/share-images-2026-11-07/` (current) and
`docs/assets/share-images-2026-10-10/` (the broadsheet cards).

## Feed front page

`web/front-page.css` sets the masthead (the title, its one-line deck and the
status line), the Brief's first five stories as "Today in 30 seconds" (a lead
and four more, each with its why line, floated down the text column beside the
`.fp-rail` aside, which scrolls with them), stories 6 to 12 as rows, and styles every
story card as a headline plus one source line, with share, hide, feedback and
the ranking reason in a `details.card-more` panel behind an ellipsis icon. On
desktop every row is a two-column grid whose source column lines up with the
rail. It resets the UI library's boxed `<details>` styles for that panel. Every
home page links it after its inline `<style>` so it wins ties with the ledger
rules. It reflows ordinary cards via `#list:has(> article.fp-lead)` without
wrapping them; keep `#list > article` as the card contract. Contract:
`docs/product-specs/feed-front-page.md`.

## Home sections

`web/home-sections.js` (an ES module the home pages load) and
`web/home-sections.css` draw the "Beyond today" zone after the Brief and, in
the rail, today's lesson (`[data-home-lesson]`) and the "Also new" index
(`[data-home-index]`). The rail is a size container (`.fp-rail-in`), so the
lesson's Problem, Apply and Result labels stack above their text when it is
narrower than 22rem. The page fetches `/home-sections.json` (or
`/home-sections-<code>.json`) beside the feed and hands it over in
`window.homeSectionsHost`, with its last visit, relative-time, link and
analytics helpers and the default-view predicate (`onHomeDefaultView()`). The
module keeps its rules pure (`sectionState`, `sectionNews`, `lessonOfTheDay`,
which looks today up in the days the build laid out, one renderer per section
id in `SECTIONS`, `lessonHtml`) for
`tests/test_home_sections_ui.mjs`, and touches the DOM and storage only in
`mount()`. The page rebuilds the rail on each feed render, so `sync()` fills
both rail slots again after each rebuild. It replaces the crawler copy in
`#homeSections` and adds `hs-live`; until then the head rule
`html[data-scripted] .home-sections:not(.hs-live)` hides the copy. Contract:
`docs/product-specs/home-sections.md`.

## Editorial discovery

`web/nav-updates.js` renders item previews in the Desk, feed and section roots.
`web/editorial-state.js` owns pure opened-version rules; shared row styling is
in `web/editorial-updates.css`. `/updates` (`web/updates.html`) provides the
complete Latest/Unread collection. It is linked as a secondary content action,
not inserted into or reordered within the canonical section navigation.
Dynamic Playbook/Lab pages report successful edition rendering through
`editorial:opened`. Contract: `docs/product-specs/nav-update-indicators.md`.

## Watchlist

`web/watchlist.js` and `web/watchlist.css` add Watch chips and the feed's
watchlist module. Any element with `data-watch-title` (plus optional
`data-watch-source` and `data-watch-context="story"`) is filled with one chip
per matching entity from `/watch-data.json`; an element that matches nothing
stays hidden. The feed renders that slot inside each card's `details.card-more`
panel and owns `#watchHome`, which stays hidden until the reader watches
something; `story_watch_html()` in
`pipeline/render_static_pages.py` emits the slot, stylesheet and script on
story pages that match. The script reuses the `.subscribe-inline` form styles
for its email offer. Contract: `docs/product-specs/watchlist.md`.
