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
2. The rail beside the top five: the "Also new" index, the daily recap link and
   the email signup.
3. The rest of the Brief, the collapsed "More from the past 24 hours" row, and
   the "You're caught up" line.
4. The zone "Beyond today" with the sections below.

Nothing is added above the first story or between the view bar and the list
(`tests/test_home_template.py` `FirstScreenTest`).

## The sections

The order is fixed. It does not change between visits or between readers.

| Order | id | Name | Shows | Shape |
|---|---|---|---|---|
| 1 | `storylines` | Storylines | the 3 most recently updated storylines | timeline rows: a dot per day, day and story counts, the newest development |
| 2 | `radar` | Model Radar and Skill Radar | the 3 newest model releases, one row per base model; the top 3 of the Skills Rising lane | two compact tables with their source attribution |
| 3 | `weekly` | This week | the newest weekly recap | one wide card: title, 3 highlights, the share image or the video still |
| 4 | `playbook` | Playbook | the newest edition | its first 3 cards: problem, apply, result, effort |
| 5 | `map` | Agent Know-How | the 3 most recently updated topics | a change log: topic, what was added, date |
| 6 | `foundations` | Foundations | the 3 most recently updated concepts | the question in large type and a one-line answer |
| 7 | `community` | Community | the newest thread | title, score, the top comment, the comment count |

The daily recap has no section: it retells the stories the reader just read,
and the rail links it. Voices and the explainer videos have none either.

The model table always shows the attribution lines of the sources its numbers
come from. Their data terms require it.

## Section header

Each header names the section, states its rhythm and its last change
("Fridays · updated 2 days ago"), and links to the section's full page.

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

## The "Also new" index in the rail

One line per section that has something new for this reader, each a link that
jumps to that section. A section counts as new when it is open and shows at
least one item with status `new` or `updated`, or, for the radar band, at
least one new row. A reader with nothing new sees no index. The index carries
no content of its own.

## Length

Every open section fits within one phone screen (390 x 844). On a phone the
Playbook cards and the two radar tables become a row the reader swipes
sideways.

## Languages

An item shows in the page's language when a current translation exists for
every text field it shows. Otherwise the whole item is English and is marked
as English, as feed cards are. Headers, labels and rhythm lines are always
translated. Model and skill names are never translated. No translation is
created or refreshed for this feature: the modules read the artifacts under
`data/i18n/<locale>/` that the existing translation runs produce.

## Data

`pipeline/home_sections.py` builds one payload per language from the published
outputs of every section, and the static-page renderer writes it to
`web/home-sections.json` and `web/home-sections-<code>.json`. The deploy build
regenerates them, and every data commit triggers a deploy, so a section is
never older than the last commit that changed its content. The payload holds no
build timestamp: an unchanged build writes the same bytes. The shape is in
`docs/generated/db-schema.md`.

Each home page also carries a plain HTML copy of the sections between
`<!-- sections-seed:start -->` and `<!-- sections-seed:end -->`, for crawlers
and readers without JavaScript. The browser replaces it.

## Measurement

| Event | Fired when | Properties |
|---|---|---|
| `home_section_view` | an open section is at least half on screen for one second; once per reader per UTC day | `section` |
| `home_section_click` | a link inside a section is followed | `section`, `id`, `position` |
| `home_section_collapse` | the reader collapses or opens a section by hand | `section`, `collapsed` |
| `home_index_click` | a line of the "Also new" index is followed | `section` |

A collapsed line is not a view: it has nothing to click.

`pipeline/home_section_metrics.py` rolls these up per week into
`data/metrics/home_sections.json`, and the daily ops summary prints them
(`docs/status/home-section-metrics.md`).

## Retirement rule

Three weeks after release, a section that readers saw and never clicked loses
its home slot and goes on the retirement list of phase 5 of
`docs/exec-plans/active/2026-12-04-ui-simplification.md`. The owner decides the
retirement. With about 18 returning readers the rule is "seen and never
clicked", not a click rate.

## What did not change

Email digests, push notifications, the Desk menu, ranking, and every content
routine. The in-feed inserts are gone except the notice that a storyline the
reader follows moved (`live-feed.md`, "Editor's Desk inserts").
