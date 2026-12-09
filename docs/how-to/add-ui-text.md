# Add UI text to the home page

Use this when you add or change a label, message, or sentence on the home page,
or when you add a language to it.

The home page has one source, `ui/templates/index.html`, and so do the
subscribe, offline and Playbook pages (`PAGES` in `pipeline/render_home.py`).
The Playbook is written only in languages that have translated editions under
`data/i18n/<code>/playbook/` (`page_locales`). The build writes `web/<page>.html` and
`web/<locale>/<page>.html` from each. Every string a reader sees comes from `config/ui/<code>.json`, one file
per language in `config/locales.json`. A Korean page is the English page with
Korean text, so a feature added to the template reaches every language at once.

Never edit `web/index.html` or `web/ko/index.html` by hand. The build rewrites
them, and `tests/test_home_template.py` fails when a committed page is stale.

## How text reaches the page

| Where the text is shown | How you write it |
| --- | --- |
| HTML in the template | `{{t:key}}` |
| A string inside a JSON value in the template | `{{json:key}}` |
| A link to a page that may have a localized version | `{{href:/path}}` |
| Inline script | `t('key')` or `t('key', { name: value })` |
| Inline script, a sentence that holds trusted markup | `tHtml('key', { link: html })` |
| `web/site-chrome.js`, `nav-updates.js`, `subscribe-inline.js`, `watchlist.js`, `reader-transfer.js`, `install.js`, `push.js` | `tr('key', 'English text', vars)` |

The build embeds a `window.UI` dictionary in each page. It holds only the keys
that page's scripts name in a quoted literal, so write the key out in full. Do
not build one with `'slot.' + name`. Pick between keys with a ternary or a
lookup table of literals instead.

`reader-transfer.js`, `install.js` and `push.js` are loaded on demand by `site-chrome.js`;
`LAZY_SCRIPTS` in `pipeline/render_home.py` puts their keys in the page
dictionary.

The external scripts also run on pages that `pipeline/render_static_pages.py`
builds (recaps, stories, storylines, topics, community). Those pages have no
embedded dictionary. In a language other than English they load
`web/ui-text-<code>.js`, which `render_home.py` writes from the dictionary: the
same `window.UI` and `t()` the templates embed, holding the keys the shared
scripts (`SHARED_SCRIPTS`, plus their lazy imports) name. A new `tr()` key
reaches those pages when you rebuild; commit the regenerated scripts with the
dictionaries. The static page header reads its labels from the same dictionary
(`chrome_fragments` in `render_static_pages.py`).

English static pages load no dictionary, so `tr()` shows the English text you
pass. That text must equal the English value in `config/ui/en.json`. A test
checks this.

`tr()` shows the same English text when the page's dictionary lacks the key.
A browser can show an older copy of a page with the current scripts, because
the server answers every script URL with the current file, whatever `?v=` the
page asks for. That older page was built before the key existed.
`tests/test_stale_page_text.mjs` runs each script's `tr()` against a page with
a key removed. A new script that reads `globalThis.t` must join its list.

Text that comes from data is not UI text. Feed cards and Editor's Desk items
(titles and summaries from `/api/updates`) are translated per item by the
pipeline, not through the dictionary. See `docs/product-specs/localized-live-feed.md`.
The desk's own labels ("Latest updates", "View all updates →", "Opened") are UI
text and follow the rules here, through `tr()` in `web/nav-updates.js`.

## Add a string

1. Choose a key shaped `area.name`, such as `card.englishTag`. Keys are flat.
   Write a plural as two keys, `area.nameOne` and `area.nameMany`, and pick one
   in code.
2. Add the key to `config/ui/en.json` and to every other `config/ui/<code>.json`.
   Keep each file sorted by key.
3. Use the key in the template or the script, as the table above shows.
4. Rebuild and commit the generated pages with the template and dictionaries.

   ```bash
   python3 pipeline/render_home.py
   ```

5. Run the guards.

   ```bash
   python3 -m unittest tests.test_ui_dictionary tests.test_home_template tests.test_home_languages
   ```

## Write the text

- Write plain text. The dictionary holds no markup. Put the tag in the template
  and pass trusted markup into `tHtml()` as a variable.
- Do not use a straight double quote. The text is embedded as JSON and as an HTML
  attribute. Use curly quotes.
- Write one whole sentence per key, with `{name}` placeholders for the parts that
  change. Do not join pieces in code, because word order differs by language.
- Escape in the caller. `t()` returns plain text, so wrap it in `esc()` when you
  put it in HTML.
- Keep product and model names, and source names, in English in every language.

For Korean, reuse the wording the site already uses before you write new text.
Check `config/translation/ko.md` for terms, and the Korean recap, community, and
email copy for phrasing. A new string should be short and natural. The home page
uses the polite register ("-습니다", "-세요").

## Link to a page that may not exist in another language

Wrap the path in `localHref('/daily')` in a script, or `{{href:/daily}}` in the
template. It returns the localized path only when that page exists, and the
English path otherwise. A link to a localized page that does not exist is a 404
with no fallback, because the Worker has no English fallback for `/ko/...`.

The pages that have a localized version are the generated pages in `PAGES`
for each language they are written in, the pages listed in `LOCALIZED_PAGES` in
`pipeline/render_home.py`, and every `web/<locale>/storyline/<slug>.html`.
Add a path there only when the file exists and the Worker routes it
(`STATIC_REWRITES` in `worker/src/index.js`).

## What the tests check

`tests/test_ui_dictionary.py` fails when:

- a key the template or a script names is missing from any language;
- a language has a key `en.json` lacks, or drops a placeholder;
- a script builds a key from pieces;
- key-shaped text in a script is not in the dictionary, which a typo causes;
- a key is unused;
- a `tr()` fallback differs from `en.json`;
- text outside script and style in the template is not a dictionary token. The
  only exceptions are the product name and the file format name in
  `STATIC_TEXT_ALLOWLIST`, key names inside `<kbd>`, and text with no letters.

`tests/test_home_template.py` fails when a committed page differs from the build.
`tests/test_home_languages.py` and `tests/test_home_language_runtime.mjs` check
the language declarations, that every language has the same sections, and that
every localized link reaches a page that exists.

## Add a language

1. Add the language to `config/locales.json`. Set `path_prefix`, `label`,
   `script` (a character class the validators use to tell translated text from
   English), `email.segment_env`, `community.style`, and the `dates` patterns.
2. Copy `config/ui/en.json` to `config/ui/<code>.json` and translate every value.
3. Write `config/translation/<code>.md`, the style guide the feed translator and
   the recap agents follow.
4. Add a `<code>` entry to each copy table `tests/test_locale_coverage.py` lists
   (recap pages, footer, community). The test names any you miss.
   Email copy is a file per language: copy `config/email/en.json` to
   `config/email/<code>.json` without the English-only groups, translate it,
   and add its import line to `lib/email-copy.js`. `tests/test_email_copy.py`
   and `tests/test_email_copy.mjs` name any key or import you miss
   (`docs/product-specs/email-digest.md`, "Where the email code, copy and
   theme live").
5. Add the worker's `STATIC_REWRITES` rows for `/<prefix>/`, one per `/ko/` row.
6. Add a section for the language to `.agents/skills/recap-translation/SKILL.md`
   and `.agents/skills/community-thread/SKILL.md`, and its `data/i18n/<code>/`
   and `web/<code>/` paths to the recap skills' and routines' `git add` lists.
7. Run `python3 pipeline/render_home.py`. The build writes
   `web/<prefix>/index.html` and fails if a key is missing.
8. Run the guards above.

Use a lowercase code; add a region when it matters (`zh-tw`). The site's
language link matches a browser by language and region, so `zh-tw` also
matches `zh-Hant-TW`. For email, give the language a `topic_env` pair and an
entry in `scripts/email_topics.py`, then run the Email topics workflow (setup,
reconcile, test-send). Share cards draw Hangul with the vendored Nanum Gothic
and other CJK text with Noto Sans CJK TC (`fonts-noto-cjk`); a Chinese card is
skipped, not drawn as empty boxes, where that font is missing. The feed and
deploy workflows install it with `scripts/install_cjk_fonts.sh`, which retries
and never fails the run: it logs `cjk_fonts_installed=false` and a warning.

The feed builders (`build_localized_feed.py`, `build_localized_updates.py`)
translate every language in the config with no further change. They share one
monthly translation cap, in config order. Email for the language stays off
until its Resend segment secret (`email.segment_env`) is set; until then a
reader who signs up from its pages joins the English list.

## Related

- `docs/product-specs/localized-live-feed.md` for how the localized home page and
  its feed behave.
- `docs/how-to/add-pretranslated-pages.md` for localized static pages.
