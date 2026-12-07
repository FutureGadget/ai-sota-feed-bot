# Home sections: what the home page shows after the Brief

The home page shows a module for each editorial section after the Brief ends.
A reader who finished the Brief sees what else the site published, without
opening a menu. The owner decided this on 2026-12-06
(`docs/design-docs/decision-log.md`, "Section modules return to the home page,
after the Brief").

## Where the sections appear

Only on the default view: the Brief over the past 24 hours, on `/` and on each
`/<locale>/`. All, the views behind More, search and every other date range
show none of this.

Page order on that view:

1. Masthead, view bar and the top five stories.
2. The rail beside the top five: today's lesson (a technique and a concept),
   the "Also new" index, the daily recap link and the email signup.
3. The rest of the Brief, the collapsed "More from the past 24 hours" row, and
   the "You're caught up" line.
4. The zone "Beyond today" with the sections below.

Above the first story only the masthead's one-line deck was added (2026-12-07);
nothing sits between the view bar and the list
(`tests/test_home_template.py` `FirstScreenTest`).

## The sections

The order is fixed. It does not change between visits or between readers.

| Order | id | Name | Shows | Shape |
|---|---|---|---|---|
| 1 | `storylines` | Storylines | the 3 most recently updated storylines | timeline rows: a dot per day, day and story counts, the newest development |
| 2 | `radar` | Model Radar and Skill Radar | the 3 newest model releases, one row per base model; the top 3 of the Skills Rising lane | two compact tables with their source attribution |
| 3 | `weekly` | This week | the newest weekly recap | one wide band: the video still (else the share image, else none), the week's date range, its story count and 3 numbered highlights |
| 4 | `playbook` | Playbook | the newest edition | its first 3 cards: problem, apply, result, effort |
| 5 | `map` | Agent Know-How | the 3 most recently updated topics | a change log: topic, what was added, date |
| 6 | `foundations` | Foundations | the 3 most recently updated concepts | the question in large type and its summary, held to three lines |
| 7 | `community` | Community | the newest thread | title, score, the top comment, the comment count |

The daily recap has no section: it retells the stories the reader just read,
and the rail links it. Voices and the explainer videos have none either.

The model table always shows the attribution lines of the sources its numbers
come from. Their data terms require it.

## Section header

Each header names the section, states its rhythm (from `period_days`:
"Every 6 hours", "Daily", "Weekly") and its last change ("updated 2d ago"),
links to the section's full page and has a Collapse button. On a desktop the
header is a narrow column beside the content; on a phone it is a row above it.
A collapsed section is one line: its name, why it is collapsed ("you're up to
date", "no update since Dec 4", "closed"), the "New" mark when something in it
is new, and an Open button. Opening a read or stale section shows it for this
page view only; opening a closed one clears the reader's choice.

## Open, read, stale and closed

A section is in exactly one of four states. The first rule that matches wins.

| State | When | Shown as |
|---|---|---|
| closed | the reader collapsed it by hand | one line, with a mark when something is new |
| stale | its newest content is older than two of its own periods | one line |
| read | the reader opened every item it shows | one line |
| open | otherwise | the full module |

- "Opened" comes from the editorial reader state (`nav-update-indicators.md`).
  A page in another language marks its piece read only when its translation is
  current for the English source.
- The radar band tracks no items, so it is never "read". It marks rows that are
  new since the reader's last visit.
- Only Weekly, Playbook, Community and the radar band can be stale. Agent
  Know-How and Foundations are reference pages and show their last three
  updates however old they are.
- A reader opens a collapsed section from its line. A hand-collapsed section
  stays collapsed in that browser until the reader opens it. There is no "hide
  forever".
- A first-time visitor has opened nothing, so every section that is not stale
  is open.

Periods and the stale switch per section are in `config/home_sections.yaml`.

## Today's lesson in the rail

The first thing in the rail is a lesson: "Try this today", one Playbook card
(its title, then Problem, Apply and Result, with the area and effort in the
corner and "More techniques →" to the Playbook), and "Concept of the day", one
Foundations concept (its question and summary, with "Read the explanation →" to
the concept page). Both are shown in full: no field is clamped or cut. A reader
should leave the page with something to try and something to understand, not
only links (decision log, 2026-12-07).

Every reader sees the same technique and the same concept on the same calendar
day in their own time zone. What each day showed is on record
(`data/lesson/shown.json`), because it cannot be worked out again from the
catalogue: a concept is updated, an edition lands at noon, and a pick
recomputed afterwards is no longer the one readers met. The hourly feed run
keeps the record (`python pipeline/home_sections.py record`) and is the only
thing that changes the lesson. The payload is that record plus the days
planned after it, and the page looks its day up (`lessonOfTheDay` in
`web/home-sections.js`). No reader state is stored.

- An open day shows the newest item that has never shown. A new edition's
  cards therefore take consecutive days, in their order.
- With no such item, the day shows the one shown longest ago. An item comes
  back only after every other one has had its turn: 23 days for a technique
  and, with the 27 concepts of 2026-12-07, 26 days for a concept.
- A day picks among the 24 newest cards (`lesson.techniques`), so a replay
  stays close to the current stack and within the editions the translated
  pages hold, and among the 60 most recently updated concepts
  (`lesson.concepts`). A concept that has shown keeps its turn when it is
  updated. Among the concepts not yet shown, the most recently updated goes
  first.
- The run records tomorrow with today, because a reader east of UTC is
  already there, and yesterday on its first run.
- A day on record never changes. A run only takes note of a new item, and the
  item shows from the first day that run leaves open: two days after it
  lands, three when it lands after the day's last run.
- Nothing moves between two runs. The record also holds the items the last
  run knew, with their dates, and the planned days are picked from those. An
  edition that lands or a concept that is updated in between changes no
  planned day, so the days a payload plans are the days the next runs record,
  even when runs are missed. One case is not covered (known gap, 2026-12-07):
  when no run has happened for about ten hours or more and a pick of the last
  few days is withdrawn in that gap, the page gives it a stand-in that the
  record does not write, so a planned day can change once and an item can show
  two days running.
- A pick whose edition or concept was withdrawn gets a stand-in. The page
  shows it at once and the next run records it after the withdrawn pick, for
  yesterday, today and tomorrow.
- An item never shows before its own day.

With fewer than 15 items to pick from, an item returns within two weeks; no
rule can avoid that.

The payload holds 28 days (`lesson.days`): the days on record from yesterday
(a reader west of UTC is still there), then the days planned after them. Past
its last day the page carries the list on the same way: each entry in turn,
the one shown longest ago first. A record file that cannot be read is never
written over: the run fails that step and the page plans its days as if
nothing were on record. A card tagged with more effort than
`lesson.max_effort` (`medium`)
never shows: the label says "today". It still shows in the Playbook section
and on `/playbook`. The lesson shows on the default view only, like the zone
and the index. On a translated home page a card is in that language when its
edition's translation is current for every card, a concept when its own
translation is current; otherwise it is English and marked as English.

A concept's translation carries its `question` (`pipeline/i18n_fields.py`,
since 2026-12-08). On nearly every concept the question is the title, and a
translation written before that date holds the question in English, so there
the translated title is shown. A concept that words the two differently
follows its translated question, here and in the Foundations section.

Screenshots: `docs/assets/home-lesson-2026-12-07/` (`en-desktop-light.jpg`,
`ko-desktop-dark.jpg`, `en-phone-dark.jpg`, `ko-phone-light.jpg`;
`before-en-desktop-light.jpg` is the same page before the change).

## The "Also new" index in the rail

One line per section that has something new for this reader, each a link that
jumps to that section and moves focus to its heading. A section counts as new
when it is open and shows at least one item with status `new` or `updated`, or,
for the radar band, at least one new row: a model released, or a skill first
seen, on a day after the reader's last visit (the home page's own last-visit
time). A reader with nothing new sees no index. The index carries no content of
its own; each line names the section and a count ("2 moved", "3 new models",
"new recap", "new edition", "2 updated", "new thread").

The rail scrolls with the page beside the top five (`feed-front-page.md`).

## Length

Every open section fits within one phone screen (390 x 844). On a phone the
Playbook cards and the two radar tables become a row the reader swipes
sideways. Measured on 2026-12-06 with the committed data, the tallest open
section at 390px is 707px (This week in Russian).

## In the browser

`web/home-sections.js` draws the zone; `docs/FRONTEND.md`, "Home sections",
describes its parts. A by-hand collapse is kept in `localStorage` under
`ai_feed_home_sections_v1` (`{ closed: { <id>: true } }`) and moves with the
reader's data between browsers; the once-a-day view log
(`ai_feed_home_section_views_v1`) stays in its browser. A payload that fails to
load leaves the page as it was, and the crawler copy stays hidden from a
scripted reader.

## Languages

An item shows in the page's language when a current translation exists for
every text field it shows. Otherwise the whole item is English and is marked
as English, as feed cards are. Headers, labels and rhythm lines are always
translated. Model and skill names are never translated. The modules read the
artifacts under `data/i18n/<locale>/` that the daily translation run produces.

An Agent Know-How item shows its topic's translated title and the translated
title of its newest entry, which a topic translation holds at the same place in
`entries` as the English topic. A Playbook edition that the rail lesson picks
from (the `lesson.techniques` newest cards) is a translation candidate at any
age, in every language (`export_i18n_candidates.home_playbook_editions`):
the `/playbook` window of nine days would otherwise leave most of a month of
lesson days in English.

## Data

`pipeline/home_sections.py` builds one payload per language from the published
outputs of every section, and the static-page renderer writes it to
`web/home-sections.json` and `web/home-sections-<code>.json`. The deploy build
regenerates them, and every data commit triggers a deploy, so a section is
never older than the last commit that changed its content. Beside `sections`
the payload carries `lesson`, the technique and the concept of each day. The payload holds no build timestamp: an unchanged build writes the same
bytes. The shape is in `docs/generated/db-schema.md`.

Each home page also carries a plain HTML copy of today's technique and
concept, in full, and of the sections between
`<!-- sections-seed:start -->` and `<!-- sections-seed:end -->`, for crawlers
and readers without JavaScript. The browser replaces it.

## Measurement

| Event | Fired when | Properties |
|---|---|---|
| `home_section_view` | an open section is at least half on screen (or covers half the screen, when it is taller than the screen) for one unbroken second; once per section per UTC day in a browser | `section` |
| `home_section_click` | a link inside a section is followed | `section`, `id` (the item's catalog id, `header` for the section's page link, the row's name for a radar row), `position` (1-based, 0 for a header link) |
| `home_section_collapse` | the reader collapses or opens a section by hand | `section`, `collapsed` |
| `home_index_click` | a line of the "Also new" index is followed | `section` |
| `home_lesson_view` | a lesson block is at least half on screen (or covers half the screen) for one unbroken second; once per kind per UTC day in a browser, in the same view log as the sections (`lesson:technique`, `lesson:concept`) | `kind` (`technique` or `concept`), `id` (the card's id or the concept's catalog id) |
| `home_lesson_click` | a lesson link is followed | `kind`, `id`, `target` (`title` or `more`) |

A collapsed line is not a view: it has nothing to click.

`pipeline/home_section_metrics.py` rolls the section and index events up per week into
`data/metrics/home_sections.json`, and the daily ops summary prints them
(`docs/status/home-section-metrics.md`).

## Retirement rule

Three weeks after release, a section that readers saw and never clicked loses
its home slot and goes on the retirement list of phase 5 of
`docs/exec-plans/active/2026-12-04-ui-simplification.md`. The owner decides the
retirement. With about 18 returning readers the rule is "seen and never
clicked", not a click rate.

The lesson events stay out of that rollup and of this rule. The lesson is read
in place, in full, so a reader who learned from it has no reason to click, and
"seen and never clicked" would judge it on the wrong signal.

## What did not change

Email digests, push notifications, the Desk menu, ranking, and every content
routine. The in-feed inserts are gone except the notice that a storyline the
reader follows moved (`live-feed.md`, "Editor's Desk inserts").
