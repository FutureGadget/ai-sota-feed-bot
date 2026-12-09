# Home Screen install

A phone reader can put LLM Digest on the Home Screen from the site. Android
Chromium browsers get an Install button that opens the browser's own dialog.
iPhone gets a sheet that says where to tap, because iOS has no install API.
Nothing shows where install cannot work.

## State

`window.aiFeedInstall` (in `web/site-chrome.js`) owns one value, read by every
surface. `detect` is one pure function of `{ userAgent, maxTouchPoints,
standalone, displayModeStandalone, hasPrompt }`.

| state | when |
| --- | --- |
| `installed` | `navigator.standalone`, or display-mode standalone or fullscreen |
| `none` | an in-app browser (KAKAOTALK, NAVER, FBAN/FBAV, Instagram, Line, GSA, LinkedInApp, Snapchat), checked before `prompt` |
| `prompt` | a `beforeinstallprompt` event is stashed (Android Chrome, Edge, desktop Chromium) |
| `ios` | iPhone/iPad (or a Mac user agent with touch) in Safari, or CriOS/EdgiOS |
| `none` | everything else, including Firefox on iOS and Chromium before the event fires |

API: `state()`, `start(surface, beforeInstall)`, `onChange(fn)`, plus
`shown(surface)`, `showCard()`, `dismissCard()` and the pure `detect` and
`cardEligible`. `start` calls the stashed `prompt()` inside the tap (the event is
single use) or lazy-loads `web/install.js` for the sheet. In the `ios` state the
same tap also copies the reader's saved stories, Watchlist and follows, because
the Home Screen app starts with empty storage (see
[Move reading data](reader-data-transfer.md)).

## Surfaces

- Editor's Desk, first row, above "Latest updates": one full-width button,
  "Install app" (`prompt`) or "Add to Home Screen" (`ios`), with the hint "Open
  LLM Digest from your Home Screen like an app". Hidden in `installed` and
  `none`; follows `onChange`. It is the only install control in the Desk. The
  Desk closes only after `prompt()` ran or the sheet module loaded.
- Home feed card: third in `onboardingHtml() || subscribeNudgeHtml() ||
  installCardHtml()`. Shows when the state is `prompt` or `ios`, the pointer is
  coarse, the viewport is under 768px, the reader visited on 3 different days
  or has a saved story or Watchlist entry, and "Not now" was not tapped in the
  last 90 days.
- iPhone sheet (`web/install.js`): first a preview of what the app adds (below).
  Then, when the tap copied reading data, a line with a check mark says so (or
  offers **Copy reading data** when the copy failed). Then the numbered steps for
  this browser. Each button the reader
  looks for is drawn as a small inline icon inside the sentence, so the reader
  matches a picture, not a word.

## Install preview

The top of the iPhone sheet is a `<figure class="site-install-preview">`: a
drawn crop of an iPhone Home Screen with a notification banner at its top, and a
caption. It is HTML and CSS built by `preview()` in `web/install.js`, not an
image, so it follows the page's language and theme. It is generic: the wallpaper
is a soft wash of the theme tokens, three of the four app icons are blank
rounded squares with a bar where a label goes, and there is no clock, date,
carrier or real headline. The third icon is the LLM Digest app icon (the
`web/favicon.svg` geometry and its own red and white, the same in both themes,
as on a phone) with the label "LLM Digest", the manifest `short_name`,
untranslated.

The banner shows the app icon, the real front-page notification title
(`push.noteFront`, the key `pipeline/push_notify.py` titles that push with), a
sample headline clamped to two lines (`install.previewHeadline`) and
`install.previewNow`. The caption says `install.previewApp`, then
`install.previewPush` on its own line. The drawing is `aria-hidden`; the caption
carries its meaning.

Notifications are optional. The sheet loads `web/push.js` lazily (the same
`?v=` as `site-chrome.js`) and does not wait for it. The figure's `data-push`
holds the one state:

| `data-push` | when | banner and `install.previewPush` line |
| --- | --- | --- |
| `pending` | until `vapidKey()` answers | hold their space, unseen (`visibility: hidden`, so a screen reader skips them) |
| `on` | it resolved to a key | shown; nothing below moves. The banner drops in from the top of the screen, with no motion under `prefers-reduced-motion` |
| `off` | no key (a deploy without `VAPID_PUBLIC_KEY`), or the load failed | removed; the Home Screen half stands alone and the steps move up once |

The text lives in the `PREVIEW` table in `web/install.js`;
`tests/test_install.mjs` pins each fallback to `config/ui/en.json` and the
banner title to `push.noteFront`.

| English, light | Korean, dark | Push not configured | 320px |
| --- | --- | --- | --- |
| ![Preview, English light](../assets/install-preview-2026-12-09/install-sheet-preview-en-light.png) | ![Preview, Korean dark](../assets/install-preview-2026-12-09/install-sheet-preview-ko-dark.png) | ![Preview without the notification](../assets/install-preview-2026-12-09/install-sheet-preview-en-light-push-off.png) | ![Preview at 320px](../assets/install-preview-2026-12-09/install-sheet-preview-en-light-320.png) |

## iPhone steps

`safariVersion(userAgent)` reads the major version from Safari's `Version/NN`
token. iOS 26 froze the `iPhone OS` token in the user agent, so that token
cannot tell 26 from 27. `sheetSteps({ browser, version })` picks the steps:

| browser | steps |
| --- | --- |
| Safari 27 and later | 1. Tap the menu icon (three lines) on the left of the address bar; if the bar has shrunk, tap the address first. 2. Tap Share, then View More. 3. Tap Add to Home Screen, keep Open as Web App on, then tap Add. |
| Safari 26 | 1. Tap Share; if only ••• shows next to the address (Compact layout), tap it first. 2. Tap View More, then Add to Home Screen; keep Open as Web App on and tap Add. |
| Older Safari, or no `Version/` token | 1. Tap Share. 2. Tap Add to Home Screen, then tap Add. |
| Chrome or Edge on iOS | 1. Tap Share in the address bar. 2. Tap Add to Home Screen, keep Open as Web App on, then tap Add. |

The Safari 26 and 27 paths come from a third-party guide,
[How to add a website to your iPhone Home Screen](https://addtohome.com/blog/add-website-to-iphone-home-screen)
(addtohome.com, November 2026), not from Apple documentation. The owner
confirms them on a device. The step text lives in `config/ui/<code>.json`
(`install.step*`), with `{menu}`, `{share}`, `{more}`, `{viewMore}` and `{add}`
placeholders where the icons go; `tests/test_install.mjs` checks that each step
names only icons the sheet draws.

| Safari 27 | Safari 26 | Desk install row |
| --- | --- | --- |
| ![Safari 27 steps](../assets/reader-transfer-2026-12-04/install-sheet-ios27-en-light.png) | ![Safari 26 steps](../assets/reader-transfer-2026-12-04/install-sheet-ios26-en-light.png) | ![Add to Home Screen row in the Desk](../assets/reader-transfer-2026-12-04/desk-install-row-en-light.png) |

Korean, dark: [Safari 27 sheet](../assets/reader-transfer-2026-12-04/install-sheet-ios27-ko-dark.png).

## Storage and analytics

Keys `ai_feed_visit_days_v1`, `ai_feed_install_card_dismissed_v1` and
`ai_feed_install_launched_v1` are in `NOT_TRANSFERRED`, so they stay in the
browser. Events: `install_cta_shown`, `install_cta_clicked` (`surface`,
`state`), `install_prompt_result` (`outcome`), `app_installed`,
`standalone_first_launch`; `display_mode` (`browser` or `standalone`) is a super
property. Counts and states only.

Tests: `tests/test_install.mjs`, `tests/test_install_ui.py`.
