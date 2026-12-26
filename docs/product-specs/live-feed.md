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
4. **Finish line** - the Brief's stories (those that hold a place, twelve at
   most) end with a link to the rest of the window's stories in the All view,
   or a caught-up marker when there are none.

The Brief shows as a short list of rows that open in place. The API supplies the
order (the reader order, `reader-order.md`). Contract: `feed-front-page.md`.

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

A source may keep only some post kinds with `kinds` (`post`, `thread`,
`quote`, `article`); the collector skips the rest. Google Cloud Tech
(`x_googlecloudtech`) contributes only its X Articles, and its role is
`first_party`, not `practitioner`.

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
  (`opinion` in `config/brief.yaml`): verdict `drop`, or a score under
  `opinion.min_admit_score` (0.40). Review-band posts are admitted, so
  the Opinions view holds every post the judge kept or held for review. There
  is no evidence floor, because a post is its own whole text, and an unjudged
  post fails open. Opinions have their own daily quota (40) and never count
  against the role or global quotas, so admitting one cannot cost a story its
  card.
- **Brief top.** In the Brief an X account holds at most one of the twelve
  composed seats (`account_seats` in `config/reader_rank.yaml`
  `composition`). Otherwise the reader order treats an opinion like any
  story. The capped views (All, Opinions and calendar date ranges) treat
  opinions as their own role, not as practitioner blogs: one per account and
  two in all ahead of the over-cap cards (`caps.opinion` and
  `role_totals.opinion` in `config/editorial.yaml`).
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
- **Copies and mass uploads.** A repository nobody has forked is not flagged,
  and neither is one that carries a well-known project's name from another
  account with almost no forks. A real project that is new passes once people
  fork it. Rules: `docs/ideas/agent-skill-radar.md`, "Trust".
- **Removed stories.** Every feed view and RSS leave out a story listed in
  `config/removed_stories.json`, from the first hourly run after it is listed
  (`removed_urls` in `data/processed/editorial.json`).
- **Type and lane.** Always `news`, never `release`, so the Brief keeps it: the
  `skill_launches` ranking lane types every item `news` whatever its title
  says. The lane holds 2, judge-gated, with a `pool_reserve` that covers the
  whole 7-day lookback.
- **Judge and admission.** The judge reads the repository page; its README
  clears the 300-character evidence floor. The source has its own `launch`
  role (`config/editorial.yaml`): two at the top of a capped view
  (`caps.launch`, `role_totals.launch`; the Brief has no role caps), six
  admissions a day (`quotas.roles.launch` in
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
  with no brief, under the floor or dropped, has no `brief` key. The home
  page's short list offers the brief in a story's open row.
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

## Reader labels

A Brief card can carry four labels that say what the story is to one reader,
and a score built from them. The score orders the Brief (`reader-order.md`)
and is a non-release card's admission utility (see Admission ledger). The
admission gate does not read the labels. The per-source admission guard reads
the job. The feed API passes both fields through on every card.

The reader is an engineer who uses AI agent tools every day (coding agents,
agent SDKs, MCP servers, model APIs) or builds such tools.

- **Card fields.** `reader` holds the labels and the rubric version, and
  `reader_score` is a number from 0 to 1:

  ```json
  "reader": {"job": "proven", "distance": "core", "measured": 0.96, "actionable": 0.41, "rubric": "reader-v1"},
  "reader_score": 0.5512
  ```

  A card that was not labelled has neither field. `reader.stale` and
  `reader.vouch` record their factor when it is under 1.
- **Labels.** `job` is `changed` (the item announces one specific change the
  reader can use now), `proven` (someone ran or measured something that exists
  and reports what happened), `new` (something not yet proven by use) or
  `noise` (a roundup, marketing, industry narrative, an item with no detail).
  `distance` is `core` (agents, tool use, evals, agent security and memory,
  the model APIs and models agents run on), `adjacent` (serving, hardware,
  training, data platforms, retrieval) or `far`. `measured` is the probability
  that the item reports measured results from running something. `actionable`
  is the probability that the reader would change something this week because
  of it. The exact questions are in `config/reader_rank.yaml`.
- **Who labels.** Jev, the quality judge. After the gate, the build asks Jev
  these four questions for every item the gate scored, in a request of its own
  (`pipeline/reader_labels.py`). The request holds the same title, source and
  evidence the gate read. An item the gate left unjudged (thin evidence, no
  key, a failed call) is not asked. A post from X is asked at any length, as
  the gate does. Every item type gets the same four questions.
- **The gate does not move.** The reader request is separate from the gate's
  request. The gate's score, signals, category, cache entries and
  `data/processed/judgments.json` are the same with the pass on or off
  (`tests/test_reader_labels.py`, `GateUnchangedTest`).
- **Store.** `data/processed/reader_labels.json` keeps the answers, keyed like
  a gate judgment: item, model, rubric version, question wording and evidence
  bucket. An item is asked once. It is asked again when its evidence moves to
  another bucket, when the wording changes, or after 14 days.
- **Score.**
  `reader_score = JOB * DISTANCE * M * A * J * STALE * VOUCH`.
  `JOB` is 1.0 for changed, 0.9 for proven, 0.6 for new and 0.05 for noise.
  `DISTANCE` is 1.0 for core, 0.55 for adjacent and 0.2 for far.
  `M` is `0.5 + 0.5 * measured`, and 1.0 for a `changed` story, because a
  change is judged by what changed and not by measurements.
  `A` is `0.5 + 0.5 * actionable`. `J` is `0.5 + 0.5 * judge_score`, with 0.5
  for a card that has no judge score. The weights are in
  `config/reader_rank.yaml` and can change without asking Jev again.
- **Stale on arrival.** `STALE` is 1.0 while the lag is within the job's grace
  period. After that it is `max(0.25, 0.5 ** ((lag - grace) / half_life))`.
  The lag is the hours from `published` to the feed's first sighting of the
  story, the same sighting the admission bound uses. Grace is 48 hours for
  changed and noise, 96 for new and 168 for proven. The half-life is 24 hours
  for changed and noise, 72 for new and 168 for proven. A card with no usable
  `published` time gets 1.0. When the factor is under 1.0 the card records it
  as `reader.stale`. The lag ends at the first sighting and not at the current
  time, so the score is fixed when the card is stamped and the reader order
  does not move during the day. A plain decay by publish age was rejected. In
  the 2026-12-05 Brief, publish ages ran from 7 to 63 hours and 27 of 71 cards
  reached the feed more than a day after publication (arXiv 36 to 46 hours
  late, X posts up to 60). A 24-hour half-life on changed stories moved the
  Gemini API change from 1st to 7th and Qwen4 on vLLM from 5th to 12th. That
  penalised the day's most useful stories for the feed's own ingestion delay.
  The grace period keeps a change from yesterday at the top and still demotes
  a weeks-old post that arrives as if it were news.
- **Vouch.** Every other term reads the story's own text, which its author
  writes. `VOUCH` reads what readers outside it did. It is 1.0 for a story
  from a curated route. A story from a route anyone can submit to (source
  role `community`, `research` or `aggregator`: Hacker News, arXiv, Papers
  with Code) gets 1.0 once something outside it vouches for it, and 0.5
  until then. There are five ways: 10 Hacker News points, 100 GitHub stars,
  10 Hugging Face paper upvotes, acceptance at a venue (`arxiv_accepted` is
  1), or a URL on a known publisher's own site. The first four are `traction`
  numbers with a threshold each (`score.vouch.signals`). The fifth is
  standing, not traction: `score.vouch.publishers` is the owner's list of
  105 publishers' own hosts (drawn from the hosts that reached the feed
  through Hacker News; the decision log has how), and a URL whose host is one of them or a subdomain of one (on a
  label boundary: `notscale.com` does not match `scale.com`) is vouched for.
  It is read from the card's URL, stored nowhere and adds no field. The list
  names the narrowest host that is a publisher's own (`blog.google`, never
  `google.com`), and `reader_rank.validate_config` refuses a shared host
  anyone can publish on (`SHARED_HOSTS`), an entry with a scheme, a path,
  uppercase or a leading `www.`, and a duplicate. A name on the list only
  lifts the discount; the labels still judge the article. It applies to every job. When the factor is
  under 1.0 the card records it as `reader.vouch`. The numbers are
  `score.vouch` in `config/reader_rank.yaml`; `roles: []` or `unvouched: 1`
  turns the rule off. The reasons and the replay are in `reader-order.md`
  ("Why a vouch factor...").
- **Traction.** A card's `traction` holds what is known from outside the
  story, as non-negative integers: `hn_points` and `hn_comments` from
  `data/processed/hn_signal.json` (any card whose URL or HN id matches a read
  story, not only Hacker News cards), `github_stars` for a
  `github.com/<owner>/<repo>` URL (not an issue, pull request or discussion
  page, which anyone can write), `hf_upvotes` for an arXiv paper with a
  Hugging Face page, and `arxiv_accepted` for an arXiv paper (1 when the
  arXiv API gives it a journal reference or a comment saying a venue
  accepted or published it, else 0), all from `data/processed/traction.json`.
  A card with nothing known has no `traction`. `pipeline/traction.py refresh`
  stamps it on the cards of today's and yesterday's ledgers in every hourly
  run after the edition build. It reads stars and upvotes one key a request
  when the last read is 3 hours old, and venue acceptance 50 papers a
  request, 3 seconds apart, when the last read is 24 hours old. At most 120
  HTTP requests a run, oldest read first. Hacker News re-reads a story hourly
  on its first day (`pipeline/hn_signal.py`). Each
  run logs `traction cards=.. recap=.. due=.. read=.. failed=.. requests=.. stored=.. stamped=.. rescored=..`.
  The same run also looks up the rows of today's and yesterday's judged pool
  that a daily or weekly recap bundle can take (a feed edition carried the
  row, or the deck adds its verdict from the pool:
  `deck_bundle.recap_can_take`) and whose score traction can change (an open
  route, not a known publisher's site). `cards` counts the ledger URLs and
  `recap` the extra pool URLs. Pool rows are not written back; the recap
  bundle reads their numbers from `traction.json` when it is built
  (`pipeline/desk_order.py`) and never goes to the network. A story is
  looked up only while it is in that two-day pool, so a weekly recap scores
  an early-week story with the numbers it had when the feed last saw it.
- **Stamped once.** The Brief ledger computes the two fields when it admits a
  card whose pool row has labels. A card admitted before its labels existed
  gets them on a later run, the way a late judgment arrives
  (`brief_ledger.stamp_reader_fields`), and a non-release card then takes its
  `reader_score` as its utility. Each run stamps the day's cards before it
  admits new ones, so a card that just became `changed` or `proven` frees its
  source and role in the same run. Each run also stamps yesterday's file
  (`stamp_previous_day`), because a card admitted late in the UTC day is
  served from it: a card admitted at 23:30 takes labels that reach the pool at
  00:10. A new card from an open route is scored with the `traction` it
  carries, usually none, so it is admitted at the unvouched score.
- **Rescored when the vouch factor moves.** The traction step rescores a
  labelled non-release card whose vouch factor changed, from the card's own
  fields only: its labels, `judge_score`, the stored `reader.stale` and its
  `source_role`, `url` and `traction` (`reader_rank.rescore`,
  `brief_ledger.set_traction`). `reader_score`, `utility` and
  `score_at_first_seen` take the new score. Nothing else moves a stamped
  card's score, and a card whose factor did not change keeps its score byte
  for byte.
- **Cards that stay unlabelled.** Labels reach a card only through its pool
  row, and a row that has left the candidate pool is never judged again. A
  card admitted before labels began, or during a Jev outage, keeps no label
  until it ages out of the 24-hour window. On 2026-12-05, after the first four
  labelled runs, 197 of 392 pool rows and 14 of the day's 68 cards carried
  `reader`. Every judged row a run saw since labels began was labelled. The 54
  unlabelled cards all had pool rows that left the candidate pool before
  15:07 UTC.
- **Composed order.** The feed API builds the Brief's order from the window's
  cards at request time. `lib/reader-order.js` owns the rule and nothing in
  the pipeline repeats it. A tool that needs the order asks the feed handler,
  the way `scripts/brief_order.mjs` does.
  The rule's numbers are in `config/reader_rank.yaml` `composition`, and each
  build publishes them as `reader_rank.composition` in
  `data/processed/editorial.json`, next to `reader_rank.rubric`: `size` (12
  cards in the top), `changed_seats` (3), `new_seats` (4, a soft limit for new
  stories whose distance is core), `account_seats` (1 seat per X account),
  `extra_new_decay` (0.7) and `extra_new_floor` (0.3) for a new story past its
  seats, `judge_floor` (0.6) and `seat_floor` (0.25). A noise story takes no
  seat, and no card is dropped.
- **Failure.** The pass is fail-open. With `reader_labels.enabled: false` in
  `config/judge.yaml`, no key, a failed request, an answer outside the label
  words or an exhausted time budget, the item has no labels and the build
  goes on. An unlabelled card is admitted at utility 0 and served after the
  labelled ones, newest first, except that it takes a free place in the
  Brief (`reader-order.md`, "Three states"). Each build
  logs one line:
  `reader_labels labelled=3 cached=137 failed=0 skipped=0 judged=140 store_entries=4210 seconds=1.4 reason=ok`.
- **Cost.** The 2026-12-05 trial asked Jev about 71 cards for $0.0041, as the
  API reported: about 1,390 input tokens and 120 output tokens a card. The
  gate's store holds 4,870 judgments from 14 days, 335 to 630 on each of the
  last five full days. The pass makes one request for each, so it adds 350 to
  630 requests and 2 to 4 cents a day.
- **Trial.** `scripts/reader_label_trial.py` asks live Jev about the
  2026-12-05 Brief and compares the answers with the labels on record
  (`docs/how-to/jev-quality-benchmark.md`, "Reader labels").
- **Time.** The pass stops waiting at `reader_labels.time_budget_seconds` (120). Requests not yet started are
  cancelled and their items stay unlabelled until the next build (`reason=time_budget`). A request already in
  flight cannot be stopped, so `request_timeout_seconds` (20) and `request_max_retries` (1) bound what is left:
  the worst case added to a build is under three minutes (`pipeline/budgeted_pool.py`).

## Rolling 24-hour window and stable order

The default Brief covers the last 24 hours by feed arrival (`first_seen`), not
the reader's local calendar day. A slow RSS post or arXiv paper published
yesterday but admitted this morning is part of today's brief, and the window
does not reset to empty at midnight. Published dates remain the card display
date and the key for `/daily/<date>`, `/weekly/<week>`, and custom date ranges.

Within that window the served pool is append-only. A refresh never removes an
admitted story. A card's `reader_score` is fixed once it is stamped, so a
labelled card moves only when a better story arrives or a card admitted
unlabelled gets its labels.

The Brief is served in the reader order (`reader-order.md`): at most twelve
composed seats by `reader_score`, then every other labelled card by score,
then the cards without labels, newest first. The Brief has no per-source cap,
no role cap and no `beyond_cap` card. The home page shows the cards that hold
a place, twelve at most, and links the rest, from the first `ranked` card, in
the All view.

Editorial caps (`config/editorial.yaml` `caps` / `role_totals`) order the
other views: All, News, Platform, Research, Releases and Opinions on the
24-hour window, every calendar date range (any lens) and RSS. Cap-compliant
stories come first; over-cap stories follow with `beyond_cap: true` and are
never dropped. Within the cap-compliant cards of those views, repeated sources
are spread out (`config/editorial.yaml` `source_decay`, `lib/editorial.js`
`spreadRepeatedSources`): the k-th card already placed from one source ranks
at `utility * ((1 - floor) * decay^k + floor)`. When no card is negative the
raw utility is used, so an unlabelled card (utility 0) does not change how the
scored cards spread, and the zeros stay last in the order given.

The Brief lens of a calendar date range (`window=published`) still opens as a
front page, so on top of the caps it keeps the top-band rules
(`config/editorial.yaml` `brief_top_band`, `api/feed.js` `applyTopBandRules`
and `balanceTopBand`): at most 3 research items in the top ten, no paper or
video lead, and at most 3 cards per source in the top five. A replay of 79
calendar windows without them led 40 with a paper. The 24-hour Brief does not
use them; its lead rule is in `lib/reader-order.js`.

The 24-hour views other than the Brief read the ledger in utility order, then
newest admission first, so while no card is labelled they also run newest
first.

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
- **Flood guards:** per-role daily caps (research 28, first-party 28,
  practitioner 18, community 16, release 12, search 4, aggregator 4, launch
  6, default 12) and a per-source guard of 5 admissions per source in any
  six-hour window. Both hold and count only releases, unlabelled stories and
  stories whose reader job is `new` or `noise`. A `changed` or `proven` story
  is neither held nor counted. The 120 admissions per UTC day count every
  story. Opinions count only against their own 40 a day. Each ledger's
  diagnostics report `source_quota_exempted` and `role_quota_exempted` (the
  day's `changed` or `proven` stories admitted past a guard that would have
  held them had it counted every card, summed over every run of the day) and
  `rejected_quota_jobs` (each quota's rejections by reader job). A replay of
  2026-12-03 and 12-04 with real labels admitted 108 and 118 cards, so 12-04
  came close to the 120.

Candidates are admitted in utility order, then first sighting. A card's
`utility` and `utility_basis` are:

- `reader`: a non-release story with clean reader labels. `utility` equals
  `reader_score` and `score_at_first_seen`, including after a rescore by the
  traction step.
- `unlabelled`: a non-release story without labels, at utility 0. It takes
  its `reader_score` as utility the first time labels reach it.
- `release:<tier>`: a release, at its tier's value in `config/brief.yaml`
  `release` (major 1.55, unknown 0.03, minor 0.02). A major release sits
  above every `reader_score`, so the Releases view leads with it. Unknown and
  minor sit with the noise stories. At 0.30 and 0.20 they outranked 47 and 26
  of the 71 labelled cards of 2026-12-05 in the All view. Known limit: an
  unlabelled story (utility 0) still sorts below every release in the All
  view.

While labels are missing, every non-release story has utility 0, so under the
role caps admission is first come, first served, not best judge score first.
A card labelled while the labels were a shadow (it carries `reader_score` but
still the old weighted utility) takes its `reader_score` as utility on the first run
after the merge. A card admitted before this rule and still unlabelled keeps
its old `utility` until it ages out.

Once admitted, a story keeps its card for the window; later builds update
coverage and `last_seen`, never remove it. A story gets one card: it is not
admitted again while a retained
ledger holds it or its article URL, and it cannot be admitted more than 48
hours after the judged pool first saw it
(`admission.max_hours_since_first_sighting`). The 48 hours let a story a flood
guard held back still reach a quiet day's Brief. The feed API keeps the
latest admission when a story spans two ledger files, collapses duplicate
stories, drops quarantined search and first-party titles, then orders the
Brief in the reader order and every other view with the display caps.

The run snapshots remain the source for calendar ranges (`Last 3d/7d/30d`,
explicit dates) and for the fallback when no ledger exists yet, or when a
day in the window has no file although a build has already run on it. The
current UTC day before its first build is not a gap: the Brief stays on the
ledger across midnight. The
crawler/no-JS feed seed is an edition snapshot, not the ledger; ledger-only
stories are reachable through their `/story` pages and the sitemap. Time decay
still shapes the run ranking. A card's `reader_score` measures staleness at
the pool's first sighting, not at request time, so a story does not lose its
place as it ages.

## Storyline notice

One insert remains: the notice that a storyline the reader
follows moved ("A storyline you follow moved", with a link to the thread and a
"Mark as seen" control). It follows the last story of the brief, never inside
it, and needs `/api/storylines`, which the page also
loads for the storyline badges on cards.

The Skill Lab promotion, the Playbook takeaway matched to a story, and the
daily recap card were removed on 2026-12-06, with their `/api/playbook` fetches
and dismissal keys. After the Brief comes one row of
problems to fix ([home-sections.md](home-sections.md)).

## "New since your last visit"

The **New** badge, the meta-line "N new since your last visit" count, and the
"⚡ Catch me up" brief all share one definition: an item is new when it
**entered the reader's feed** after their previous visit. The short list shows
only the badge; the count and the band show in the other views. The catch-up band is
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
  appears with no layout shift and covers no story text. On the short list the
  line is the day and the age, and the chip takes the place of the age.
- The poll and the resume probe share one fetch (`fetchFeedQuietly()`) and one
  rule for new stories (`unseenStories()`); `tests/test_home_live_cue.mjs`
  tests the rule, the freshness threshold and the chip text.
- Analytics: `feed_new_stories_shown` and `feed_new_stories_refresh`
  (`docs/how-to/posthog-setup-and-dashboard.md`).

## Behavioral invariants

- Existing date ranges, topic pinning, search, Saved items, feedback, sharing,
  onboarding, catch-up, storyline notices, and reader-tuning behavior remain.
- `total_items` and `has_more` determine whether completion may be claimed.
- A refresh inside the window never removes an admitted story. In the
  capped views, over-cap stories remain in `items` with `beyond_cap: true`.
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
