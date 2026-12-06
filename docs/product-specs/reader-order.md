# Reader order: how the Brief is ordered

The Brief is served in the reader order. The order ranks the window's cards for one reader by the labels Jev gives each story, composes a top twelve with a few seat rules, and serves every other card after them. Nothing is dropped. The Brief has no per-source cap, no role cap, no over-cap fold flag and no reader tuning.

"The Brief" here is `GET /api/feed` with `window=arrival` and the `brief` lens, which is what the home page requests for the last 24 hours. The rule applies whether the cards come from the admission ledger (`data/brief/`) or from the run-pool fallback.

The owner chose this order on 2026-12-05 and asked for the old order to be deleted (`docs/design-docs/decision-log.md`). The rule lives in `lib/reader-order.js`. `api/feed.js` `inReaderOrder` applies it.

## The reader

An engineer who uses AI agent tools every day (coding agents, agent SDKs, MCP servers, model APIs) or builds such tools. The wording is in `config/reader_rank.yaml` `reader`.

## Labels

A labelled card carries `reader` (`job`, `distance`, `measured`, `actionable`, `rubric`) and `reader_score`. The label contract (the questions, who asks them, the store, the score formula, the stale factor, when a card is stamped) is in `live-feed.md`, "Reader labels".

The order reads only `reader.job`, `reader.distance`, `reader_score` and `judge_score`. It never recomputes a score. A card without `reader`, with a `job` outside `changed`, `proven`, `new` and `noise`, or with a non-numeric `reader_score` is unlabelled.

## Before the order

The window's cards pass two steps first, as in every view:

1. Story-cluster collapse: one card per story.
2. Search and first-party title quarantine (`lib/editorial.js` `withoutQuarantined`).

Then the release and lens filter of the `brief` lens applies, and `readerOrder` orders what is left.

## Composition of the twelve

A card is eligible for a seat when it is labelled, its `job` is not `noise`, and its `judge_score` is at least the judge floor. An unjudged card is eligible.

Seats fill in this order until twelve are full:

1. Up to 3 `changed` cards, by score.
2. Up to 4 `new` cards with `distance: core`, by score.
3. `proven` cards by score. A further core `new` card competes with them at a reduced value: the k-th extra one counts at `score * ((1 - 0.3) * 0.7^k + 0.3)`, which is 0.79, 0.64 and 0.54 of its score for the first three. So a fifth new story takes a seat only when it is clearly better than the proven story it would replace.
4. Any eligible card, by score.

An X account (a card of type `opinion`) holds at most one seat. No feed source and no source role is capped: a Hacker News card is another site's article. The twelve are shown by `reader_score`. Equal scores put the newer card first (see Ties).

The numbers come from `config/reader_rank.yaml` `composition`. Each feed build copies that block to `data/processed/editorial.json` as `reader_rank.composition`, and the API reads it there (`readerOrderOptions`). A missing or non-numeric key falls back to `READER_ORDER_DEFAULTS`:

| key | value | meaning |
| --- | --- | --- |
| `size` | 12 | cards in the composed top |
| `changed_seats` | 3 | seats for `changed` cards |
| `new_seats` | 4 | soft limit for core `new` cards |
| `extra_new_decay` | 0.7 | decay for each core `new` card past the limit |
| `extra_new_floor` | 0.3 | floor of that decay |
| `account_seats` | 1 | seats one X account can hold |
| `judge_floor` | 0.6 | judge score a card needs for a seat |

## The lead

Position 1 is never a paper (`type: paper`, slot `research_watch` or `llm_category: research`) and never a video. When the first card is one, the best-placed card of the lead's own group that is neither moves to the front. The groups are seated, ranked and unlabelled, and the rule looks through the whole group, not only the first twelve. When every seated card is a paper or a video, an unlabelled story that shares the twelve with them leads instead. A ranked card never takes the lead from a seated one. A rule or a noise label kept that card out. The other cards keep their order. With no such card the paper keeps the lead. The paper and video tests are `isResearchItem` and `isVideoItem` in `lib/editorial.js`, the same ones the calendar-range top-band rules use.

Known limit: a first-party launch that the research lane carries counts as a paper. On 2026-12-04 "Welcome Qwen 4" (`huggingface_blog`, score 0.832, the day's highest) moved to position 2 behind an X post.

## Ties

"Newest" means first seen by the feed (`first_seen`, else `admitted_at`). Among cards first seen in the same run, the one published last comes first, then the order the cards arrived in. This applies to equal scores and to the unlabelled cards. A run that admits a batch of arXiv papers (twelve or more at 00:09 and 02:07 UTC) would otherwise line them up ahead of that run's other stories.

## After the twelve

Every other labelled card follows by score (`reader_seat: ranked`). Cards without labels come last, newest first (`reader_seat: unlabelled`). One exception keeps the twelve readable while labels are thin: while fewer than twelve cards hold a seat, the newest unlabelled cards take the free places, ahead of the ranked cards. With a seat free, a ranked card is one the judge floor or a noise label kept out, and a story nobody has labelled yet is the better guess.

A ranked card that outscored the last seated card carries `reader_held`, which says what rule kept it out. With a seat still free, only `judge` and `account` can apply:

- `account`: an earlier post from the same X account took the seat.
- `changed_limit`: a `changed` story past the three changed seats. That limit is hard.
- `new_limit`: a core `new` story past the four new seats, not clearly better than the last story in. That limit is soft.
- `paper_limit`: a paper labelled `new` past the three seats such papers can hold (`paper_seats`). The owner set a limit on papers at the top of the Brief on 2026-11-10 after new-method papers crowded it, and it carries over for that case: on the evening of 2026-12-05 the twelve would otherwise have held six arXiv papers. A paper labelled `proven` or `changed` is not counted and competes on score: with every paper counted, a measurement study scoring 0.41 was held on 2026-12-06 while launch posts at 0.23 to 0.27 took seats, and the owner chose to count only new papers. A held paper follows the seated cards by score, so when nothing else is eligible it still shows.
- `judge`: its judge score is under the floor.

With all twelve seats full, any of the four can apply.

A labelled card scoring under `seat_floor` (0.2) takes no seat. While seats are free, unlabelled stories fill them before such a card, so a far-off paper at 0.05 never sits ahead of a story that has simply not been labelled yet. With every card labelled it still follows the seated ones by score.

## Three states

Labels reach a card some time after it is admitted, and Jev can be down for a day. The order is defined for each state.

| state | the Brief | home page | `/reader-order` |
| --- | --- | --- | --- |
| No card labelled | Every card, newest first. The lead rule still applies. | The twelve newest, the rest under the fold. | A notice: "No story in this window is labelled yet, so the Brief is every story, newest first." Each row says "Not labelled yet". |
| Some labelled | The seated cards lead by score. While fewer than twelve cards hold a seat, the newest unlabelled cards take the free places of the twelve, ahead of the labelled cards that hold no seat (with a seat free, those are the ones the judge floor or a noise label kept out). Then the ranked cards by score, then the remaining unlabelled ones, newest first. | The first twelve of that order, the rest under the fold. | With fewer than twelve seats held, a notice says how many places labelled stories hold so far, and the rows of the twelve without labels say "Not labelled yet". |
| All labelled | The composed twelve, then the ranked cards by score. | The first twelve, the rest under the fold. | The twelve with their tags, and "Just missed the twelve". |

The home page shows no tags or reasons on its cards. It folds by position: the first twelve open, the rest under "More from the past 24 hours" (`briefLayout`).

![Home page, all labelled, desktop, light](../assets/reader-order/home-labelled-1440-light.png)
![Home page, all labelled, phone, dark](../assets/reader-order/home-labelled-390-dark.png)
![Home page, some labelled, desktop, light](../assets/reader-order/home-some-1440-light.png)
![Home page, none labelled, desktop, light](../assets/reader-order/home-unlabelled-1440-light.png)

## Failure behaviour

- **Jev down, no key, or labels switched off.** No card is labelled. The Brief is every card, newest first. Nothing is dropped.
- **Admission while labels are missing.** Every non-release story is admitted at utility 0 (`utility_basis: unlabelled`), so under the role caps admission is first come, first served, not best judge score first. An unlabelled story is still held and counted by the role caps and the source guard. A card takes its `reader_score` as utility the first time labels reach it (`live-feed.md`, "Admission ledger").
- **Cards admitted before labels began, or during a Jev outage.** Labels reach a card only through its pool row, and a row that has left the candidate pool is never judged again. Such a card stays unlabelled until it ages out of the 24-hour window. On 2026-12-05, 54 of the day's 68 cards were in this state after the first four labelled runs.
- **Reader config unreadable in the build.** The ledger treats every story as unlabelled.
- **No `reader_rank` in `editorial.json`.** The API uses `READER_ORDER_DEFAULTS`.
- **Push.** A Brief with no labelled card sends no front-page push (see Push).

## Response fields

On a Brief card:

- `reader_seat`: `changed`, `new`, `proven` or `fill` for the composed twelve, `ranked` for a labelled card after them, `unlabelled` for a card without labels.
- `reader_held`: `account`, `changed_limit`, `new_limit`, `paper_limit` or `judge`, as above.
- `reader` and `reader_score` when labelled.

A Brief card has no `beyond_cap`, `cap_reason` or `reader_adjustment`. On the Brief response, `reader_labelled` counts the window's labelled cards (all of them, not only the returned page), and `reader_tuning` is null. `reader_tuning` is null on every ledger-served view.

## What stays capped, and where

`orderWithEditorialCaps` (`caps`, `role_totals`, the `beyond_cap` flag) and `spreadRepeatedSources` (`source_decay`) in `lib/editorial.js` still order:

- the All, News, Platform, Research, Releases and Opinions views of the 24-hour window;
- every calendar date range, on any lens. The Brief lens of a 3, 7 or 30-day range reads the run pool in the edition ranking's order;
- RSS (`api/rss.js`).

The Brief lens of a calendar range (`window=published`) still opens as a front page, so it also keeps the top-band rules (`applyTopBandRules` and `balanceTopBand` in `api/feed.js`, `brief_top_band` in `config/editorial.yaml`): at most 3 research items in the top ten, no paper or video lead, and at most 3 cards per source in the top five. A replay of 79 calendar windows without them led 40 with a paper. The 24-hour Brief does not use them. The reader tuning banner and the Reader-boosted badge appear only on run-pool views, which the edition ranking orders. The "Ranked: ..." line is not shown on a Brief ledger card (a card with `admitted_at`), because its reasons belong to the edition ranking.

These views read the same ledger, so two things about them change with this order even though their own rules do not. Their cards are ranked by the reader score in place of the old utility. And a release's utility is now its tier value alone (`release` in `config/brief.yaml`), so the Releases view runs major releases first and newest first within a tier, where the old formula also mixed in freshness and source terms; on 2026-12-05, 21 of 36 pairs of releases changed order. For up to a day after the switch, a card admitted under the old formula keeps its old utility (about 1.2) and sorts above the new ones in these views.

The ledger serves cards in utility order, then newest admission first. So the other 24-hour views also run newest first while no card is labelled. `spreadRepeatedSources` spreads the raw utility when no card is negative, so an unlabelled card (utility 0) does not change how the scored cards spread, and the zeros stay last in the order given. Known limit: in the All view every release (minor 0.02, unknown 0.03) still sorts above an unlabelled story.

## Push

A front-page event (`pipeline/push_notify.py` `front_page`) needs a card that holds a composed seat (`changed`, `new`, `proven` or `fill`). The front page is the first five such cards of the home Brief. A card without labels holds no seat. Without that rule every arrival would lead a newest-first Brief and push. Spec: `push-notifications.md`.

## The `/reader-order` page

`/reader-order` (`web/reader-order.html`) explains the Brief's order. It is unlinked, `noindex, nofollow`, and left out of the sitemap, `llms.txt` and the navigation. English only. It requests the same feed the home page does.

One column, top to bottom:

1. A status line: the newest run, how many of the window's stories are labelled, and the window.
2. A notice for the none-labelled and partly-seated states (see Three states).
3. The rules, in five lines, and a legend for the three job tags.
4. "The twelve": each card with its number, title, source and tags. The tags are the job ("Changed", "Proven", "New"), then "measured results" when `measured` is at least 0.7, then "agent work" for `core` or "infrastructure" for `adjacent`. Raw probabilities and `actionable` are never shown.
5. "Just missed the twelve": the ranked cards among positions 13 to 17, with the `reader_held` reason when one applies. Shown only when all twelve seats are full.

The page stores nothing and sends no event.

![Page, all labelled, desktop, light](../assets/reader-order/page-labelled-1440-light.png)
![Page, all labelled, phone, dark](../assets/reader-order/page-labelled-390-dark.png)
![Page, none labelled, phone, light](../assets/reader-order/page-unlabelled-390-light.png)

## Tests

- `tests/test_reader_order.mjs`: the composition, the lead rule over the whole group, the three states, seat limits, the changed limit, the judge floor, one seat per X account, the soft new limit, ties within one run, and the trial day with the Jev labels (`tests/fixtures/reader_order_2026-12-05.json`). On that day the top 12 are served positions 8, 11, 19, 15, 1, 36, 29, 42, 47, 12, 14, 44, and none of positions 2, 3, 4, 6, 7, 9 of the old order.
- `tests/test_feed_reader_order.mjs`: the handler with zero, some and all cards labelled, the trial day, the composition from `editorial.json`, quarantine, no reader tuning on the Brief, and the caps on the other views of the same window.
- `tests/test_reader_ledger.py`: utility from the reader score, unlabelled admission, late labels (in the same run and in yesterday's file), cards labelled as a shadow, releases by tier, and the source and role guards by job.
- `tests/test_push_notify.py`: the front page is the first seated stories; an unlabelled Brief has none.
- `tests/test_reader_order_page.py`: the Worker route, `noindex`, absence from the sitemap and navigation, one column, and no trace of the old comparison.
- `tests/test_feed_opinions.mjs`: the Brief serves every opinion with no fold flag; the Opinions view keeps its lane cap.
- `tests/test_ranked_because.mjs`: a Brief ledger card shows no "Ranked: ..." line.

## Why four new seats and one per account (2026-12-05)

The owner asked whether the limit on new stories should go, having disliked a Brief with too many Hacker News cards and not wanting good stories lost to a limit. On the trial day the 24-hour Brief held 16 Hacker News cards from 10 sites: 12 were new (9 of them Show HN) and none reached the twelve, and the 4 proven ones all did, each from a different site. So the pile-up is the new kind, which the seat limit and the lower weight for new stories already hold back, and a cap on the Hacker News feed would only hide the proven articles. With three new seats, the freed twelfth seat went to a lower-scoring proven post over a paper with measured results, so the limit is four, which is also what the approved table held, and it is soft: a further new story can still take a seat from a proven one when it clearly outscores it, which answers the worry about losing a good story to a fixed number. The one case of a single voice taking two seats was an X account, hence one seat per account.
