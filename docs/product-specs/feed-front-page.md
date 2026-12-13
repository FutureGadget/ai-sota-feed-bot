# Live feed front page

Status: shipped as the only feed layout (2026-10-10); simplified the same day;
"Today in 30 seconds" on a 1240px page since 2026-12-05.
Decision records: `docs/design-docs/decision-log.md` (2026-10-10, "Broadsheet
theme for every page; the feed front page replaces the ledger opening";
"Quieter feed front page: a headline and one source line per story"; and
2026-12-05, "Today in 30 seconds: a twelve-story brief on a 1240px home page").
Site-wide palette and type: `docs/FRONTEND.md`, "Site theme".

## What it is

The default Brief opens as a front page: "Today in 30 seconds", five numbered
stories a reader can take in at a glance, with a rail beside them, then "The
rest of the brief" to its last story, story 12 at most. The brief ends there;
everything after it waits under the collapsed fold. The page does not choose
or reorder stories: the order is the Brief order from `/api/feed`, the reader
order ([reader-order.md](reader-order.md)). The brief is the stories that hold
a place in it: on the 24-hour Brief, the cards before the first one with
`reader_seat: ranked` (the seated cards and the unlabelled ones on free
places), twelve at most. On a thin day it is shorter than twelve. The five
are its first five stories. The page shows no reader tags or reasons on a
card. On a 3, 7 or 30-day range the Brief lens is the edition ranking's order
under the editorial caps, with the top-band rules on its top (no paper or video
lead, at most 3 research items in the top ten, at most 3 cards per source in
the top five; [feed-date-ranges.md](feed-date-ranges.md)).

Each story of the brief shows its headline (the card title, as everywhere
else), its why line, and a source line. The why line is the card's
`summary_1line`, cleaned like any card summary; a card without one shows no
why line. The lead alone falls back to the first sentence of the Jev
`content_excerpt` when its `summary_1line` is empty or echoes the title (HN
link posts often need this), never under a translated headline and never for
an opinion.

| Element | Treatment |
|---|---|
| Page width | One 1240px column. The masthead, the lens row and the story list share its left and right edges |
| Masthead | Left-aligned Geist "What changed in your agent stack.", then a one-line deck in a lighter display weight ("And what to do about it: one technique to try and one concept to understand, every day."; two lines on a phone), then the status line (story count, then the live cue: a dot, "Updated {age}", "checked hourly" or the new-stories chip; see [live-feed.md](live-feed.md#live-cue-and-new-stories)) set small below it. The status line wraps only at its " · " separators, so each part ("2시간 전 업데이트") stays whole unless it alone is wider than the line. A 1px rule above the lens controls; the active lens is a filled pill |
| Lens row | Two tabs, Brief (with its count) and All, then one native select labelled More with Platform, Research, Releases, News, Opinions and Saved, each with its count. Choosing an option opens that view: Brief and All un-press and the select shows the view as a filled pill, without its count (the status line gives it). Brief or All resets the select to More. The range picker and search sit at the right. Both selects are as wide as the option they show, from the first paint (CSS `field-sizing: content`, with a measured width where a browser lacks it), never as wide as their longest option. At 390px the row fits on one line in every language; on a narrower screen the range picker and search wrap together under the views. One table, `FEED_VIEWS` in `ui/templates/index.html`, defines the views; the tabs, the options, the active state, the view names and the onboarding topics derive from it |
| Filter chips | Hidden on the default Brief; shown only for a non-default lens or pinned topics |
| Between the lens row and the front page | Nothing for a first-time reader. A reader who watches at least one entity sees the watchlist module ([watchlist](watchlist.md)); a returning reader with new stories sees Catch me up at the top of the list |
| Section heading | "Today in 30 seconds" on the left in small semibold type; date · Morning/Afternoon/Evening/Late edition on the right in Geist Mono; 1px rule |
| Ranks 1-5 | The left column, `minmax(0,1.6fr)` of the page, with a 1px rule between it and the rail. Each story: a mono rank (red for 01), the headline, the why line (16px, at most about 36rem wide, in `color-mix(in srgb, var(--fg) 80%, var(--bg))`), then a mono source line with ☆ save and "⋯". **Story 01** adds a red sentence-case kicker (the judge category) and a 2.375rem display headline, with a 17px why line. Stories 02-05 use 1.25rem headlines |
| Rail | The right column, `minmax(0,1fr)`. First today's lesson ([home-sections.md](home-sections.md#todays-lesson-in-the-rail)): "Try this today", one Playbook technique with its problem, apply and result, and "Concept of the day", one Foundations concept with its question and summary, each in full. Then the "Also new" index of the home sections: one line per section with something new for this reader, each a jump to that section; a reader with nothing new sees no index and no empty heading. Then "Read the latest daily recap →", then an email card ("Tomorrow's five, by email") whose button is the in-page signup CTA (`data-subscribe-inline`, placement `feed_rail`). A rule with space on each side separates the two lesson blocks and whatever follows the lesson; the recap has a rule above it only under the index. A reader this browser already subscribed sees no email card. The rail scrolls with the page: it is as tall as its own content, and the column rule between it and the five runs the height of the taller of the two |
| Ranks 6 to the end of the brief | "The rest of the brief" (with its count), as rows: rank, headline (1.125rem) and why line in the text column; on desktop the source name, then age and badges, in the right column aligned with the rail. No brief control |
| After the brief | Under the collapsed "More from the past 24 hours" fold, as plain rows (no why line) |
| Pool fold | After the brief's last story: "More from the past 24 hours" and the count beside a Show/Hide control. The 24-hour Brief folds at its first `ranked` card, a labelled story that holds no seat. On a calendar date range the Brief lens still arrives capped, and the fold starts at the first over-cap (`beyond_cap`) card. Either way it starts after story 12 at the latest |
| Finish line | "You're caught up on the brief", "{n} stories, read top to bottom. The next brief arrives by email each morning." and the email CTA. `{n}` is the brief's length |
| After the finish line | On the 24-hour Brief with no search or range, the "Beyond today" zone of the home sections ([home-sections.md](home-sections.md)), a sibling of `#list` that a feed re-render never rebuilds |
| Reader-tuning note | A footnote under the finish line, not a banner above the list |

Below 761px everything is one column: the five, then the rail (the lesson,
the index, the recap, the email card), then the rest of the brief, with the
source line under each story's text. The lesson starts under story 05's
bottom rule with space above it and no rule of its own.

Screenshots: `docs/assets/feed-thirty-seconds-2026-12-05/`
(`en-desktop-light.jpg`, `ko-desktop-dark.jpg`, `en-phone-dark.jpg`,
`ko-phone-light.jpg`; the live cue's chip in `live-chip.jpg` and
`live-chip-phone.jpg`; the language suggestion in
`language-suggestion-desktop.jpg` and `language-suggestion-phone.jpg`).

### Story cards

Every card in the list, front page or not, is:

- a small Geist Mono rank to the left,
- the headline (Geist semibold), then the why line on the twelve stories of
  the brief, then
- one source line: source, time, type and New badges, the storyline badge,
  then ☆ save, Share and a "⋯" button. On desktop a row puts the source line in the
  right column: the source name on its own line, then the time and badges.

Every other view (All, Platform, Research, Releases, News, Opinions, Saved,
other ranges, search) uses the same rows at the same widths, so a long title
never runs the full page width. Those views show no why lines.

An opinion card adds its summary between the two (see [Opinions](#opinions)).
A video card adds the video's still (see [Videos](#videos)).

"⋯" opens a small panel holding everything a reader wants once: Hide,
the ranked-because line, the fresh/trend/boost signals, "Also covered by", and
the Useful / Not relevant / Hype row. One panel is open at a time; an outside
click or Escape closes it (Escape returns focus to "⋯"). A vote from an email
link opens the panel of the voted card. No other card shows an image. Every
language edition uses the same cards and the same panel.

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

### Briefs on the front page

A feed item may carry `brief`, a 3-5 sentence summary of the article in the
card's language. Only the five stories of "Today in 30 seconds" show it, and only when the
item has one. Every other card, and every view without a front page, shows no
brief and no control for one.

On those cards the headline opens the brief in place:

- A small muted chevron follows the headline's last word. It points down when
  the brief is closed and up when it is open. The chevron and the last word
  never wrap apart; a title with no spaces keeps its last two characters with
  the chevron.
- A plain click, Enter, or Space on the headline toggles the brief. Several
  briefs can be open at once.
- The open panel sits under the headline (under the why line, which
  stays): the brief, then one link, "Read the original ↗" (`card.briefOriginal`),
  which opens the article in a new tab. The label names no source: for an
  aggregator item the card's source is the aggregator, while the link opens
  the article itself. A thin rule on its left sets it apart from the why
  line.
- The headline stays a real link to the article. Cmd/ctrl/shift/alt-click,
  middle click, long-press, and the `o` shortcut open the article as before.

Screenshots: `docs/assets/feed-top-briefs-2026-12-03/`
(`en-desktop-closed.jpg`, `en-desktop-light.jpg`, `en-mobile-dark.jpg`,
`ko-mobile-light.jpg`, `zh-tw-mobile-light.jpg`).

### Opinions

A post from a practitioner the feed watches on X is an opinion: the API sets
`type: 'opinion'`, with the author in `publisher_name` ("Thorsten Ball
(@thorstenball)") and a third-person `summary_1line` that says what the person
said and in what context. Opinions stay ranked in the Brief and have their own
view, Opinions (`label=opinion`), under More after News. News no longer
includes them.

An opinion card differs from a story card in four ways, in every view that
shows one (Brief, front page, Opinions, All, search, Saved):

- The source line names the author ("Thorsten Ball"), not the feed slug. The
  handle is the name's tooltip. Without `publisher_name`, the handle from the
  post URL stands in.
- The type badge reads "Opinion" (`badge.opinion`). As the front-page lead,
  the kicker reads "Opinion" instead, and the badge is left out.
- The summary is always visible under the headline, muted, at list size
  (`.opinion-summary`; in the brief it is the why line). A post's title is
  its first words ("thanks", "Hell yes!"), so the summary carries the context.
  It is cleaned like any card summary: a summary that only echoes the title
  is dropped, and the card is then the headline and the source line. The lead
  never falls back to the page excerpt.
- The headline is a plain link to the post on X and sends `click`. An opinion
  never opens a brief, on the front page or anywhere else.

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

- In a row the still sits at the right of the text column, 7rem wide at 16:9,
  beside the headline. The source column keeps its place. It loads
  `mqdefault.jpg` (320x180), which every video has, lazily.
- Where the column is narrow (a phone, or stories 02 to 05 on a wide screen)
  the still is 6rem and sits beside the headline only. On a phone the why
  line, the brief and the source line run full width under both, so save and
  "⋯" keep their place.
- As the front-page lead the still is 9rem (6rem on a phone) and sits beside
  the headline, under the kicker, so the lead statement stays at the top of
  the page. It loads the same `mqdefault.jpg`, not lazily.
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

Screenshots: `docs/assets/feed-front-page-2026-10-09/` (the experiment
comparison), `docs/assets/broadsheet-theme-2026-10-10/` (every page type) and
`docs/assets/feed-simplified-2026-10-10/` (the broadsheet layout), and
`docs/assets/ui-framework-migration/front-precision-*.jpg` (the current
Precision styling, 2026-11-07).

## When it renders

The front page renders only when **all** of these hold. Otherwise the feed
shows the ordinary rows:

- the Brief lens is active,
- no search query,
- at least 4 stories before the first over-cap card. The 24-hour Brief has no
  over-cap card, so it needs 4 stories.

The stories come from the stable pool for the selected window. A refresh
moves them only when a newly admitted or newly labelled story's
`reader_score` places it among them; the body below stays in place.

Five stories is the full layout. With exactly four, the five become four, the
rail sits beside them, and the "rest of the brief" heading is omitted. Fewer
than four falls back to the ordinary rows, which are clearer than a front page
with too little to fill it. `briefPlaces()` and `briefLayout()` in
`ui/templates/index.html` own the split (`FRONT_PAGE_STORIES = 5`,
`FRONT_PAGE_MIN_STORIES = 4`, `BRIEF_STORIES = 12`);
`tests/test_feed_front_page_layout.mjs` runs them. The new-stories chip counts
unseen stories within the same brief.

The fold at the first `ranked` card dates from 2026-12-06. Until then the
24-hour Brief folded by position alone, so on a thin day ranked stories under
the seat floor filled the twelve. With the vouch factor and the 0.25 seat
floor, replayed days held 4 to 12 seated stories (`reader-order.md`).

Saved, Platform/Research/Releases/News/Opinions/All, and search views never use
the front page; they use the same rows. Feed companions (the first-visit
prompt, the subscribe nudge, the followed-storyline notice) follow the brief's
last story, so nothing interrupts the brief. The page then runs: the last
Brief story, those companions, the collapsed "More from the past 24 hours"
row, the pool when open, the finish line, then the home sections.

## Interaction contract

Front-page stories are ordinary feed cards (`#list > article[data-item-key]`)
with an extra `fp-lead`/`fp-second`/`fp-row` class; stories under the fold
carry `folded-card`. On desktop the five float down the text column and the
rail (`aside.fp-rail`) is the block after them, so the reading and tab order is
the five, then the rail, then the rest. There is no wrapper element. Save,
share, hide with undo, swipe-to-hide, `j`/`k` selection, focus restoration,
impressions and click tracking therefore behave exactly as in the ledger.

The Useful / Not relevant / Hype buttons live in the "⋯" panel on every card.
They stay in the DOM (inside the closed `<details>`), because they feed
`auto_tune`.

Briefs:

- The headline carries `data-brief-toggle`, `aria-expanded`, and
  `aria-controls` pointing at the panel (`fp-brief-<rank>`, `hidden` while
  closed). Screen readers hear it as a link that is expanded or collapsed.
- The headline ends with a small "Summary" pill (`card.briefCue`) that holds
  the chevron, so a reader can see that the headline opens a brief. The pill
  shares the last word's unbreakable run and is `aria-hidden`.
- Open state is a set of item keys (`openBriefKeys`), and the cards render
  from it. A feed refresh, a lens round trip, or a save/hide re-render keeps
  every open brief open, with no jump.
- Opening a brief sends `brief_open` with the same fields as `click`. Closing
  it sends `brief_close` with the same fields plus `open_ms` and
  `closed_by: 'reader'`. Hiding or leaving the page with a brief open sends
  `brief_close` with `closed_by: 'leave'`, and coming back restarts its clock. "Read the original" and modified headline clicks send
  `click`. `pipeline/auto_tune.py` counts only `click`, so a brief read never
  counts as a visit to the source.
- Opening a brief does not select the card. Clicking anywhere else on a card
  still selects it for the keyboard shortcuts. Enter on a focused control
  belongs to that control; Enter on a selected card with nothing focused, and
  `o` always, open the article. `s` saves and `c` shares the selected card.

Below 761px the front page is a single column in rank order. At no width may it
add horizontal scrolling.

## Watching it

There is no A/B split; the owner chose the layout outright. Watch weekly
returning readers (`docs/status/north-star-metric.md`) across the change, and
`item_feedback` per reader, since feedback now sits one tap away behind "⋯".
If votes per reader drop sharply, bring the row back onto the lead card first.

## Out of scope

- The crawler/no-JS feed seed keeps its plain list.
- Web fonts: the front page uses the site's self-hosted Geist
  (`docs/FRONTEND.md`) and adds no font of its own.
