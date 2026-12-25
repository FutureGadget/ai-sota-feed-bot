# UI simplification: one promise, one product, a Library for the rest

**Date:** 2026-12-04
**Owner decision:** approved 2026-12-04 (see `docs/design-docs/decision-log.md`,
"One promise, the Brief as the product, a Library for the rest").

## Status

| Phase | What | Status |
|---|---|---|
| 1a | Remove four modules from the home page | shipped |
| 1b | Collapse the feed tabs to Brief and All | shipped |
| 2 | Simplify navigation | not started |
| 3 | Rebuild the daily and weekly email to match the web | not started |
| 4 | Trim the recap page headers | not started |
| 5 | Measure, then decide what to delete | not started |

## Problem

The site grew one surface at a time. A first-time visitor cannot tell what the
product is, because every surface advertises itself on the home page and in the
menu.

Measured on the local preview at commit `ddd5d065e3`:

- Six blocks sit above the first story on `/`: the headline, the tab bar
  (eight tabs, a range picker, search), the Skill Radar strip, the Watch
  module, the Editor's Desk strip and the Model Radar rail.
- The first story headline starts at y=754 of a 900px desktop viewport and
  y=689 of an 844px phone viewport.
- The home page renders 354 buttons and 107 links.
- The Editor's Desk menu lists 12 destinations.
- The product states its value three ways: "The daily paper for AI engineers"
  (web headline), "Your AI brief" (email title) and "The finishable AI feed for
  platform engineers" (email footer).
- The daily email carries 65 links. 38 are per-item feedback thumbs. It also
  carries a Community block, and its links are blue while the site accent is
  red.
- `/daily` stacks a page title, a day picker, a collapsed "Latest in Daily
  recap" panel, a kicker and a second large title before any content.

## Evidence: what readers use

PostHog, 30 days ending 2026-12-04. Only 18 people visited on two or more
days, and that count probably includes the owner. Read the table as "what is
unused", not "what is loved".

| Surface | Pageviews by those 18 people |
|---|---|
| Home feed | 473 |
| `/daily` | 91 |
| `/story` | 39 |
| `/community` | 25 |
| `/storyline` | 18 |
| `/models` | 13 |
| `/skills` | 8 |
| `/weekly` | 6 |
| `/map` | 3 |
| `/playbook` | 2 |
| `/voices` | 1 |
| `/topic`, `/foundations` | 0 |

Home-page modules over the same window, all visitors:

| Module | Signal |
|---|---|
| "You're caught up" end of the Brief | reached by 13 of the 18 |
| Watch chips | toggled by 2 people |
| Model Radar rail | opened 14 times by 6 people |
| Editor's Desk strip | 22 clicks by 4 people |
| Editor's Desk menu | opened once |

Weekly returning readers (`data/metrics/weekly_returning_readers.json`) stayed
at 5 or 6 for the eight weeks from 2026-10-05 to 2026-11-23.

## Direction

**One promise.** The current headline stays: "The daily paper for AI
engineers." One line under it carries the promise, and the email uses the same
two lines: caught up on AI engineering in about 10 minutes, then you are done.

**One product.** The Brief is the product: the home feed on the web and the
daily email.

**Three tiers.**

| Tier | Surfaces | Where it appears |
|---|---|---|
| The Brief | Home feed, daily email | Home page, header "Today" |
| Memory | Weekly recap, Storylines, story permalinks | Header, and in context inside the Brief |
| Library | Playbook, Agent Know-How, Foundations, Model Radar, Skill Radar, Voices, Community | Section modules on the home page after the Brief (amended 2026-12-06). Not above the Brief, not in the header |

Library surfaces keep their URLs, their data and their routines. This plan
demotes them. It deletes nothing a reader can link to.

**Amended 2026-12-06** (decision log, "Section modules return to the home page,
after the Brief"). The home page shows a module per section after the Brief's
"You're caught up" line, and Storylines moves there from the rail. Those modules
replace the Library page this plan had in phase 2. Nothing is added above the
first story. Spec: `docs/product-specs/home-sections.md`.

**Amended 2026-12-25** (decision log, "One row of problems replaces the home
page's section modules"). The modules are gone; the row "What are you trying to
fix?" links the Agent Know-How pages instead. Where phase 2 and phase 5 speak
of home sections, read that row. The menu is unchanged until the owner decides
phase 2.

## Phases

Each phase is its own pull request. The order is removal first, then polish, so
no effort goes into a block that is later cut.

### Phase 1a. Remove four modules from the home page

- Remove the Skill Radar strip, the Model Radar rail (and its phone variant),
  and the Editor's Desk strip from `/`.
- Remove the Watch module's promo state. A reader with no watchlist sees
  nothing. A reader who watches at least one entity keeps the module. Watch
  chips on story pages and in the card menu stay.
- The home page becomes one column. Masthead, tab bar and list share the same
  left and right edges.
- Delete the code and artifacts only those modules used: `web/skills-strip.js`,
  `web/skills-strip.css`, `web/skills-top.json`, `web/models-top.json` and
  their writers.

Result, measured on the local preview: the first headline moved from y=754 to
y=399 on a 1440x900 desktop and from y=689 to y=390 on a 390x844 phone. `main`
is 980px wide at every viewport, the same as `/daily`, and the status line
sits under the headline because it no longer fits beside it.

### Phase 1b. Collapse the feed tabs

- The tab bar shows Brief and All. Platform, Research, Releases, News, Opinions
  and Saved move behind one filter control.
- Deep links to a tab keep working.

### Phase 2. Simplify navigation

- The header becomes Today, Weekly, Storylines, Library and Subscribe on every
  page, through `web/site-chrome.js` and the static page template.
- Retire the "Editor's Desk" name and dialog. Its install, notification and
  reading-data controls need a new place first.
- No Library page: the home sections list those surfaces, and each section
  header links to its full page. Whether the header keeps a "Library" link
  that jumps to those sections is decided when this phase starts. `/voices`
  and `/updates` keep a footer link.
- Update the footer, `llms.txt` and the sitemap to match.

### Phase 3. Rebuild the email to match the web

Daily (`publish/publish_email.py::render_daily`):

- Same masthead, headline and promise line as the web. Site palette and accent.
- Drop the Community block.
- Replace the per-item thumbs with one question at the end.
- Cut the footer to three links: read on the web, this week's recap,
  unsubscribe.

Weekly (`render_weekly`):

- Same masthead and palette.
- Drop "Reader favorites" and the Community block.
- Keep Highlights, By theme and Storylines.

Every language edition changes together. Verify with `--dry-run` renders and a
`--test` send to `EMAIL_TEST_TO`, in light and dark mode.

### Phase 4. Trim the recap page headers

- `/daily` and `/weekly` show one title and a small date control.
- Remove the collapsed "Latest in <section>" panel from the recap pages.

### Phase 5. Measure, then decide what to delete

Two to three weeks after phase 4 ships, read:

- weekly returning readers (the north star),
- the share of feed visits that reach the caught-up end (`catchup_view` over
  `feed_view`),
- subscribe conversions (`subscribe_success` over `subscribe_form_view`),
- pageviews per Library surface,
- views and clicks per home section (`home_section_view`,
  `home_section_click`, printed by the daily ops summary).

Then decide two open questions:

1. Which Library surfaces and their agent routines to retire. A home section
   that readers saw for three weeks and never clicked loses its slot and goes
   on this list.
2. Whether the home page should lead with the curated daily edition (19 picks)
   instead of the live feed (about 50 ranked stories). Until then the live feed
   stays the home page, because that is where the reading habit is.

## Out of scope

- Ranking, sources and the judge.
- The recap, storyline and Library content routines.
- Translations beyond the UI text each phase touches.

## Rollback

Each phase is one squash commit on `main`. Revert that commit to restore the
previous surface. No phase changes a data artifact that another system writes,
except phase 1a, which stops writing `web/skills-top.json` and
`web/models-top.json`. Reverting phase 1a restores both writers.
