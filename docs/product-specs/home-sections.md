# After the Brief: "What are you trying to fix?", and the rail's lesson

A reader who finished the Brief gets one next step: a row of 11 problems people
have with agents, each a link to the Agent Know-How page that opens with
techniques to try. It replaced seven section modules ("Beyond today") on
2026-12-25 (`docs/design-docs/decision-log.md`, "One row of problems replaces
the home page's section modules").

## Where it appears

Only on the default view: the Brief over the past 24 hours, on `/` and on each
`/<locale>/`. All, the views behind More and every other date range show
neither. Two exceptions show the row alone, on any view: a search that finds no
story, and a visit through the footer's "What are you trying to fix?" link
(`/#homeProblemsHead`), which also scrolls to it once the feed is drawn.

Page order on that view:

1. Masthead, view bar and the top five stories.
2. The rail beside the top five: today's lesson (a technique and a concept),
   the daily recap link and the email signup.
3. The rest of the Brief, the collapsed "More from the past 24 hours" row, and
   the "You're caught up" line.
4. The row "What are you trying to fix?".

Nothing sits between the view bar and the list
(`tests/test_home_template.py` `FirstScreenTest`).

## The row

One cell per Agent Know-How problem area, in the order of `/map`, then a link
to all topics. A cell holds the problem in a builder's words ("My agent costs
too much") and how many Playbook techniques its page has. The phrases are UI
text (`problems.*` in `config/ui/<code>.json`), so they exist in every language. The search words of each area are `search.words.*` in the same files.

A cell opens one topic page of its area, not the area on `/map`: the topic page
opens with "What to try", and it exists in every language while `/map` is
English only. `PROBLEMS` in `pipeline/home_sections.py` names the area, the
topic and the phrase. Where an area has several topics, the topic is the one
that answers the phrase and has techniques; the others are one click further,
on that page and on `/map`.

Four columns on a desktop, three on a tablet, one on a phone. The order is the
same for every reader and holds no reader state.

## Search finds topics

The home search also looks through every Agent Know-How topic and shows up to
five, above the stories, with a link to all of them. A topic matches when it
holds every typed word: the phrase of its problem area ("agent costs too much"
finds the three cost topics), its title, or its slug, in the page's language or
in English. A typed word matches the start of a word (anywhere in it in Korean
and Chinese), a final "s" is ignored, and one or two letters find nothing. The
topics the row opens come first.

The topics come from `topics` in the payload below, written by the hourly run,
so a new topic or area is found with no step of its own. `matchTopics` in
`web/home-sections.js` is the rule.

## How it stays current

No routine has a step for the row. The hourly feed run and every deploy build
write it again from the published wiki and Playbook, so a new card raises its
topic's count on the next run.

| What could break it | What catches it |
|---|---|
| A routine removes a topic the row opens | `build_wiki.py` refuses to drop a topic that published cards link to, in that routine's own run |
| A new area is added with no problem | `tests/test_home_sections.py` `ProblemTableTest` fails |
| A phrase is missing in a language | the same tests, and `tests/test_ui_dictionary.py` |
| A topic is unpublished anyway | the render leaves its cell out, so no link breaks and the hourly run goes on; the daily ops summary names it in `home_problems_missing` |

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
never shows: the label says "today". It still shows on
`/playbook` and on its topic page. The lesson shows on the default view only,
like the row. On a translated home page a card is in that language when its
edition's translation is current for every card, a concept when its own
translation is current; otherwise it is English and marked as English.

A concept's translation carries its `question` (`pipeline/i18n_fields.py`,
since 2026-12-08). On nearly every concept the question is the title, and a
translation written before that date holds the question in English, so there
the translated title is shown. A concept that words the two differently
follows its translated question.

Screenshots: `docs/assets/home-lesson-2026-12-07/` (`en-desktop-light.jpg`,
`ko-desktop-dark.jpg`, `en-phone-dark.jpg`, `ko-phone-light.jpg`;
`before-en-desktop-light.jpg` is the same page before the change).

## In the browser

The row is in the page's HTML, for readers and crawlers alike.
`web/home-sections.js` hides it off the default view, draws the lesson and
sends the events below. The once-a-day view log
(`ai_feed_home_section_views_v1`) stays in its browser. A payload that fails to
load leaves the rail without a lesson and the row as it was.

## Languages

The row's text is always in the page's language, and a cell links the topic's
page in that language when it exists. A lesson item follows its own
translation, as described above.

A Playbook edition that the rail lesson picks from (the `lesson.techniques`
newest cards) is a translation candidate at any age, in every language
(`export_i18n_candidates.home_playbook_editions`): the `/playbook` window of
nine days would otherwise leave most of a month of lesson days in English.

## Data

`pipeline/home_sections.py` builds one payload per language, and the
static-page renderer writes it to `web/home-sections.json` and
`web/home-sections-<code>.json`: `problems`, the row's cells, `topics`, what the
search looks through, and `lesson`, the
technique and the concept of each day. It holds no build timestamp: an
unchanged build writes the same bytes. The shape is in
`docs/generated/db-schema.md`.

The same payload makes the markup between `<!-- sections-seed:start -->` and
`<!-- sections-seed:end -->` in each home page: the row, and a plain copy of
today's lesson for crawlers and readers without JavaScript. The head's inline
script marks a scripted page and one rule hides that copy there.

## Measurement

| Event | Fired when | Properties |
|---|---|---|
| `home_section_view` | the row is at least half on screen (or covers half the screen, when it is taller than the screen) for one unbroken second; once per UTC day in a browser | `section` (`problems`) |
| `home_section_click` | a link in the row is followed | `section` (`problems`), `id` (the problem area, or `all`), `position` (1-based) |
| `home_lesson_view` | a lesson block is at least half on screen (or covers half the screen) for one unbroken second; once per kind per UTC day in a browser, in the same view log as the row (`lesson:technique`, `lesson:concept`) | `kind` (`technique` or `concept`), `id` (the card's id or the concept's catalog id) |
| `home_lesson_click` | a lesson link is followed | `kind`, `id`, `target` (`title` or `more`) |
| `home_search_topic_click` | a topic the search found is followed | `id` (the topic), `position` (1-based) |

`pipeline/home_section_metrics.py` rolls the section events up per week into
`data/metrics/home_sections.json`, and the daily ops summary prints them
(`docs/status/home-section-metrics.md`).

## Review rule

Three full weeks after release the daily ops summary says whether readers saw
the row and never clicked it. The owner decides what happens then. With about
18 returning readers the rule is "seen and never clicked", not a click rate.

The lesson events stay out of that rollup and of this rule. The lesson is read
in place, in full, so a reader who learned from it has no reason to click, and
"seen and never clicked" would judge it on the wrong signal.

## Screenshots

The row: `docs/assets/home-problems-2026-12-25/` (`en-desktop-light.jpg`,
`ko-desktop-dark.jpg`, `en-phone-light.jpg`, `ko-phone-dark.jpg`).
