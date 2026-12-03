# Move reading data

A reader's saved stories, Watchlist, follows and reader id live in this
browser's localStorage. iOS gives a Home Screen web app its own empty storage,
so a reader who adds the site to the Home Screen starts again with nothing. The
same feature moves the data between any two browsers.

## What the reader does

1. Editor's Desk, Settings, **Move reading data**.
2. **Copy reading data** in the browser that has the data.
3. In the other browser or the app, open the same dialog, **Paste**, **Add to
   this browser**. The page reloads, because pages read storage once at start-up.

The iPhone Home Screen app shows a one-time notice on first launch when its
storage holds nothing the reader chose: "Copied your saved stories in Safari? Tap Paste. ..." with a
Paste button. Any choice sets `ai_feed_transfer_prompt_done_v1`.

## Code

`LDT1.` + base64url of the deflate-raw bytes of `{ v: 1, at, keys }`, or
`LDT0.` + base64url of the JSON bytes when `CompressionStream` is missing.
Decode accepts both, ignores whitespace, drops keys outside the registry and
fails with `not_a_code`, `damaged`, `too_large` (over 1 MB decoded) or
`newer_version`. The code holds no email address; the Watchlist email key holds
only slugs and a time.

## Registry

`web/reader-transfer.js` owns two tables. `TRANSFER_KEYS` lists each key that
moves with a merge `kind`; `NOT_TRANSFERRED` lists every other key with the
reason. `tests/test_reader_transfer_registry.py` fails when a storage key in the
code is in neither, so a new key forces a decision.

| kind | join |
| --- | --- |
| `json` | objects by key (local value wins a clash), arrays by item, else local; `maxEntries` caps the result (Watchlist 25, as `lib/follow.js`) |
| `flag` | `1` when either side is `1` |
| `latest` | the larger number |
| `identity` | the reader id; taken from the code only when the browser is fresh |
| `keep` | local when set, else incoming (only allowed values) |

A browser is **fresh** when no key except the reader id, the last-visit time
and `startup` keys is set. `ai_feed_editorial_state_v2` (written by
`nav-updates.js`) and `theme` (written by the home page) are `startup` keys
because a new browser holds them after one page load; counting them would make
no browser fresh and the reader id would never carry over, so analytics would
count Safari and the app as two readers.

## Not covered

sessionStorage keys, cookies, PostHog's own storage and the email subscription
itself (the provider owns the list). Nothing leaves the browser: the code moves
through the clipboard.

## Analytics

`reader_transfer_exported` and `reader_transfer_imported`, with counts only.
