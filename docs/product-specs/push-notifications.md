# Push notifications

A reader who installed LLM Digest to the Home Screen, or who reads in a desktop
or Android browser that supports Web Push, can turn on notifications. A push
tells them a story reached the front page, a topic they watch has news, a
storyline they follow moved, or a recap is out. Tapping it opens that page in
the app.

Push is off until the owner sets the VAPID keys
([setup](../how-to/push-notifications-setup.md)). Until then no surface shows,
`/api/push` answers 503, and the sender logs `push_skipped`.

## Triggers

Each trigger is a switch per reader. All default on.

| switch | event | push text | opens |
| --- | --- | --- | --- |
| Front page | a story newly enters the first five stories of the default Brief (24-hour arrival window, home order) while holding a composed seat. A card without reader labels holds no seat, so a Brief with no labelled card sends no front-page push | "New on the front page" and the story title | `/story/<sid>` |
| Watchlist | a story about a watched topic arrived since the last run (`data/watch/index.json`, at most 3 per topic) | "Watchlist · <topic>" and the story title | `/story/<sid>` |
| Followed storylines | a followed storyline's `last_updated` moved (`data/storylines/index.json`) | "Storyline update · <name>" and the newest item's title | `/storyline/<slug>` |
| Daily and weekly recaps | `data/daily/latest.json` changed date, or `data/weekly/latest.json` changed week | "The daily recap is ready" and the recap's first highlight | `/daily/<date>`, `/weekly/<week>` |

A story that leaves the front page and comes back within 3 days does not push
again. A reader never hears about the same story twice within 3 days, whichever
trigger finds it. A story that is both watched and on the front page is told as
the front-page one.

## Guardrails

- **One push per reader per run.** Everything new folds into one push. The
  first event by kind (front page, storyline, watch, daily, weekly), then by
  rank, leads; the body ends "And N more". The front page leads because it is
  at most five stories and the site's pick of the day, while a watched topic
  matches every new story about it.
- **Quiet hours.** No push from 22:00 to 07:00 in the reader's time zone
  (`Intl.DateTimeFormat().resolvedOptions().timeZone`, re-sent on every sync).
  Events are held and fold into the first push after 07:00.
- **Daily cap.** At most 8 pushes per reader per local day
  (`config/push.yaml` `daily_cap`). Events past the cap are held for the next
  day.
- **Held events expire** after 24 hours.
- **Pause notifications** keeps the subscription and the switches and sends
  nothing. Events while paused are dropped, not held.

The UI copy names the quiet hours; `tests/test_push_notify.py` fails when
`config/push.yaml` and the English copy disagree.

## Language

Pushes are in the language the reader turned them on in. The language updates
when they use a page with a full UI dictionary (the home and subscribe pages),
so an English-only story page never switches a Korean reader to English.

- Headings: `config/ui/<code>.json` `push.note*`.
- Story titles: `data/i18n/<code>/feed/cards.json`, else English.
- Storyline names: `data/i18n/<code>/storyline/<slug>.json`, else English.
- Recap text: `data/i18n/<code>/{daily,weekly}/<id>.json` first highlight.
- Links: the localized page when `web/<code>/...` has it, else the English
  page, else the localized home page. Every link carries `?from=push`.

## Surfaces

`window.aiFeedPush` in `web/site-chrome.js` decides where push can work;
`web/push.js` (lazy) draws the surfaces and owns the subscription.

| support | when | surfaces |
| --- | --- | --- |
| `ready` | secure context with a service worker, `PushManager` and `Notification`, and not an iOS browser tab | Desk section; the app card when installed |
| `needs-app` | install state `ios` (iPhone or iPad Safari, Chrome or Edge on iOS) | Desk section with directions and an Add to Home Screen link |
| `none` | everything else | nothing |

- **App card.** In the installed app (install state `installed`), under the site
  header: "Get notified about front-page stories and your Watchlist" with
  **Turn on** and **Not now**. It shows only while the permission is
  unanswered, notifications are off, Not now was never tapped, and the Paste
  card is not offered. The Paste card comes first; the two never show together.
  After **Turn on** it says "Notifications are on" for 2.5 seconds, then leaves.
  Turning notifications on from Editor's Desk removes it at once: `turnOn`
  fires `ai-feed-push-on` on window, and the card listens for it.
- **iPhone install sheet.** Before install, the sheet's preview draws a
  front-page notification banner and says notifications can be turned on in
  the app, only where `vapidKey()` returns a key
  ([Home Screen install](home-screen-install.md#install-preview)).
- **Editor's Desk.** A Notifications group after Move reading data: one
  sentence on what arrives, the master switch "Notifications on this device",
  and when on, the four trigger switches plus Pause notifications. The Watchlist
  row says "Watch a topic from any story to get these" while the Watchlist is
  empty. A denied permission shows the master switch off and disabled, with
  directions to allow it in Settings.

| App card | Card after Turn on | Desk, on |
| --- | --- | --- |
| ![App card](../assets/push-notifications-2026-12-04/app-card-en-light.png) | ![Notifications are on](../assets/push-notifications-2026-12-04/app-card-on-en-light.png) | ![Desk with switches](../assets/push-notifications-2026-12-04/desk-on-en-light.png) |

| Desk, off | Desk, paused | iPhone Safari |
| --- | --- | --- |
| ![Desk, off](../assets/push-notifications-2026-12-04/desk-off-en-light.png) | ![Desk, paused](../assets/push-notifications-2026-12-04/desk-paused-en-light.png) | ![Needs the Home Screen app](../assets/push-notifications-2026-12-04/desk-needs-app-en-light.png) |

Korean, dark: [app card](../assets/push-notifications-2026-12-04/app-card-ko-dark.png),
[Desk off](../assets/push-notifications-2026-12-04/desk-off-ko-dark.png),
[Desk on](../assets/push-notifications-2026-12-04/desk-on-ko-dark.png),
[iPhone Safari](../assets/push-notifications-2026-12-04/desk-needs-app-ko-dark.png).
English, blocked: [Desk](../assets/push-notifications-2026-12-04/desk-blocked-en-light.png).

## Turning on

The tap calls `Notification.requestPermission()` before anything it awaits,
because iOS accepts the prompt only inside a tap. Once granted, the page
subscribes with the VAPID public key from `/api/client-config`
(`push.vapid_public_key`) and posts the whole record to `/api/push`. A failed
save leaves notifications off and says so.

## Keeping the record in step

The record holds the switches, the language, the time zone, and the slugs of
the reader's Watchlist (`ai_feed_watchlist_v1`) and follows
(`ai_feed_storyline_follows_v1`). `sync()` builds it, compares it with the last
one sent (`synced` in `ai_feed_push_v1`) and posts only on a difference. It
runs on every page load while notifications are on, when the page is hidden
(with `keepalive`), and on a `storage` event for those keys. It also makes a new
browser subscription when the browser dropped the old one, and turns
notifications off here when the permission was revoked in Settings.

Turning off posts `unsubscribe`, then unsubscribes the browser.

## Server

- `POST /api/push` (`api/push.js`) parses every field at the boundary: a body
  under 8 KB (counted while it streams, so a chunked body is cut off too), an
  https endpoint on FCM, Apple, Mozilla or WNS, a `p256dh` that imports as a
  P-256 public key, a 16-byte `auth`, known slugs (50 each at most), a real time
  zone, a known locale. It refuses cross-origin writes and more than 20 writes per
  minute per IP (`PUSH_LIMITER`). It writes `push/subs/<sha256(endpoint)>.json`
  in the `DATA` bucket and keeps `created_at` across updates.
- The R2 data source reads only `data/<key>` (`worker/src/r2-source.js`), and
  `scripts/r2_sync.py` writes and removes only `data/` keys, so no API can serve
  a subscription and no deploy can overwrite one.
- `pipeline/push_notify.py` runs after every successful "Deploy to Cloudflare"
  run, so a tapped push opens a live page. The deploy starts
  `.github/workflows/push-notify.yml` as its last step with the commit it
  deployed (`gh workflow run push-notify.yml -f dry_run=false -f ref=<sha>`).
  No workflow here may wait on a `workflow_run` event: a run started with
  `GITHUB_TOKEN`, as the hourly feed's deploy is, emits none
  (`tests/test_push_notify.py` `TriggerTest`).
  It reads the deployed checkout and R2, writes `push/state.json` before it
  sends (a crash loses pushes rather than repeating them), sends with
  `pywebpush` (TTL 6 hours), and deletes subscriptions that answer 404 or 410
  or whose keys cannot encrypt a message, so one bad record never stops the
  run. A transient failure reading `push/state.json` fails the run instead of
  starting over, which would drop every reader's held events and counts. Held
  events are checked against the reader's switches, Watchlist and follows again
  when they go out. The first run only records the cursor. Log line:
  `push_sent=N push_failed=N push_pruned=N push_held=N`.
- The service worker (`web/sw.js`) shows every push (browsers revoke a
  subscription that pushes silently), keeps the link on this origin, and on a
  tap focuses an open app window and navigates it, or opens one.

## Storage and analytics

`ai_feed_push_v1` (`{ on, prefs, locale, synced }`) and
`ai_feed_push_card_dismissed_v1` are in `NOT_TRANSFERRED`: a subscription
belongs to one device. Events, counts only: `push_enabled` (`surface`: `card`
or `desk`), `push_disabled`, `push_prefs_changed` (`pref`, `value`), and
`push_open` on a page opened with `?from=push`, which is then removed from the
address.

Tests: `tests/test_push_api.mjs`, `tests/test_push_notify.py`,
`tests/test_push_client.mjs`, `tests/test_sw_push.mjs`, `tests/test_push_ui.py`.

## Needs a real device

The browser pass mocks `PushManager` and `Notification`. Not verified until the
owner tries it on a phone: the iOS permission prompt from the card inside the
Home Screen app, a delivered push and its tap on iOS and Android, quiet hours on
a real clock, and Safari's handling of a subscription after an app update.
