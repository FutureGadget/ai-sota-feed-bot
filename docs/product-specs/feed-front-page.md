# Home page: the short list

Status: the only home layout since 2026-12-25, when Daniel picked it from three
drawn directions. It replaced "Today in 30 seconds" (2026-12-05). Decision
record: `docs/design-docs/decision-log.md` (2026-12-25, "The home page is a
short list that opens in place"). Site-wide palette and type:
`docs/FRONTEND.md`, "Site theme".

## What it is

The default view (`/` and each `/<locale>/`) is the Brief of the past 24 hours
as at most twelve numbered rows. A row shows a headline, its source and its
age, and opens in place. One row is open at a time; the first is open when the
page loads. The page does not choose or reorder stories: the order is the
Brief order from `/api/feed`, the reader order
([reader-order.md](reader-order.md)), and the list ends before the first card
with `reader_seat: ranked`, so a thin day shows fewer than twelve. The page
shows no reader tags or reasons on a row.

| Element | Treatment |
|---|---|
| Masthead | "What changed in your agent stack." and, at its right (under it on a phone), the day and "Updated {age}". The new-stories chip takes the place of the age ([live-feed.md](live-feed.md#live-cue-and-new-stories)). No story counts |
| Masthead, last line | "New: 7 models · 3 agent skill repos", only when something is new ([whats-new.md](whats-new.md)) |
| Closed row | Number, headline, "{source} · {age}", chevron. "New" and "Opinion" come before the source when they apply. On a phone the source line goes under the headline. The first headline is larger |
| Open row | The story's `summary_1line`, then its controls: "Read the original" (the article, in a new tab), "Summary" when the item has a `brief`, ☆ save, Share and "⋯", then any type, duration, language and storyline badge. A row without a summary shows the first sentence of the page excerpt, never under a translated headline and never for an opinion |
| After the last row | "{n} more stories from the past 24 hours →", a link to `/?label=all`. With nothing more, "You're all caught up" |
| Rail (beside the list; after it below 861px) | Today's technique and concept, each a title and a link ([home-sections.md](home-sections.md#todays-lesson-in-the-rail)), then the email form ("Get the daily recap by email", placement `feed_rail`). A reader this browser already subscribed sees no form |
| Under both | The row "What are you trying to fix?" ([home-sections.md](home-sections.md)) |

The list and the rail are siblings in `.home-main`, so a feed re-render never
rebuilds the rail or loses a half-typed email address.

Only these join the default view, after the last row and only when they apply:
the followed-storyline notice, the install card and the hidden-stories bar. A
reader who watches an entity sees the [watchlist](watchlist.md) module above
the list. The topic picker, the subscribe prompt and "Catch me up" show in the
other views, not here.

Screenshots: `docs/assets/home-short-list-2026-12-25/`.

## Tabs, date range and search

The view tabs, the date range and the story search are not on the default
view. They show as soon as the reader is on anything else: All (through the
link after the list), a view under More, Saved, another date range or a
search, whether by a tap or by URL. The `/` key opens the search from the
default view too. Choosing Brief with the past 24 hours returns to the short
list without them, and moves the focus to the list.

`syncViewControls()` sets `data-feed-browse` on `<html>` whenever
`onHomeDefaultView()` is false, and `front-page.css` does the rest. A reader
with pinned topics lands on those topics, so they see the controls.

The controls are two tabs, Brief and All, then one native select labelled More
with Platform, Research, Releases, News, Opinions and Saved, each with its
count. Choosing an option opens that view: Brief and All un-press and the
select shows the view as a filled pill, without its count (the status line
gives it). The range picker and search sit at the right. Both selects are as
wide as the option they show (CSS `field-sizing: content`, with a measured
width where a browser lacks it). At 390px the controls fit on one line in
every language. One table, `FEED_VIEWS` in `ui/templates/index.html`, defines
the views; the tabs, the options, the active state, the view names and the
onboarding topics derive from it. Filter chips show only for a non-default
lens or pinned topics.

The Brief on a 3, 7 or 30-day range is the same list of rows, with the
controls above it and no rail. Its order is the edition ranking's under the
editorial caps, with the top-band rules on its top
([feed-date-ranges.md](feed-date-ranges.md)), and it ends before the first
over-cap (`beyond_cap`) card. Every other view, and a search, shows every
story as a card.

### Story cards

Every card in the other views is:

- a small rank to the left,
- the headline, then
- one source line: source, time, type and New badges, the storyline badge,
  then ☆ save, Share and a "⋯" button. On desktop the source line sits in the
  right column: the source name on its own line, then the time and badges.

All, Platform, Research, Releases, News, Opinions, Saved and search use the
same cards at the same widths, so a long title never runs the full page width.

An opinion card adds its summary between the two (see [Opinions](#opinions)).
A video card adds the video's still (see [Videos](#videos)).

"⋯" opens a small panel holding everything a reader wants once: Hide,
the ranked-because line, the fresh/trend/boost signals, "Also covered by", and
the Useful / Not relevant / Hype row. One panel is open at a time; an outside
click or Escape closes it (Escape returns focus to "⋯"). A vote from an email
link opens the panel of the voted card. No other card shows an image. Every
language edition uses the same cards and the same panel. A short-list row has the
same save, Share and "⋯" inside its open panel.

The ranked-because line names the card's lane in the page's language: the
`slot.<name>` text in `config/ui/<code>.json` ("practitioner opinion",
"실무자 오피니언"), never the internal slot id. Every slot in
`config/ranking.yaml` has one in every language (`tests/test_slot_labels.py`);
a slot without one is left out of the line.

### Sharing a story

Share is one tap on every card, between ☆ save and "⋯", with the same size,
color and hit area as save (40px tall on a touch screen, with boxes that never
meet save's or "⋯"'s across the gap). It is an icon with an accessible name
(`card.shareLabel`) and a title (`card.shareTitle`). The "⋯" panel holds no
Share, so a card has exactly one.

A press shares the short link `https://www.llm-digest.com/s/<sid>`, where
`sid` is the story id `/story/<sid>` already uses (sha256 of the normalized
URL, first 16 hex characters). Every `/api/feed` card carries it as `sid`,
computed by `lib/story-sid.js`; it matches `pipeline/story_store.py`
`story_sid` (`tests/test_story_sid_parity.py`). The link is the same in every
language.

- On a touch device (`pointer: coarse`) with `navigator.share`, the share
  sheet opens with the story's title and the link. A cancelled sheet is silent.
- Everywhere else one click copies the link alone. The icon becomes a check
  and a "Link copied" note (`share.copied`) shows above the button for 2
  seconds, ending at the button's right edge so it never passes the list's
  edge on a 390px screen. The note is the card's `role="status"` region, so a
  screen reader hears it, and it is positioned, so the row never moves. A
  failed copy shows an x and "Could not copy the link" (`share.copyFailed`).
- `c` shares the selected card, next to `s` for save (the shortcuts dialog
  lists it).
- `item_share` keeps its fields: `share_url` is the short link, `method` is
  `web_share` or `clipboard` as used, and `placement` is `card`.

`/s/<sid>` (`api/share.js`) resolves like the older `/s?u=<url>`, which keeps
working for links already shared: a story with a `/story/<sid>` page gets a 302
there with `utm_source=share&utm_medium=social`; a story still in the feed data
gets its Open Graph page, which sends a person to `/?item=<url>` where the feed
highlights it; an unknown or aged-out sid gets the generic card and lands on
the feed. The handler accepts only 16 lowercase hex characters, and the Worker
routes only that shape (`lib/story-sid.js` `SHARE_PATH_RE`). Both forms look
the story up by sid in `served/share_index.json`, which
`scripts/build_served_data.mjs` keys by sid at deploy, or by walking the feed
data when that file is absent.

A card without a `sid` (a story saved before cards carried one) shares the
`/s?u=<url>` form.

Screenshots: `docs/assets/card-share-2026-12-11/` (`lead-copied-1440-light.jpg`,
`ko-copied-390-dark.jpg`, and `more-panel-1440-light.jpg`, the panel without
Share).

### Briefs in the short list

A feed item may carry `brief`, a 3-5 sentence summary of the article in the
card's language. An open row whose item has one shows a "Summary" button
(`card.briefCue`) that opens it under the one-line summary. No other view
shows a brief.

### Opinions

A post from a practitioner the feed watches on X is an opinion: the API sets
`type: 'opinion'`, with the author in `publisher_name` ("Thorsten Ball
(@thorstenball)") and a third-person `summary_1line` that says what the person
said and in what context. Opinions stay ranked in the Brief and have their own
view, Opinions (`label=opinion`), under More after News. News no longer
includes them.

An opinion card differs from a story card in four ways:

- The source line names the author ("Thorsten Ball"), not the feed slug. The
  handle is the name's tooltip. Without `publisher_name`, the handle from the
  post URL stands in.
- The type badge reads "Opinion" (`badge.opinion`). A short-list row shows it
  while closed, because the headline is someone's words.
- The summary is always visible under the headline of a card, muted, at list
  size (`.opinion-summary`); a short-list row holds it, and the author's
  credential, in its panel. A post's title is
  its first words ("thanks", "Hell yes!"), so the summary carries the context.
  It is cleaned like any card summary: a summary that only echoes the title
  is dropped, and nothing replaces it.
- A card's headline is a plain link to the post on X and sends `click`. An
  opinion never offers a brief.

Screenshots: `docs/assets/feed-opinions-2026-12-03/`
(`en-desktop-lead-light.jpg`, `en-desktop-headline-dark.jpg`,
`en-desktop-opinions-tab-light.jpg`, `en-mobile-headline-dark.jpg`,
`ko-desktop-lead-dark.jpg`, `ko-mobile-opinions-tab-light.jpg`). They were
taken before the API sent `type: 'opinion'`, with the browser marking the
committed X posts as opinions and placing one in the top five.

### Videos

A card whose link names one YouTube video (`youtu.be/<id>`, or
`youtube.com/watch?v=`, `/shorts/`, `/embed/` or `/live/` with the id) shows the
video's still. The client takes the id from the URL (`youtubeVideoId` in
`ui/templates/index.html`), so a video card from any path gets one: the Brief
ledger, the run pool, a Saved snapshot, or another source that links a video.
Only video cards show an image; article images stay off the feed.

- On a card the still sits at the right of the text column, 7rem wide at 16:9,
  beside the headline. On a phone it is 6rem and the source line runs full
  width under both. It loads `mqdefault.jpg` (320x180), which every video has,
  lazily.
- A short-list row shows the still in its open panel, 9rem wide, and none while
  closed.
- A centred play mark sits on every still. The still is a second link to the
  video for the pointer only (`tabindex="-1"`, `aria-hidden`); the headline
  stays the one link a keyboard or screen reader reaches. A click on the still
  is tracked as the same `click` as the headline.
- YouTube answers a missing still with a 404 whose body is a 120x90 grey
  placeholder, which a browser loads without an error. The page treats a
  still that loads at 120px wide or less as missing: the card drops the still
  and renders as a plain card.

Screenshots: `docs/assets/feed-video-thumbs-2026-12-05/`
(`en-desktop-list-light.jpg`, `en-desktop-lead-light.jpg`,
`en-desktop-second-dark.jpg`, `en-mobile-list-dark.jpg`,
`ko-mobile-lead-light.jpg`). The lead and beside-the-lead shots move a video
into the top five in the browser.

Older layouts: `docs/assets/feed-front-page-2026-10-09/`,
`docs/assets/broadsheet-theme-2026-10-10/`,
`docs/assets/feed-simplified-2026-10-10/` and
`docs/assets/feed-thirty-seconds-2026-12-05/`.

## Interaction contract

Rows are feed articles (`#list > article.story-row[data-item-key]`) with no
wrapper, so save, share, hide with undo, swipe-to-hide, `j`/`k` selection,
focus restoration, impressions and click tracking behave as on cards.
`briefPlaces()` and `briefLayout()` in `ui/templates/index.html` own where the
list ends (`BRIEF_STORIES = 12`); `tests/test_feed_front_page_layout.mjs` runs
them.

- The headline is a real link to the article with `data-row-toggle`,
  `aria-expanded` and `aria-controls`, and its hit area is the whole closed
  row. A plain click, Enter or Space opens or closes the row.
  Cmd/ctrl/shift/alt-click, middle click, long-press and the `o` shortcut open
  the article.
- Opening a row closes the open one, and its brief. The pressed row stays
  where it is on screen, also when a longer row above it closes.
- `openRowKey` and `openBriefKeys` hold what is open, and rows render from
  them, so a feed refresh or a save or hide keeps it.
- Opening a row sends `row_open`, opening its brief `brief_open`, both with the
  fields of `click`. Closing the brief sends `brief_close` with `open_ms` and
  `closed_by: 'reader'`; leaving the page with it open sends
  `closed_by: 'leave'`, and coming back restarts its clock. "Read the
  original" and modified headline clicks send `click`.
  `pipeline/auto_tune.py` counts only `click`.
- Opening a row does not select it. Enter on a focused control belongs to that
  control; Enter on a selected card with nothing focused, and `o` always, open
  the article. `s` saves and `c` shares the selected card.
- The Useful / Not relevant / Hype buttons live in the "⋯" panel and stay in
  the DOM, because they feed `auto_tune`.

At no width may the page scroll sideways.

## Keeping it current

No routine has a step for this page. It draws the feed, the summaries and the
lesson record the hourly run already writes, and every text is in
`config/ui/<code>.json`.

## Watching it

There is no A/B split; the owner chose the layout. Before it, over 28 days, 9
visitors clicked a story and 10 opened a brief. Compare `row_open`, `click` and
`subscribe_success` (placement `feed_rail`) after three full weeks, and weekly
returning readers (`docs/status/north-star-metric.md`).

## Out of scope

- The crawler/no-JS feed seed keeps its plain list. A scripted reader sees its
  headlines alone, at row height, until the feed arrives.
- Web fonts: the front page uses the site's self-hosted Geist
  (`docs/FRONTEND.md`) and adds no font of its own.
