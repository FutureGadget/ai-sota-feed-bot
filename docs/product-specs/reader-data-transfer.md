# Move reading data

A reader's saved stories, Watchlist, follows and reader id live in this
browser's localStorage. iOS gives a Home Screen web app its own empty storage,
so a reader who adds the site to the Home Screen starts again with nothing. This
feature moves the data into the app, and between any two browsers.

## What the reader does

The common case needs no setting:

1. In Safari, the reader taps **Add to Home Screen** (the Editor's Desk row or
   the home feed's install card). When this browser holds saved stories, a
   Watchlist or follows, the same tap copies them to the clipboard. The install
   sheet's first line confirms it with a check mark: "Copied your saved stories
   and Watchlist. You'll paste them in the app."
2. The reader opens the new Home Screen app. The top of the home feed shows a
   card, "Bring your saved stories and Watchlist from Safari", with **Paste**
   and **Not now**.
3. **Paste** reads the clipboard (iOS shows its own Paste confirmation), adds
   the data, says what arrived ("Added 4 saved stories and 3 watched topics.
   Reloading.") and reloads, because pages read storage once at start-up.

Between any two browsers, or when the clipboard was overwritten, the Editor's
Desk has a **Move reading data** group under the destinations. Its primary
button fits where the reader is: **Copy reading data** in a browser, **Paste
reading data** in the Home Screen app. The other action is a quiet link next to
it. One sentence explains the group; the copy is plain and never says "code"
or "storage".

| Install sheet, Safari 27 | App Paste card | Desk in a browser |
| --- | --- | --- |
| ![Install sheet with the copied line](../assets/reader-transfer-2026-12-04/install-sheet-ios27-en-light.png) | ![Paste card at the top of the feed](../assets/reader-transfer-2026-12-04/app-paste-card-en-light.png) | ![Move reading data in the Desk](../assets/reader-transfer-2026-12-04/desk-transfer-browser-en-light.png) |

| After Paste | Nothing on the clipboard | Desk in the app, Korean, dark |
| --- | --- | --- |
| ![Added 4 saved stories and 3 watched topics](../assets/reader-transfer-2026-12-04/app-paste-card-added-en-light.png) | ![Directions to copy in Safari](../assets/reader-transfer-2026-12-04/app-paste-card-no-code-en-light.png) | ![Paste reading data first in the app](../assets/reader-transfer-2026-12-04/desk-transfer-app-ko-dark.png) |

More: [copy refused](../assets/reader-transfer-2026-12-04/install-sheet-copy-failed-en-light.png),
[clipboard read refused](../assets/reader-transfer-2026-12-04/app-paste-card-blocked-en-light.png),
[Paste card, Korean, dark](../assets/reader-transfer-2026-12-04/app-paste-card-ko-dark.png).

### Fallbacks

- **Copy refused.** The sheet's line becomes "Copy your saved stories and
  Watchlist first, then paste them in the app." with a **Copy reading data**
  button, which tries again in its own tap. If that fails too, the text appears
  in a box to copy by hand. The Desk's Copy goes straight to the box.
- **No reading data on the clipboard.** One sentence of directions, not an
  error: in the app "In Safari, open Editor's Desk and tap Copy reading data,
  then come back."; in a browser the same for "the other browser".
- **Clipboard read refused.** A box to paste into and an **Add** button.
- **Nothing new.** "Nothing new to add. It is already here." No reload.

## When each surface shows

- **Install tap copy:** state `ios` (see
  [Home Screen install](home-screen-install.md)) and `hasReadingData`: at least
  one saved story, Watchlist entry or followed storyline. Android and desktop
  installs share the browser's storage, so the `prompt` state never copies.
- **Paste card:** `navigator.standalone === true` (only an iPhone or iPad Home
  Screen web app sets it), no saved story, Watchlist entry or followed storyline
  here, and `ai_feed_transfer_card_dismissed_v1` unset. It is not limited to the
  first launch, so an app installed before this feature also gets it. It is the
  first child of `.feed-column` on the home page and sits under the site bar on
  any other page. Gone after an import; **Not now** hides it for good.
- **Desk group:** always.

## The clipboard has to be written inside the tap

WebKit refuses a clipboard call that starts after an `await`, and the encoder
lives in the lazily loaded `web/reader-transfer.js`. So `web/site-chrome.js`
(`window.aiFeedTransfer`) starts the call in the tap:

- Copy: `navigator.clipboard.write([new ClipboardItem({ "text/plain": promise })])`,
  where the promise loads the module and encodes. Where `ClipboardItem` is
  missing it falls back to `writeText` after the encode.
- Paste: `navigator.clipboard.readText()`.

It hands the promise to the module, which shows the outcome
(`showCopyResult`, `pasteInto`, `mountPasteCard`).
`READING_DATA_KEYS` in `site-chrome.js` decides synchronously whether there is
anything to copy; `tests/test_reader_transfer.mjs` keeps it equal to the
registry keys that carry a `label`.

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
reason. `tests/test_reader_transfer_registry.py` scans every hand-edited page
and script (including `web/*/*.js` and `web/*.mjs`, and keys held in a
`...KEY = '...'` constant or a `storageKey:` option) and fails when a storage key
in the code is in neither, so a new key forces a decision.

| kind | join |
| --- | --- |
| `json` | objects by key (local value wins a clash), arrays by item, else local; `maxEntries` caps the result (Watchlist 25, as `lib/follow.js`) |
| `flag` | `1` when either side is `1` |
| `latest` | the larger number |
| `identity` | the reader id; taken from the code only when the browser is fresh |
| `keep` | local when set, else incoming (only allowed values) |

A browser is **fresh** when no key except the reader id, the last-visit time,
flags and `startup` keys is set. `ai_feed_editorial_state_v2` (written by
`nav-updates.js`) and `theme` (written by the home page) are `startup` keys
because a new browser holds them after one page load. Flags only record a
dismissed prompt; the Home Screen app shows the topic picker on its first launch,
and skipping it must not stop the reader id from carrying over. Without the
reader id, analytics counts Safari and the app as two readers.

## Not covered

sessionStorage keys, cookies, PostHog's own storage and the email subscription
itself (the provider owns the list). Nothing leaves the browser: the data moves
through the clipboard.

## Analytics

Counts and outcomes only: `reader_transfer_exported` (`saved`, `watch`,
`follows`, `keys`, `copied`, `surface` `install` or `desk`),
`reader_transfer_imported` (counts, `changed`, `surface` `card` or `desk`),
`reader_transfer_import_failed` (`reason`, `surface`),
`reader_transfer_card_shown`, `reader_transfer_card_dismissed`.

## Verification

`tests/test_reader_transfer.mjs` (codec, merge, fresh rule, messages, the
import flow, the Paste card rule), `tests/test_install.mjs` (the copy starts
inside the install tap, only with data), `tests/test_reader_transfer_registry.py`,
`tests/test_install_ui.py` (every language page carries the text). The
screenshots above came from Chromium with an iPhone user agent, clipboard
permissions granted and `navigator.standalone` emulated; a real iPhone is the
remaining check for WebKit's clipboard prompts.
