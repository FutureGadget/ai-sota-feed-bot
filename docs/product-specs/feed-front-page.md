# Live feed front page

Status: shipped as the only feed layout (2026-10-10); simplified the same day.
Decision records: `docs/design-docs/decision-log.md` (2026-10-10, "Broadsheet
theme for every page; the feed front page replaces the ledger opening" and
"Quieter feed front page: a headline and one source line per story").
Site-wide palette and type: `docs/FRONTEND.md`, "Site theme".

## What it is

The Brief's first five stories are set like a newspaper front page. Ranking
and item selection are unchanged; the API supplies a stable admission order,
and a top-band pass keeps one source from taking more than three of the five
slots. Only the presentation differs from the rest of the list. Each story
reads as a headline plus one source line; only the lead carries a standfirst
(an opinion always shows its summary, see [Opinions](#opinions)). The standfirst is `summary_1line`; when that
echoes the title or is empty, the lead uses the first sentence of the Jev
`content_excerpt` (HN link posts often need this).

| Element | Treatment |
|---|---|
| Page width | One 980px column at every width. The masthead, the lens row and the story list share its left and right edges, as on `/daily`. Nothing sits beside the list |
| Masthead | Left-aligned Geist "The daily paper for AI engineers." with the status line (story count, last update) set small below it. The status line wraps only at its " · " separators, so each part ("2시간 전 업데이트") stays whole unless it alone is wider than the line. No kicker or promise line. A 1px rule above the lens controls; the active lens is a filled pill |
| Lens row | Two tabs, Brief (with its count) and All, then one native select labelled More with Platform, Research, Releases, News, Opinions and Saved, each with its count. Choosing an option opens that view: Brief and All un-press and the select shows the view as a filled pill, without its count (the status line gives it). Brief or All resets the select to More. The range picker and search sit at the right. Both selects are as wide as the option they show, from the first paint (CSS `field-sizing: content`, with a measured width where a browser lacks it), never as wide as their longest option. At 390px the row fits on one line in every language; on a narrower screen the range picker and search wrap together under the views. One table, `FEED_VIEWS` in `ui/templates/index.html`, defines the views; the tabs, the options, the active state, the view names and the onboarding topics derive from it |
| Filter chips | Hidden on the default Brief; shown only for a non-default lens or pinned topics |
| Between the lens row and the front page | Nothing for a first-time reader. A reader who watches at least one entity sees the watchlist module ([watchlist](watchlist.md)); a returning reader with new stories sees Catch me up at the top of the list |
| Section heading | "Front page" on the left in small semibold type; date · Morning/Afternoon/Evening/Late edition on the right in Geist Mono; 1px rule |
| Rank 1 | **Lead**: kicker (`01 Agent engineering`: red mono rank, sentence-case category from the judge), large tight Geist headline, muted standfirst with no drop cap, left 58% column |
| Ranks 2-5 | **Headlines**: numbered, beside the lead, headline and source line only (three headlines when the Brief has exactly four stories) |
| Rank 6+ | The same headline cards under "The rest of the brief" (with the curated remainder count) |
| Pool fold | After the last cap-compliant story: "More from the past 24 hours" plus a Show/Hide control for the over-cap pool |
| Reader-tuning note | A footnote under the finish line, not a banner above the list |

### Story cards

Every card in the list, front page or not, is:

- the headline (Geist semibold), with a small Geist Mono rank to its left, then
- one source line: source (muted), time, type and New badges, the
  storyline badge, then ☆ save and a "⋯" button.

An opinion card adds its summary between the two (see [Opinions](#opinions)).
A video card adds the video's still (see [Videos](#videos)).

"⋯" opens a small panel holding everything a reader wants once: Share, Hide,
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

### Briefs on the front page

A feed item may carry `brief`, a 3-5 sentence summary of the article in the
card's language. Only the five front-page cards show it, and only when the
item has one. Every other card, and every view without a front page, shows no
brief and no control for one.

On those cards the headline opens the brief in place:

- A small muted chevron follows the headline's last word. It points down when
  the brief is closed and up when it is open. The chevron and the last word
  never wrap apart; a title with no spaces keeps its last two characters with
  the chevron.
- A plain click, Enter, or Space on the headline toggles the brief. Several
  briefs can be open at once.
- The open panel sits under the headline (under the lead's standfirst, which
  stays): the brief, then one link, "Read the original ↗" (`card.briefOriginal`),
  which opens the article in a new tab. The label names no source: for an
  aggregator item the card's source is the aggregator, while the link opens
  the article itself. A thin rule on its left sets it apart from the
  standfirst.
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
  (`.opinion-summary`; the lead keeps its standfirst style). A post's title is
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

- In the list the still sits at the right of the headline and the source line,
  7rem wide at 16:9, about the height of a one-line headline and its source
  line. It loads `mqdefault.jpg` (320x180), which every video has, lazily.
- Where the column is narrow (a phone, or the four headlines beside the lead
  on a wide screen) the still is 6rem and sits beside the headline only. The
  source line runs full width under both, so save and "⋯" keep their place.
- As the front-page lead the still runs full column width between the kicker
  and the headline. It loads `hq720.jpg` and falls back once to
  `hqdefault.jpg` when the video has no HD still.
- A centred play mark sits on every still. The still is a second link to the
  video for the pointer only (`tabindex="-1"`, `aria-hidden`); the headline
  stays the one link a keyboard or screen reader reaches. A click on the still
  is tracked as the same `click` as the headline.
- YouTube answers a missing still with a 404 whose body is a 120x90 grey
  placeholder, which browsers display instead of failing. The feed treats a
  still that loads at 120px wide or less as missing: the lead falls back, and
  any other card drops the still and renders as a plain card.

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
shows the ordinary ledger:

- the Brief lens is active,
- no search query,
- at least 4 visible stories.

The five stories come from the stable pool for the selected window. A refresh
does not reshuffle them unless a newly admitted story's score enters the top
band; the body below stays in place.

Five stories is the full layout: a lead plus four headlines. With exactly four,
the front page renders as a lead plus three headlines and the "rest of the
brief" heading is omitted. Fewer than four falls back to the ordinary ledger,
which is clearer than a front page with too little to fill it.

Saved, Platform/Research/Releases/News/Opinions/All, and search views never use
the front page; they use the same headline cards. Feed companions that would land inside
it (first-visit prompt, subscribe nudge, Editor's Desk notes) move three stories past the "rest of the brief" heading, so nothing
interrupts the front page or the heading. The finish line is unchanged.

## Interaction contract

Front-page stories are ordinary feed cards (`#list > article[data-item-key]`)
with an extra `fp-lead`/`fp-second` class. CSS floats reflow them
(`#list:has(> article.fp-lead)`); there is no wrapper element. Save, share, hide
with undo, swipe-to-hide, `j`/`k` selection, focus restoration, impressions and
click tracking therefore behave exactly as in the ledger.

The Useful / Not relevant / Hype buttons live in the "⋯" panel on every card.
They stay in the DOM (inside the closed `<details>`), because they feed
`auto_tune`.

Briefs:

- The headline carries `data-brief-toggle`, `aria-expanded`, and
  `aria-controls` pointing at the panel (`fp-brief-<rank>`, `hidden` while
  closed). Screen readers hear it as a link that is expanded or collapsed.
- Open state is a set of item keys (`openBriefKeys`), and the cards render
  from it. A feed refresh, a lens round trip, or a save/hide re-render keeps
  every open brief open, with no jump.
- Opening a brief sends `brief_open` with the same fields as `click`. Closing
  sends nothing. "Read the original" and modified headline clicks send
  `click`. `pipeline/auto_tune.py` counts only `click`, so a brief read never
  counts as a visit to the source.
- Opening a brief does not select the card. Clicking anywhere else on a card
  still selects it for the keyboard shortcuts. Enter on a focused control
  belongs to that control; Enter on a selected card with nothing focused, and
  `o` always, open the article.

Below 860px the front page is a single column in rank order. At no width may it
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
