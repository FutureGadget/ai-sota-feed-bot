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
single use) or lazy-loads `web/install.js` for the sheet.

## Surfaces

- Editor's Desk, Settings: "Install app" or "Add to Home Screen", before "Move
  reading data". Hidden in `installed` and `none`; follows `onChange`.
- Home feed card: third in `onboardingHtml() || subscribeNudgeHtml() ||
  installCardHtml()`. Shows when the state is `prompt` or `ios`, the pointer is
  coarse, the viewport is under 768px, the reader visited on 3 different days
  or has a saved story or Watchlist entry, and "Not now" was not tapped in the
  last 90 days.
- iPhone sheet (`web/install.js`): optional "Copy your saved stories first"
  (when `isFreshStore` is false; encoded at open so the tap can write the
  clipboard), the Share step for Safari or Chrome/Edge, and Add to Home Screen.

## Storage and analytics

Keys `ai_feed_visit_days_v1`, `ai_feed_install_card_dismissed_v1` and
`ai_feed_install_launched_v1` are in `NOT_TRANSFERRED`. Events:
`install_cta_shown`, `install_cta_clicked` (`surface`, `state`),
`install_prompt_result` (`outcome`), `app_installed`, `standalone_first_launch`;
`display_mode` (`browser` or `standalone`) is a super property. Counts and
states only.

Tests: `tests/test_install.mjs`, `tests/test_install_ui.py`.
