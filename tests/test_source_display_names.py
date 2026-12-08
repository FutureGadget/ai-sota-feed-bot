"""Every source has one reader-facing name, and every surface shows that name.

The name is ``display_name`` on the source in ``config/sources/*.yaml``. The
static pages and the email read it through ``pipeline/source_labels.py``; the
feed's script reads the copy ``render_home.py`` embeds in each home page. This
runs the feed's own ``sourceDisplayName`` and ``cardSourceLabel`` in node on
every generated home page, so a page that names a source differently from the
static pages or the email fails here.
"""

from __future__ import annotations

import html
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "publish"))

import locales  # noqa: E402
import publish_email  # noqa: E402
import render_home  # noqa: E402
import render_static_pages as render  # noqa: E402
import source_labels  # noqa: E402
from sources_config import load_sources  # noqa: E402

FEED_NAMES_JS = r"""
import fs from 'node:fs';
import vm from 'node:vm';
import { uiRuntime } from './tests/ui_runtime.mjs';

function grab(source, header) {
  const start = source.indexOf(header);
  if (start < 0) throw new Error(`missing ${header}`);
  if (header.startsWith('const ')) return source.slice(start, source.indexOf(';\n', start) + 1);
  let depth = 0;
  for (let i = source.indexOf('{', start); i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${header}`);
}

const [page, slugsJson] = process.argv.slice(2);
const html = fs.readFileSync(page, 'utf8');
const context = vm.createContext({ URL });
vm.runInContext(uiRuntime(html), context);
vm.runInContext([
  'const SOURCE_NAMES', 'const SOURCE_ACRONYMS', 'function cleanText(', 'function itemUrlHost(',
  'function isNewsGoogleHost(', 'function isOpinionItem(', 'function opinionAuthor(',
  'function sourceDisplayName(', 'function cardSourceLabel(',
].map((header) => grab(html, header)).join('\n'), context);
const out = {};
for (const slug of JSON.parse(slugsJson)) {
  out[slug] = {
    display: context.sourceDisplayName(slug),
    byline: context.cardSourceLabel({ source: slug, url: 'https://news.google.com/rss/articles/x' }),
  };
}
process.stdout.write(JSON.stringify(out));
"""

# The Playbook page's own card renderer, run on one card per source slug.
PLAYBOOK_NAMES_JS = r"""
import fs from 'node:fs';
import vm from 'node:vm';

function grab(source, header) {
  const start = source.indexOf(header);
  if (start < 0) throw new Error(`missing ${header}`);
  if (header.startsWith('const ')) return source.slice(start, source.indexOf(';\n', start) + 1);
  let depth = 0;
  for (let i = source.indexOf('{', start); i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}' && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error(`unterminated ${header}`);
}

const [page, slugsJson] = process.argv.slice(2);
const html = fs.readFileSync(page, 'utf8');
const ui = html.match(/window\.UI = (\{[\s\S]*?\n    \});/);
if (!ui) throw new Error('the page embeds window.UI');
const context = vm.createContext({ URL, location: { origin: 'https://www.llm-digest.com' } });
context.window = context;
vm.runInContext(`window.UI = ${ui[1]};`, context);
vm.runInContext([
  'function t(', 'const esc =', 'function safeUrl(', 'const AREA_LABELS', 'function areaLabel(',
  'const EFFORT_LABELS', 'function effortMeter(', 'const SOURCE_NAMES', 'const SOURCE_ACRONYMS',
  'function sourceDisplayName(', 'function renderRecord(',
].map((header) => grab(html, header)).join('\n'), context);
const out = {};
for (const slug of JSON.parse(slugsJson)) {
  const card = context.renderRecord({ title: 'x', source: slug, source_url: 'https://example.com/a' });
  out[slug] = card.match(/data-track="playbook-link">([^<]*) →<\/a>/)[1];
}
process.stdout.write(JSON.stringify(out));
"""


class SourceDisplayNameTest(unittest.TestCase):
    def test_every_source_has_one_display_name(self) -> None:
        for src in load_sources():
            with self.subTest(source=src["name"]):
                name = src.get("display_name")
                self.assertIsInstance(name, str)
                self.assertEqual(name, name.strip())
                self.assertTrue(name)
                # The YouTube channel name used to be a second key; the
                # collector now reads display_name for it too.
                self.assertNotIn("publisher_name", src)

    def test_python_surfaces_show_the_display_name(self) -> None:
        for src in load_sources():
            slug, name = src["name"], src["display_name"]
            with self.subTest(source=slug):
                self.assertEqual(source_labels.source_name(slug), name)
                self.assertEqual(publish_email.source_name(slug), name)
                self.assertEqual(render.gnews_source_badge_label({"source": slug}), name)

    def test_feed_pages_show_the_display_name(self) -> None:
        names = {src["name"]: src["display_name"] for src in load_sources()}
        slugs = sorted(names)
        for code in locales.LOCALES:
            page = render_home.output_path(code)
            with self.subTest(locale=code):
                result = subprocess.run(
                    ["node", "--input-type=module", "-", str(page), json.dumps(slugs)],
                    input=FEED_NAMES_JS,
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                shown = json.loads(result.stdout)
                for slug in slugs:
                    self.assertEqual(shown[slug], {"display": names[slug], "byline": names[slug]}, slug)

    def test_playbook_cards_credit_the_display_name(self) -> None:
        names = {src["name"]: src["display_name"] for src in load_sources()}
        # A card may credit a slug no longer in the registry.
        slugs = sorted(names) + ["retired_ml_blog"]
        for code in render_home.page_locales("playbook"):
            page = render_home.output_path(code, "playbook")
            with self.subTest(locale=code):
                result = subprocess.run(
                    ["node", "--input-type=module", "-", str(page), json.dumps(slugs)],
                    input=PLAYBOOK_NAMES_JS,
                    cwd=ROOT,
                    capture_output=True,
                    text=True,
                    check=True,
                )
                shown = json.loads(result.stdout)
                for slug in slugs:
                    self.assertEqual(html.unescape(shown[slug]), source_labels.source_name(slug), slug)

    def test_template_has_no_name_list_of_its_own(self) -> None:
        template = render_home.template_path().read_text(encoding="utf-8")
        self.assertIn("const SOURCE_NAMES = {{var:source_names}};", template)
        for name in ("Hacker News AI", "arXiv cs.AI", "Lenny"):
            self.assertNotIn(name, template)

    def test_a_removed_source_still_reads_as_words(self) -> None:
        self.assertEqual(source_labels.source_name("retired_ml_blog"), "Retired ML Blog")
        self.assertEqual(source_labels.source_name(""), "unknown")


if __name__ == "__main__":
    unittest.main()
