# Reader order (shadow ranking for the Brief)

## What it is

The engineer's order re-ranks the 24-hour Brief for one reader: an engineer who uses AI agent tools every day (coding agents, agent SDKs, MCP servers, model APIs) or builds them. It is a shadow. The served Brief, the default feed response and the default home page do not change. The owner compares the two orders on the day and answers one question.

The labels, the score and the composition rule were decided on 2026-12-05 (`docs/design-docs/decision-log.md`). A separate change writes the labels onto the Brief ledger cards.

## Data on a card

A labelled card carries:

- `reader`: `{job, distance, measured, actionable, rubric}`, answered by Jev. `job` is `changed`, `proven`, `new` or `noise`. `distance` is `core`, `adjacent` or `far`. `measured` and `actionable` are probabilities from 0 to 1.
- `reader_score`: a number. The feed API reads it as given and never recomputes it.

A card without both, or with a `job` outside the four values, is unlabelled. The order reads only `job`, `distance`, `reader_score` and `judge_score`. Until the labelling change is live, every card is unlabelled.

## The order

`lib/reader-order.js` `readerOrder(cards, options)` takes the window's cards in served order and returns every card once, as `{card, servedRank, seat, held}`.

1. Eligible cards are labelled, have a `job` other than `noise`, and have `judge_score` of at least the judge floor. An unjudged card is eligible.
2. Seats fill in this order: up to 3 `changed` by score, up to 4 `new` with `distance: core` by score, then `proven` by score together with any further core `new` story at a reduced score, then any eligible card by score, until 12 seats are full. The four new seats are a soft limit: the first extra new story counts at 0.79 of its score, the second at 0.64, the third at 0.54 (`0.7 * 0.7^k + 0.3`, the shape the served order uses for repeated sources), so one gets in only when it is clearly better than the proven story it would replace. An X account (a card of type `opinion`) holds at most one seat. No feed source is capped: a Hacker News card is another site's article.
3. The 12 are ordered by `reader_score`; ties keep served order.
4. Every other labelled card follows by score (`seat: ranked`), then every unlabelled card in served order (`seat: unlabelled`). Nothing is dropped.
5. A card that outscored the last seated card and has no seat carries `held`: `account` (an earlier post from the same X account took it), `new_limit` (past the four new places, and not clearly better than the last story in) or `judge` (under the judge floor). The page lists the next five after the twelve as "Just missed the twelve" and shows that reason, so the cost of each rule is visible every day.

`options` takes `size` (12), `changedSeats` (3), `newSeats` (4), `accountSeats` (1), `extraNewDecay` (0.7), `extraNewFloor` (0.3) and `judgeFloor` (0.6). The defaults are the decided values; a shared config artifact will supply them later.

### Which served-order rules apply

- Duplicate-story collapse applies. The reader order starts from the finished served list, after collapse.
- The per-source caps, the over-cap fold and the top-band rules (research cap, no paper or video lead, at most three cards from one source in the top five) do not apply to the 12 composed seats, whatever their job. On the trial day the cap hid four of the twelve stories the owner approved. The limit of four `new` seats bounds a flood of papers or repositories instead.
- After the 12, a card keeps its served fold flag. The home page folds at the twelfth story or at the first over-cap card, whichever comes first, as it does for the served order.

## Feed API

`GET /api/feed` with the home page's 24-hour Brief parameters (`window=arrival`, `label=brief`) plus `order=reader` returns the same cards in the reader order. Each card adds `served_rank` (1-based), `served_beyond_cap` and `reader_seat`. A composed card has `beyond_cap: false`. The body adds `order: "reader"` and `reader_labelled` (labelled cards in the whole window). The parameter applies on the Brief lens only and is ignored elsewhere.

Without `order=reader` the response is byte-identical to the response before this change (checked on the committed ledgers for the Brief, the Korean Brief, the News lens and a calendar range).

## Comparison page

`/reader-order` (`web/reader-order.html`) is unlinked, `noindex, nofollow`, and left out of the sitemap, `llms.txt` and the navigation. English only.

- Above the columns: the time of the newest run, how many of the window's cards are labelled, and the window. With no labelled card, a notice says there is nothing to compare and the engineer's column waits. With fewer than 12 composed seats, a notice says the comparison is partial.
- Two columns, stacked on a phone: "As served" (the first 12 cap-compliant stories, as on the home page) and "Engineer's order" (the first 12 of the reader order). Each row has the number, the title as a link and the source. An engineer row adds the reason built from the labels: a tag for the job ("Changed", "Proven", "New"), then "measured results" when `measured` is at least 0.7, then "agent work" for `core` or "infrastructure" for `adjacent`. A legend above the columns says what the three tags mean, once. Raw probabilities and `actionable` are never shown. The row also says where the story was served ("served 42, under the fold"). Stories in both lists are marked "In both".
- Below: "Which would you rather have read today?" with "As served", "Engineer's order" and "No real difference". A tap sends one `brief_order_preference` event and shows the choice; another tap changes it and sends another event. Today's choice is stored in `ai_feed_brief_order_choice_v1` (local date, choice, run id), so a reload shows it. The key is not transferred between browsers.
- The footer links to `/?order=reader`.

## Home page preview

`/?order=reader` renders the normal home page with the feed request carrying `order=reader`. The page keeps the parameter when it rewrites its URL. Every event the home page sends from that view carries `brief_order: "reader"`, including `click`, `brief_open`, `impression_batch` and `feed_view`. The default home page sends no such property.
- The status line above the list ends with "engineer's order preview" (`meta.readerOrder`, in every language), so the view cannot be mistaken for the served Brief.

## Screenshots

Labelled state, built from a temporary local ledger with the trial labels (never committed):

![Desktop, light](../assets/reader-order/labelled-1440-light.png)
![Desktop, dark](../assets/reader-order/labelled-1440-dark.png)
![Phone, light](../assets/reader-order/labelled-390-light.png)

No labelled card yet (the committed ledger):

![Phone, dark, empty](../assets/reader-order/empty-390-dark.png)

The home page in the engineer's order:

![Home page preview](../assets/reader-order/home-reader-1440.png)

## Tests

- `tests/test_reader_order.mjs`: the composition, including the trial day with the Jev labels (`tests/fixtures/reader_order_2026-12-05.json`): the top 12 are served positions 8, 11, 19, 15, 1, 36, 29, 42, 47, 12, 54, 44 in that order.
- `tests/test_feed_reader_order.mjs`: the handler with zero, some and all cards labelled, the default response, and the parameter outside the Brief lens.
- `tests/test_home_reader_order.mjs`: the home page request and event tagging.
- `tests/test_reader_order_page.py`: the Worker route, `noindex`, absence from the sitemap and navigation, and the event.

## Why four new seats and one per account (2026-12-05)

The owner asked whether the limit on new stories should go, having disliked a Brief with too many Hacker News cards and not wanting good stories lost to a limit. On the trial day the 24-hour Brief held 16 Hacker News cards from 10 sites: 12 were new (9 of them Show HN) and none reached the twelve, and the 4 proven ones all did, each from a different site. So the pile-up is the new kind, which the seat limit and the lower weight for new stories already hold back, and a cap on the Hacker News feed would only hide the proven articles. With three new seats, the freed twelfth seat went to a lower-scoring proven post over a paper with measured results, so the limit is four, which is also what the approved table held, and it is soft: a further new story can still take a seat from a proven one when it clearly outscores it, which answers the worry about losing a good story to a fixed number. The one case of a single voice taking two seats was an X account, hence one seat per account.
