# Live feed UX contract

The Live feed answers one question: **what is worth reading now?** It is a
ranked, finite brief for platform and agent engineers—not an infinite stream.

## Reading hierarchy

1. **Promise and coverage** — the current range, story count, and freshness.
2. **Lens controls** - Brief is the default. All is the second tab. Platform,
   Research, Releases, News, Opinions and Saved sit behind one More select.
3. **Ranked ledger** — each visible story has a rank, source/date evidence,
   headline, concise summary, optional genuine editorial context, and feedback
   controls.
4. **Finish line** - the curated Brief ends with a caught-up marker; over-cap
   stories remain available under the "More from ..." fold.

The first five Brief stories are set as a newspaper front page (lead, two
secondaries, a pair) before the ledger continues. Ranking and item selection
are unchanged; the API supplies the stable admission order, and the top five
are source-balanced. Contract: `feed-front-page.md`.

Ranking diagnostics such as `Matches feed focus:` are internal explanations,
not reader-facing editorial “why it matters” copy. Genuine significance text
may appear as supporting context. `config/mechanical_why.json` defines which
texts are diagnostics; the ranking, the static pages, the feed API, and the
feed's script all read it (`pipeline/mechanical_why.py`,
`lib/mechanical-why.js`).

### Lens semantics

Brief contains every eligible ranked item except release notes. Releases
are identified by the ranking pipeline's deterministic item type; a stale or
heuristic `llm_category` must not keep an inferred release in Brief. Strong
release markers are structural and opening-scoped (for example, a cleaned
summary beginning with `Release:` or `Release notes:`). An incidental mention
of a release later in an analysis article does not change its type. The feed
API applies the same opening-marker check to durable historical items so older
`news`/`platform` records move from Brief to Releases without rewriting history.

The Brief excludes every release item. `pipeline/release_policy.py` still
classifies releases as `major` or `minor` to order the Releases lane (a
substantive changelog ranks above a bare version bump); the tier never makes
an item Brief-eligible. Items from older snapshots without a tier behave the
same way.

### Opinions

A post from a watched practitioner X account (an `x_watch` source in
`config/sources/browsed.yaml`) is an opinion. The collector sets its item
`type` to `opinion` (`pipeline/sources_config.py` `OPINION_TYPE`), and no
other item has that type. Ranking keeps the type, so a post that mentions a
release or a version is never typed `release`.

- **Lens.** In every `/api/feed` response an opinion has the `opinion` label
  and no other (`api/feed.js` `labelsFromItem`, `lib/editorial.js`
  `isOpinionItem`). `label=opinion` returns only opinions. News and Platform
  do not include them. The Brief lens includes them, and `label_counts`
  carries an `opinion` count.
- **Judge question.** The quality judge asks an opinion its own question
  (`rubrics.opinion` in `config/judge.yaml`): would an engineer who builds
  and operates AI systems learn something from this post, or change a
  decision after reading it? The judge reads the whole post, including the
  quote, link card and thread, and judges what the author adds: a reaction
  to a substantive quote is not a take. A `filler` gate turns chatter,
  thanks, jokes, hiring calls, event logistics and promotion with no claim
  into a `drop`. The opinion rubric asks no category question, so an opinion
  never has `judge_category`. Labeled set and how to measure it:
  `docs/how-to/jev-quality-benchmark.md` ("Opinion (X post) benchmark").
- **Admission.** The ledger admits an opinion unless the judge dropped it
  (`opinion` in `config/brief.yaml`): verdict `drop`, or a score under the
  drop line (0.10). Review-band posts are admitted, so
  the Opinions view holds every post the judge kept or held for review. There
  is no evidence floor, because a post is its own whole text, and an unjudged
  post fails open. Opinions have their own daily quota (40) and never count
  against the role or global quotas, so admitting one cannot cost a story its
  card.
- **Brief top.** The display caps treat opinions as their own role, not as
  practitioner blogs: one per account and two in all above the fold
  (`caps.opinion` and `role_totals.opinion` in `config/editorial.yaml`). The
  rest stay in the Brief under the "More from ..." fold and in the Opinions
  view.
- **Card text.** `publisher_name` is the author as "Name (@handle)", with
  the symbols and emoji people pin to an X name dropped ("Armin Ronacher ⇌"
  reads "Armin Ronacher"). The one-line summary says what the author argued (see Card summaries). An
  opinion never has a `brief`.
- **Author credential.** The byline follows the author's name with a short
  line saying why this person is worth reading ("Creator of Flask;
  co-founder of Earendil"), in the page's language. It is the source's `bio`
  in `config/sources/browsed.yaml`, written by the owner, never copied from
  the X profile, and it names durable credentials (what the person built or
  wrote) rather than only a current employer. `render_home.py` embeds the
  page language's bios as `SOURCE_BIOS`, and `cardHtml` shows the one for
  `it.source` on opinion cards only; a source without a bio shows none. On a
  narrow card the bio takes its own line under the name and the time moves
  beside the badges.

A card admitted as `news` before the collector set the type becomes an
opinion on the next build that sees its pool row. Run snapshots written
before the change keep `type: news`, so a calendar range that reaches back
before it shows those posts under News.

### Skill launches

A new agent-skill repository that Skill Radar flags as a launch (young, with
`SKILL.md` files, gaining stars fast; `launches` in `config/skills.yaml`) is a
feed item from the `skill_radar_launches` source, bylined "Skill Radar
launches". The collector reads `data/skills/launches.json` and never calls
GitHub for it.

- **Item.** One per launch, for 7 days after the radar flagged it. The URL is
  the GitHub repository, the title is the repository name and the first
  sentence of its description, and the summary carries the description, star
  facts, skill names, capability and license. The item is dated when the radar
  flagged it, not when the repository was created.
- **Type and lane.** Always `news`, never `release`, so the Brief keeps it: the
  `skill_launches` ranking lane types every item `news` whatever its title
  says. The lane holds 2, judge-gated, with a `pool_reserve` that covers the
  whole 7-day lookback.
- **Judge and admission.** The judge reads the repository page; its README
  clears the 300-character evidence floor. The source has its own `launch`
  role (`config/editorial.yaml`): two above the fold (`caps.launch`,
  `role_totals.launch`), six admissions a day (`quotas.roles.launch` in
  `config/brief.yaml`), and the daily recap's news deck takes it. It is not
  `community` because Hacker News alone fills the community quota.

## Card summaries

The line under a card's headline is `summary_1line`. Collectors often hand the
pipeline a teaser that is not a summary: the title again, or the article's raw
opening lines ("Hi HN, Sanchit here from..."). The build replaces it with one
plain English sentence written by Claude Haiku (`pipeline/summaries.py`,
surface `summary` in `config/translation.json`).

- **Scope.** Every card in the edition (`latest.json`, the run snapshot) and
  every admitted card in today's and yesterday's Brief ledgers, which is what
  the 24-hour feed serves; today's cards go first under the call cap, and a card
  from yesterday whose call failed is retried. The edition pass runs before
  `latest.json` is written. The ledger pass
  runs after admission, because the ledger fills a card's text once and never
  overwrites it.
- **Input.** The title and the best evidence the build already holds, in this
  order: the judged excerpt or transcript digest (`content_excerpt`), the
  collector summary, the old teaser. Under 40 characters of evidence (for
  example `Release 0.171.0`) counts as none. With none, the build fetches the
  article once. If that fails, the card keeps its old text and is not retried
  until evidence appears.
- **Output.** One sentence, aimed at 160 characters or fewer: what the item is
  or does and its key fact, in third person, without hype and without facts
  beyond the evidence. An answer that is empty, over 260 characters, or repeats
  the title is rejected and the old text stays.
- **Opinions.** An opinion gets its own prompt. The model sees the author
  (`publisher_name`, never the internal source name) and the post with its
  context: the quoted post, the shared link's card, and the author's thread.
  It writes one third-person sentence that names the author and says what
  they argued, for example "Thorsten Ball backs a call for agents to attach
  proof of correctness, such as passing tests, to their PRs." An answer that
  opens with "A post from" or "In a post" is rejected. No brief is asked for,
  and a card that holds one loses it. The cache entry records
  `prompt: opinion-v1`. An opinion summarized by the news prompt is
  summarized once more, after the build's new cards and inside the call cap.
- **Original text.** The replaced teaser moves to `source_summary_1line`.
- **Brief.** When the evidence holds at least `BRIEF_MIN_CHARS` (400,
  `pipeline/translator.py`) characters, the same call also writes `brief`: 3 to
  5 plain sentences on what the article says, in the model's own words, with
  only facts the evidence states. It gives the specifics (who shipped or found
  what, names, versions, numbers) without hype and without a "This article"
  opener. It is written from the same evidence as the summary: the judged page
  excerpt, the fetched article, or the collector's own text (an arXiv abstract,
  release notes, a full-text feed). A brief shorter than 150 or longer than
  1,200 characters, one that repeats the title or the summary, or one copied
  verbatim from the evidence is dropped, and the summary still applies. A card
  with no brief, under the floor or dropped, has no `brief` key. The front page
  shows the brief on its top five cards.
- **Cache.** `data/processed/summaries.json` maps the item URL to its summary,
  its brief, and the evidence they came from. A card is summarized once. It is
  summarized again only when its evidence is at least 20% longer than before (a
  fetched article after a snippet). An entry written before briefs existed is
  asked once more for its brief when its evidence clears the floor. That call
  keeps the entry's existing summary, and these backfills run after the build's
  new cards inside the same call cap. A rejected brief is not requested again
  until the evidence grows. Entries unseen for 30 days are dropped. The Korean
  card translation is keyed by a hash of `summary_1line`, so a new summary
  retranslates the card. The hash leaves `brief` out, so an English brief never
  retranslates a card.
- **Archive.** Each store save also records every brief in
  `data/i18n/en/briefs/` (`pipeline/brief_archive.py`), which is never pruned.
  The English recap pages and the English daily email read briefs from there
  (`docs/product-specs/multilingual-pretranslated-pages.md`, "Recap article
  briefs").
- **No thinking.** The summary surface sends `thinking: {"type": "disabled"}`
  (`config/translation.json` `surfaces.summary.thinking`). Haiku 5.5 thinks by
  default and its thinking counts against the 800-token output limit, which cut
  off half the replies on 2026-12-03. The setting sits next to the model
  because Sonnet 5.5 rejects it.
- **Limits.** At most `summaries.max_calls_per_run` (80) calls per build. Spend
  goes to the shared USD ledger (`docs/how-to/translation-budget-and-quota.md`).
  At the monthly cap, with no credentials (`summary_skipped
  reason=not_configured`), or when the build cannot persist ledger spend (dry
  run, failed static recovery), cached summaries still apply, nothing new is
  bought, and the build publishes as usual.

## Rolling 24-hour window and stable order

The default Brief covers the last 24 hours by feed arrival (`first_seen`), not
the reader's local calendar day. A slow RSS post or arXiv paper published
yesterday but admitted this morning is part of today's brief, and the window
does not reset to empty at midnight. Published dates remain the card display
date and the key for `/daily/<date>`, `/weekly/<week>`, and custom date ranges.

Within that window the served pool is append-only. `api/feed.js` accumulates
every run snapshot, orders a story by the score it had when it FIRST entered
the feed, and never evicts a story because a later run stopped re-selecting
it. A new story enters by its own admission score. This keeps a refresh from
removing or reshuffling cards the reader is already looking at.

Editorial caps (`config/editorial.yaml` `caps` / `role_totals`) are flood
guards for the top of the brief, not a ceiling on the window. Cap-compliant
stories come first; over-cap stories continue below a "More from ..." fold and
remain one click away. The default Brief is the cap-compliant mix with an
explicit finish line; `All` and the section lenses show the full pool.

Within the cap-compliant cards, repeated sources are spread out
(`config/editorial.yaml` `source_decay`, `lib/editorial.js`
`spreadRepeatedSources`): the k-th card already placed from one source ranks
at `utility * ((1 - floor) * decay^k + floor)`, so a run of four cards from one
source becomes cards spread through the list unless each is clearly stronger
than its neighbours.

The top five are rebalanced so one source cannot take more than three of the
five front-page slots. The rest of the order is untouched by that pass.

### Admission ledger

The 24h Brief is served from `data/brief/<UTC date>.json`, not from the run
snapshots. `pipeline/brief_ledger.py` reads the day's judged pool and admits
one card per story when it first passes:

- **Gate:** a judge score at or above 0.35 (the judge's keep band), or an
  unjudged item with at least 300 characters of evidence. The judge's review
  band sits below the keep threshold, so reviews are not admitted. Releases are admitted by release tier
  (the judge drops release notes by design). Off-topic is rejected. When the
  judge is unavailable and no evidence field exists, the item fails open
  (the feed must not empty when Jev is down); present-but-thin evidence is
  still rejected, unless the deterministic ranker gave the story an edition
  seat (`unjudged.admit_edition_picks`). That exception is how `openai_blog`
  reaches the Brief: the judge cannot fetch its pages. Opinions have their
  own gate (see Opinions).
- **Flood guards:** at most 5 admissions per source in any six-hour window,
  per-role daily caps (research 28, first-party 28, practitioner 18, community
  16, release 12, search 4, aggregator 4), and 120 admissions per UTC day.
  Opinions count only against their own 40 a day.

Admission uses the deck selector's utility (judge score, platform relevance,
coverage, source tune, in-edition) plus freshness evaluated at admission and a
major-release must-cover bonus. That sum is frozen on the card as
`score_at_first_seen`. Once admitted, a story keeps its card for the window;
later builds update coverage and `last_seen`, never remove it and never move
it down.

**Importance, the one part that moves.** Every ledger run rebuilds the
importance packet of each served card's event (`pipeline/deck_importance.py`
`brief_index`: distinct publishers, first-party source, launch, Hacker News
points; recap days never count, see
[deck-importance.md](deck-importance.md#the-served-brief)) and stores it on
the card as `importance`. For a card still inside its 24 hours:

```text
utility = max(utility, score_at_first_seen + weights.importance * importance.score)
```

The feed orders by `utility`, so a card can move up between refreshes as its
event gains publishers or points, and never down. A card admitted late
yesterday is promoted in yesterday's file. Admission order and the quotas read
the frozen sum, so the term changes no admission. `utility_basis` gains
`+importance:<part>` when the term raised a card. `weights.importance` is 0 in
`config/brief.yaml`: the packet is written and the order is unchanged until
owner grades choose a weight (phase 5 of
`docs/exec-plans/active/2026-12-05-feed-value-score.md`). If the index cannot
be built, the run admits and orders as it would without it and logs
`brief_importance status=error`.

A story gets one card: it is not admitted again while a retained
ledger holds it or its article URL, and it cannot be admitted more than 48
hours after the judged pool first saw it
(`admission.max_hours_since_first_sighting`). The 48 hours let a story a flood
guard held back still reach a quiet day's Brief. The feed API keeps the latest admission when a story spans two
ledger files, then applies the display caps, the top-band rules
(`brief_top_band` in `config/editorial.yaml`: at most three papers in the top
ten, no paper or long video in the lead) and the front-page source balance.

The run snapshots remain the source for calendar ranges (`Last 3d/7d/30d`,
explicit dates) and for the fallback when no ledger exists yet, or when a
day in the window has no file although a build has already run on it. The
current UTC day before its first build is not a gap: the Brief stays on the
ledger across midnight. The
crawler/no-JS feed seed is an edition snapshot, not the ledger; ledger-only
stories are reachable through their `/story` pages and the sitemap. Time decay
still shapes the run ranking; admission freezes freshness at the moment the
story enters the ledger, so a story does not lose its seat as it ages.

## Editor's Desk inserts

Editor's Desk notes may appear between ranked feed items when another site
surface helps the reader understand the story they are already reading. These
are editorial utility inserts, not generic cross-promotion.

Rules:

- No Editor's Desk insert appears before the early ranked stories.
- At most two Editor's Desk inserts appear in one feed render.
- Inserts are dismissible for the current browser session.
- Storyline inserts explain a followed/developing thread.
- Playbook inserts require a source-backed card for the surrounding story.
- Daily recap inserts are allowed only when the latest recap is fresh and
  unread.
- Knowledge map and Foundations should appear only when a story maps to a
  concrete topic/concept, not as generic destination ads.

## "New since your last visit"

The **New** badge, the meta-line "N new since your last visit" count, and the
"⚡ Catch me up" brief all share one definition: an item is new when it
**entered the reader's feed** after their previous visit. The catch-up band is
collapsed by default; expanding it is the reader's choice and does not move
the stable body below. The definition is keyed off `first_seen` (the ledger
admission time on the default 24h path, or the `run_at` when the item first
reached the ranked window on calendar paths), falling back to `published` only
when `first_seen` is absent (the no-history "latest" API path). Publish time alone is
the wrong signal: the pipeline surfaces arXiv papers, slow RSS, and resurfaced
stories days after their publish date, so keying off `published` silently drops
items that are genuinely new to the feed. Card display dates, storyline day
numbering, and Saved snapshots still show `published` first - those answer
"when was this written", not "is this new to me".

## Refresh on return

A reopened home page must not keep showing a feed it loaded hours ago. An iOS
Home Screen web app has no reload button and no pull-to-refresh.

- On `visibilitychange` to visible, or `pageshow` from the back-forward cache,
  the page acts only when the feed view shows, no dialog is open, and the last
  successful feed fetch is at least 10 minutes old (`RESUME_REFRESH_MS`).
- Within 200px of the top (`RESUME_TOP_PX`) it refreshes the feed in place.
- Further down it fetches the feed once. When the reply holds a story the page
  does not show, one "New stories since you left" pill appears under the site
  bar; "Show" scrolls to the top and refreshes. A failed fetch shows nothing.
- `resumeDecision()` holds the rule; `tests/test_home_resume_refresh.mjs`
  tests it.

## Live cue and new stories

The masthead status line ends with a live cue: a dot, "Updated {age}", then
"checked hourly". The age is from the newest run in the `/api/feed` reply
(`runs[0].run_at`, else `ledger.updated_at`) and is rewritten every minute
without touching the list.

- The dot is 8px. While the build is under 90 minutes old
  (`LIVE_FRESH_MS`) it is signal green and breathes by opacity (0.3 to 1,
  0.7s, alternate, infinite). Older, it is still and muted, and the text states
  the age. Under `prefers-reduced-motion: reduce` it never animates.
- While the tab is visible, the page fetches the current feed URL every 10
  minutes (`FEED_POLL_MS`). When the reply's top 12 hold stories the page
  lacks, the list is left alone and "checked hourly" becomes a chip, "{n} new
  stories · Refresh". The chip re-renders the list from that reply, with no
  page reload. A reply for a view or range the reader has since left is
  ignored; a click after a view change fetches again.
- The chip replaces the text in the same grid cell, which a hidden copy of the
  longest chip ("12 new stories · Refresh") sizes from the first render, so it
  appears with no layout shift and covers no story text.
- The poll and the resume probe share one fetch (`fetchFeedQuietly()`) and one
  rule for new stories (`unseenStories()`); `tests/test_home_live_cue.mjs`
  tests the rule, the freshness threshold and the chip text.
- Analytics: `feed_new_stories_shown` and `feed_new_stories_refresh`
  (`docs/how-to/posthog-setup-and-dashboard.md`).

## Behavioral invariants

- Existing date ranges, topic pinning, search, Saved items, feedback, sharing,
  onboarding, catch-up, storyline notices, and reader-tuning behavior remain.
- `total_items` and `has_more` determine whether completion may be claimed.
- A refresh inside the window never removes an admitted story. Over-cap
  stories remain in `items` with `beyond_cap: true` under the fold.
- Local preview may read `data/processed/latest.json` when `/api/feed` is not
  available; production continues to use the API.
- Controls retain visible focus and 44 px targets. Reduced-motion preferences
  are respected.

## Latest editorial content

The pre-story area shows up to three published editorial headlines with direct
links and source dates. When Catch me up is present, these rows appear inside
that card; response order never chooses a competing promo owner. The separate
`/updates` collection offers Latest/Unread browsing across all publishers.
See `nav-update-indicators.md` for the producer and opened-version contract.
